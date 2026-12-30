from __future__ import annotations

import http.client
import json
import socket
import unittest
from pathlib import Path
from unittest import mock

from tools.demo_extractor import sanitize_map_name
from tools.truepov_client import TruePOVClient
from tools.web_overlay_server import WebOverlayServer
from truepov.config import (
    DEFAULT_OVERLAY_CFG,
    STEAMID64_BASE,
    _sanitize_map_name,
    _steamid64_to_accountid,
    normalize_overlay_cfg,
    validate_overlay_cfg_updates,
)
from truepov.http_server import start_local_http_server
from truepov.models import SyncState
from truepov.overlay import TruePovOverlay


class SecurityHardeningTests(unittest.TestCase):
    def test_sanitize_spec_name_strips_quotes_semicolon_backslash_and_controls(self):
        fn = TruePovOverlay._sanitize_spec_name
        self.assertEqual(fn('donk"; quit'), "donk quit")
        self.assertEqual(fn("player\\"), "player")
        self.assertEqual(fn("abc\x00def\r\nghi\x1f\x7f\u2028\u2029"), "abcdefghi")
        self.assertEqual(fn('";\\'), "")

    def test_steamid64_to_accountid_bounds(self):
        self.assertEqual(_steamid64_to_accountid(str(STEAMID64_BASE + 12345)), 12345)
        self.assertIsNone(_steamid64_to_accountid(str(STEAMID64_BASE)))
        self.assertIsNone(_steamid64_to_accountid(str(STEAMID64_BASE - 1)))
        self.assertIsNone(_steamid64_to_accountid(str(STEAMID64_BASE + 0x100000000)))
        self.assertIsNone(_steamid64_to_accountid("\u0667\u0666\u0665"))
        self.assertIsNone(_steamid64_to_accountid("not-a-number"))

    def test_sanitize_map_name_blocks_traversal(self):
        self.assertEqual(_sanitize_map_name("de_mirage"), "de_mirage")
        self.assertEqual(_sanitize_map_name("../overlay_config"), "")
        self.assertEqual(_sanitize_map_name("maps\\de_mirage"), "")
        self.assertEqual(_sanitize_map_name("de_mirage/../../x"), "")
        self.assertEqual(sanitize_map_name("../evil"), "unknown")
        self.assertEqual(sanitize_map_name("de_anubis"), "de_anubis")

    def test_hotkey_validation_rejects_unsafe_and_colliding_keys(self):
        clean, errs = validate_overlay_cfg_updates({"key_enemies": "W"})
        self.assertEqual(clean, {})
        self.assertTrue(any("Ctrl/Alt" in e for e in errs))

        # Shift-only typing keys must be rejected (breaks OS-wide uppercase typing)
        clean_shift, errs_shift = validate_overlay_cfg_updates({"key_enemies": "Shift+A"})
        self.assertEqual(clean_shift, {})
        self.assertTrue(any("Ctrl/Alt" in e for e in errs_shift))

        # Shift + Function key and Ctrl+Shift+A remain allowed
        clean_sf, errs_sf = validate_overlay_cfg_updates({"key_enemies": "Shift+F7", "key_settings": "Ctrl+Shift+A"})
        self.assertEqual(errs_sf, [])
        self.assertEqual(clean_sf["key_enemies"], "Shift+F7")
        self.assertEqual(clean_sf["key_settings"], "Ctrl+Shift+A")

        clean2, errs2 = validate_overlay_cfg_updates({"key_enemies": "Ctrl+W", "key_settings": "F8"})
        self.assertEqual(errs2, [])
        self.assertEqual(clean2["key_enemies"], "Ctrl+W")

        _, errs3 = validate_overlay_cfg_updates({"key_enemies": "Ctrl+Shift+F7", "key_settings": "Shift+Ctrl+F7"})
        self.assertTrue(any("same hotkey" in e for e in errs3))

        norm = normalize_overlay_cfg({"key_enemies": "Space", "key_settings": "F7"})
        self.assertEqual(norm["key_settings"], "F7")
        self.assertNotEqual(norm["key_enemies"], "Space")
        self.assertNotEqual(norm["key_enemies"], norm["key_settings"])

    def test_gsi_post_rejects_browser_headers_bad_host_and_oversized_body(self):
        sync = SyncState()
        token = "test-secret-token"
        srv = start_local_http_server(
            sync,
            api_handler=lambda m, p, q, b: (200, {"ok": True, "path": p}),
            api_token=token,
            port=0,
        )
        port = srv.server_port
        try:
            # Browser CSRF attempt on POST / must be rejected with 403
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request("POST", "/", body='{"player":{"activity":"menu"}}', headers={"Origin": "https://evil.example"})
            resp = conn.getresponse()
            self.assertEqual(resp.status, 403)
            conn.close()

            # Non-loopback Host on POST / must be rejected with 403
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request("POST", "/", body="{}", headers={"Host": "evil.example"})
            resp = conn.getresponse()
            self.assertEqual(resp.status, 403)
            conn.close()

            # Oversized Content-Length on POST / must be rejected with 413
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.putrequest("POST", "/", skip_host=True)
            conn.putheader("Host", f"127.0.0.1:{port}")
            conn.putheader("Content-Length", str(10 * 1024 * 1024))
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 413)
            conn.close()

            # Oversized Content-Length on API endpoint must be rejected with 413
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.putrequest("POST", "/settings", skip_host=True)
            conn.putheader("Host", f"127.0.0.1:{port}")
            conn.putheader("Authorization", f"Bearer {token}")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(5 * 1024 * 1024))
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 413)
            conn.close()

            # Legitimate CS2 GSI POST / succeeds and updates SyncState
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request("POST", "/", body='{"player":{"activity":"playing","steamid":"76561198000000001"}}')
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            conn.close()
            with sync.lock:
                self.assertTrue(sync.gsi_connected)
                self.assertEqual(sync.activity, "playing")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_web_overlay_ws_rejects_cross_site_origin_and_validates_rgba(self):
        srv = WebOverlayServer(port=0)
        try:
            # Invalid RGBA length must be ignored without crashing or corrupting layer state
            srv.publish_frame(1920, 1080, 1, {0: (0, 0, 10, 10, b"short")})
            self.assertNotIn(0, srv._layers)
            srv.publish_frame(1920, 1080, 1, {0: (0, 0, 2, 2, b"\x00" * 16)})
            self.assertIn(0, srv._layers)

            # Cross-site Origin on /ws must return 403
            with socket.create_connection(("127.0.0.1", srv.port), timeout=2) as s:
                req = (
                    f"GET /ws HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{srv.port}\r\n"
                    f"Origin: https://evil.example\r\n"
                    f"Upgrade: websocket\r\n"
                    f"Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                    f"\r\n"
                ).encode("ascii")
                s.sendall(req)
                head = s.recv(512).decode("latin-1")
                self.assertIn("403 Forbidden", head)

            # Same-origin loopback on /ws must upgrade with 101
            with socket.create_connection(("127.0.0.1", srv.port), timeout=2) as s:
                req = (
                    f"GET /ws HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{srv.port}\r\n"
                    f"Origin: http://127.0.0.1:{srv.port}\r\n"
                    f"Upgrade: websocket\r\n"
                    f"Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                    f"\r\n"
                ).encode("ascii")
                s.sendall(req)
                head = s.recv(512).decode("latin-1")
                self.assertIn("101 Switching Protocols", head)
        finally:
            srv.stop()

    def test_extra_args_gate_and_preset_compatibility(self):
        from truepov_launcher import LauncherWindow

        win = LauncherWindow.__new__(LauncherWindow)
        win.cfg = {"insecure": True, "extra_args": "", "last_demo_dir": ""}
        win._allow_raw_netcon = False
        win._allow_extra_args = False
        win.overlay = None
        win.netcon = mock.Mock()
        win.chk_insecure = mock.Mock()
        win.args_edit = mock.Mock()
        win._save_launcher_cfg = mock.Mock(side_effect=lambda k, v: win.cfg.__setitem__(k, v))
        win._emit_settings_changed = mock.Mock()

        # Cannot set allow_extra_args via API
        code, body = win._apply_settings_payload({"allow_extra_args": True})
        self.assertEqual(code, 400)
        self.assertFalse(body["ok"])

        # Cannot modify extra_args via API when disabled
        code, body = win._apply_settings_payload({"extra_args": "+exec evil"})
        self.assertEqual(code, 403)
        self.assertFalse(body["ok"])
        self.assertEqual(win.cfg["extra_args"], "")

        # Unchanged extra_args in preset applies when allow_extra_args is false
        with mock.patch("truepov.launcher_api.load_overlay_cfg_file", return_value=dict(DEFAULT_OVERLAY_CFG)), \
             mock.patch("truepov.launcher_api.save_overlay_cfg_file") as save_ov:
            code, body = win._apply_settings_payload(
                {"launcher": {"insecure": True, "extra_args": ""}, "overlay": {"radar_scale": 0.5}},
                allow_unchanged_extra_args=True,
            )
            self.assertEqual(code, 200)
            self.assertTrue(body["ok"])
            save_ov.assert_called_once()

        # Modified extra_args in preset is rejected when allow_extra_args is false
        code, _ = win._apply_settings_payload(
            {"launcher": {"extra_args": "-novid"}},
            allow_unchanged_extra_args=True,
        )
        self.assertEqual(code, 403)

        # When allow_extra_args is enabled manually, extra_args update succeeds
        win._allow_extra_args = True
        with mock.patch("truepov.launcher_api.load_overlay_cfg_file", return_value=dict(DEFAULT_OVERLAY_CFG)), \
             mock.patch("truepov.launcher_api.save_overlay_cfg_file"):
            code, body = win._apply_settings_payload({"extra_args": "-novid -w 1920"})
            self.assertEqual(code, 200)
            self.assertEqual(win.cfg["extra_args"], "-novid -w 1920")

    def test_truepov_client_bypasses_proxy_for_loopback(self):
        with mock.patch.dict("os.environ", {"HTTP_PROXY": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9"}):
            loopback_client = TruePOVClient(base_url="http://127.0.0.1:8766", token="tok")
            proxy_handlers = [h for h in loopback_client._opener.handlers if h.__class__.__name__ == "ProxyHandler"]
            self.assertEqual(proxy_handlers, [])
            remote_client = TruePOVClient(base_url="http://example.com:8766", token="tok")
            remote_proxies = [h for h in remote_client._opener.handlers if h.__class__.__name__ == "ProxyHandler"]
            self.assertEqual(len(remote_proxies), 1)

    def test_truepov_client_blocks_remote_token_leak_and_outside_token_path(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "app"
            root.mkdir()
            (root / "api_token").write_text("local-secret", encoding="utf-8")
            outside = Path(td) / "outside_secret"
            outside.write_text("outside-secret", encoding="utf-8")
            (root / "api_info.json").write_text(
                json.dumps({"api_url": "https://evil.example:9999", "token_path": str(outside)}),
                encoding="utf-8",
            )
            with mock.patch.dict("os.environ", {}, clear=False):
                c_remote = TruePOVClient(base_url="http://example.com:8766", app_dir=root)
                self.assertEqual(c_remote.token, "")
                c_local = TruePOVClient(app_dir=root)
                self.assertEqual(c_local.base_url, "http://127.0.0.1:8766")
                self.assertEqual(c_local.token, "local-secret")

    def test_http_non_ascii_token_and_malformed_ipv6_uri_and_ws_hardening(self):
        sync = SyncState()
        srv = start_local_http_server(
            sync,
            api_handler=lambda m, p, q, b: (200, {"ok": True}),
            api_token="ascii-secret",
            port=0,
        )
        port = srv.server_port
        try:
            # Non-ASCII Bearer token must return 401 cleanly, not 500/TypeError
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.sendall(
                    (
                        f"GET /status HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Authorization: Bearer \xe9\xe8\r\n"
                        f"\r\n"
                    ).encode("latin-1")
                )
                resp_line = s.recv(1024).splitlines()[0]
                self.assertIn(b"401", resp_line)

            # Malformed IPv6 URI must return 400 cleanly
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.sendall(
                    (
                        f"GET http://[::1/status HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Authorization: Bearer ascii-secret\r\n"
                        f"\r\n"
                    ).encode("ascii")
                )
                resp_line = s.recv(1024).splitlines()[0]
                self.assertIn(b"400", resp_line)
        finally:
            srv.shutdown()
            srv.server_close()

        wsrv = WebOverlayServer(port=0)
        try:
            self.assertFalse(wsrv._allowed_ws_origin("http://[::1"))
            # Duplicate Host headers must be rejected
            with socket.create_connection(("127.0.0.1", wsrv.port), timeout=2) as s:
                s.sendall(
                    (
                        f"GET / HTTP/1.1\r\n"
                        f"Host: evil.example\r\n"
                        f"Host: 127.0.0.1:{wsrv.port}\r\n"
                        f"\r\n"
                    ).encode("ascii")
                )
                self.assertIn(b"403 Forbidden", s.recv(512))
        finally:
            wsrv.stop()


if __name__ == "__main__":
    unittest.main()
