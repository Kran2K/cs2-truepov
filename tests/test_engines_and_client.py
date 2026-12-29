from __future__ import annotations

import base64
import io
import json
import os
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tools import truepov_client as tc
from tools.web_overlay_server import _ws_read_frame, start_web_overlay_server
from truepov import config, http_server, hud_data, launcher_core, lock_engine, models, netcon, sync_engine


class _HeadlessEngine(lock_engine.PlayerLockMixin, sync_engine.SyncEngineMixin, hud_data.HudDataMixin):
    """Pure-Python composition of all overlay domain mixins (no Qt, no Win32)."""


class HeadlessEnginesAndClientTests(unittest.TestCase):
    def test_truepov_client_e2e_json_errors_sse_and_cli(self):
        sync = models.SyncState()
        bus = http_server.EventBroadcaster(maxlen=16)

        def api_handler(method, path, query, payload):
            if path == "/status":
                return (200, {"ok": True, "version": "1.0.0"})
            if path == "/settings" and method == "POST":
                return (200, {"ok": True, "applied": payload})
            if path == "/control":
                if payload.get("action") == "fail_list":
                    return (400, {"ok": False, "error": "bad", "errors": ["e1", "e2"]})
                return (200, {"ok": True, "action": payload.get("action")})
            return (404, {"ok": False, "error": "Not found"})

        srv = http_server.start_local_http_server(
            sync,
            api_handler=api_handler,
            api_token="secret-tok",
            event_broadcaster=bus,
            port=0,
        )
        port = srv.server_port
        try:
            client = tc.TruePOVClient(base_url=f"http://127.0.0.1:{port}", token="secret-tok", timeout=2.0)
            self.assertEqual(client.status()["version"], "1.0.0")
            self.assertEqual(client.update_settings({"rotate": False})["applied"], {"rotate": False})

            with self.assertRaises(tc.TruePOVError) as ctx:
                client.control("fail_list")
            self.assertEqual(ctx.exception.status, 400)
            self.assertEqual(ctx.exception.errors, ["e1", "e2"])

            # Non-finite payload rejected client-side before sending
            with self.assertRaises(ValueError):
                client.update_settings({"radar_scale": float("nan")})

            # CLI invalid JSON exits with code 2 cleanly
            err_buf = io.StringIO()
            with mock.patch("sys.stderr", err_buf):
                rc = tc.main(["--url", f"http://127.0.0.1:{port}", "--token", "secret-tok", "settings", "--set", "{bad"])
            self.assertEqual(rc, 2)
            self.assertIn("Invalid argument", err_buf.getvalue())

            # SSE streaming with filter + initial status + live event
            received: list[tuple[int | None, str, dict]] = []

            def _pub():
                bus.publish("round_changed", {"round": 3})
                bus.close()

            ev_iter = client.events(filters=["status", "round_changed"], timeout=2.0)
            first = next(ev_iter)
            received.append(first)
            threading.Thread(target=_pub, daemon=True).start()
            for item in ev_iter:
                received.append(item)
            names = [ev_name for _, ev_name, _ in received]
            self.assertIn("status", names)
            self.assertIn("round_changed", names)
        finally:
            bus.close()
            srv.shutdown()
            srv.server_close()

    def test_web_overlay_ws_binary_protocol_layer_filter_ping_and_close(self):
        wsrv = start_web_overlay_server(port=0)
        assert wsrv is not None
        try:
            key = base64.b64encode(b"0123456789abcdef").decode("ascii")
            with socket.create_connection(("127.0.0.1", wsrv.port), timeout=2.0) as s:
                s.settimeout(2.0)
                s.sendall(
                    (
                        f"GET /ws?layers=radar,keys HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{wsrv.port}\r\n"
                        f"Origin: http://127.0.0.1:{wsrv.port}\r\n"
                        f"Upgrade: websocket\r\n"
                        f"Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\n"
                        f"\r\n"
                    ).encode("ascii")
                )
                hdr = b""
                while b"\r\n\r\n" not in hdr:
                    hdr += s.recv(1024)
                self.assertIn(b"101 Switching Protocols", hdr)

                # Initial frame (empty visible_mask=0)
                op0, p0 = _ws_read_frame(s)
                self.assertEqual(op0, 0x2)
                cw, ch, vmask, count = struct.unpack_from("<HHBB", p0, 0)
                self.assertEqual((vmask, count), (0, 0))

                # Publish layer 0 (allowed) and layer 2 (filtered out by ?layers=radar,keys)
                rgba = bytes([255, 0, 0, 255] * 4)  # 2x2
                wsrv.publish_frame(
                    1920,
                    1080,
                    (1 << 0) | (1 << 2),
                    {
                        0: (10, 20, 2, 2, rgba),
                        2: (30, 40, 2, 2, rgba),
                    },
                )
                op1, p1 = _ws_read_frame(s)
                self.assertEqual(op1, 0x2)
                cw, ch, vmask, count = struct.unpack_from("<HHBB", p1, 0)
                self.assertEqual((cw, ch, vmask, count), (1920, 1080, 1, 1))
                lid, has_px, lx, ly, lw, lh = struct.unpack_from("<BBhhHH", p1, 6)
                self.assertEqual((lid, has_px, lx, ly, lw, lh), (0, 1, 10, 20, 2, 2))
                self.assertEqual(p1[16:], rgba)

                # Position-only update (has_pixels=0, no RGBA re-sent)
                wsrv.publish_frame(1920, 1080, 1 << 0, {0: (15, 25, 2, 2, None)})
                op2, p2 = _ws_read_frame(s)
                self.assertEqual(op2, 0x2)
                lid, has_px, lx, ly, lw, lh = struct.unpack_from("<BBhhHH", p2, 6)
                self.assertEqual((lid, has_px, lx, ly, lw, lh), (0, 0, 15, 25, 2, 2))
                self.assertEqual(len(p2), 16)

                # Non-finite canvas/layer values must be ignored cleanly without crashing
                wsrv.publish_frame(float("nan"), 1080, 1, {})  # type: ignore[arg-type]

                # Ping -> Pong (masked client frame per RFC 6455)
                mask = b"\x12\x34\x56\x78"
                ping_payload = b"hi"
                masked = bytes(b ^ mask[i & 3] for i, b in enumerate(ping_payload))
                s.sendall(struct.pack("!BB", 0x89, 0x80 | len(ping_payload)) + mask + masked)
                op_p, p_p = _ws_read_frame(s)
                self.assertEqual((op_p, p_p), (0xA, b"hi"))

                # Close handshake
                s.sendall(struct.pack("!BB", 0x88, 0x80) + mask)
                op_c, _ = _ws_read_frame(s)
                self.assertEqual(op_c, 0x8)
            # Web overlay /setup returns 200, removed /builder returns 404, and canonical ?layers= filters work
            with socket.create_connection(("127.0.0.1", wsrv.port), timeout=2.0) as s_http:
                s_http.sendall(f"GET /setup HTTP/1.1\r\nHost: 127.0.0.1:{wsrv.port}\r\nConnection: close\r\n\r\n".encode("ascii"))
                self.assertIn(b"200 OK", s_http.recv(256))
            with socket.create_connection(("127.0.0.1", wsrv.port), timeout=2.0) as s_http:
                s_http.sendall(f"GET /builder HTTP/1.1\r\nHost: 127.0.0.1:{wsrv.port}\r\nConnection: close\r\n\r\n".encode("ascii"))
                self.assertIn(b"404 Not Found", s_http.recv(256))
            with socket.create_connection(("127.0.0.1", wsrv.port), timeout=2.0) as s_f:
                s_f.settimeout(2.0)
                s_f.sendall(
                    (
                        f"GET /ws?layers=utility_hit,skip_banner,utility_chat HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{wsrv.port}\r\n"
                        f"Origin: http://127.0.0.1:{wsrv.port}\r\n"
                        f"Upgrade: websocket\r\n"
                        f"Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\n"
                        f"\r\n"
                    ).encode("ascii")
                )
                hdr_f = b""
                while b"\r\n\r\n" not in hdr_f:
                    hdr_f += s_f.recv(1024)
                self.assertIn(b"101 Switching Protocols", hdr_f)
                _, _ = _ws_read_frame(s_f)  # initial frame
                wsrv.publish_frame(1920, 1080, (1 << 0) | (1 << 3) | (1 << 5) | (1 << 6), {})
                _, pf = _ws_read_frame(s_f)
                _, _, vmask_f, _ = struct.unpack_from("<HHBB", pf, 0)
                self.assertEqual(vmask_f, (1 << 3) | (1 << 5) | (1 << 6))
        finally:
            wsrv.stop()

    def test_launcher_core_versions_args_gsi_staging_and_presets(self):
        self.assertTrue(launcher_core._is_newer_version("v1.0.0-beta.1", "v1.0.0"))
        self.assertTrue(launcher_core._is_newer_version("v1.2.0", "v1.2.1"))
        self.assertFalse(launcher_core._is_newer_version("v1.2.1", "v1.2.0"))
        self.assertFalse(launcher_core._is_newer_version("dev", "v1.0.0"))

        self.assertEqual(launcher_core._split_launch_args('-novid "+exec autoexec"'), ["-novid", "+exec autoexec"])
        self.assertEqual(launcher_core._split_launch_args('-novid "unclosed'), ["-novid", '"unclosed'])

        self.assertIsNone(launcher_core._validate_preset_name(".."))
        self.assertIsNone(launcher_core._validate_preset_name("bad/name"))
        self.assertEqual(launcher_core._validate_preset_name("  My Preset 1.0 "), "My Preset 1.0")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Presets roundtrip + automatic key migration on load
            p_file = root / "presets.json"
            launcher_core.save_presets_file(p_file, {"p1": {"overlay": {"rotate": False}}})
            self.assertEqual(launcher_core.load_presets_file(p_file), {"p1": {"overlay": {"rotate": False}}})

            p_file.write_text(
                json.dumps(
                    {
                        "legacy": {
                            "overlay": {
                                "flash_enabled": False,
                                "next_round_scale": 1.2,
                                "nade_chat_enabled": False,
                                "utility_chat_enabled": True,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            migrated_presets = launcher_core.load_presets_file(p_file)
            self.assertEqual(
                migrated_presets["legacy"]["overlay"],
                {
                    "utility_hit_enabled": False,
                    "skip_banner_scale": 1.2,
                    "utility_chat_enabled": True,
                },
            )
            persisted_presets = json.loads(p_file.read_text(encoding="utf-8"))
            self.assertNotIn("flash_enabled", persisted_presets["legacy"]["overlay"])
            self.assertEqual(persisted_presets["legacy"]["overlay"]["skip_banner_scale"], 1.2)

            # GSI cfg install is idempotent
            cfg_dir = root / "game" / "csgo" / "cfg"
            cfg_dir.mkdir(parents=True)
            launcher_core.install_gsi_cfg(root)
            gsi_file = cfg_dir / "gamestate_integration_truepov.cfg"
            self.assertTrue(gsi_file.is_file())
            self.assertIn(f"127.0.0.1:{config.LOCAL_HTTP_PORT}", gsi_file.read_text(encoding="utf-8"))

            # Demo staging falls back to slot 2 on PermissionError on slot 1
            src_dem = root / "match.dem"
            src_dem.write_bytes(b"HL2DEMO_FAKE")
            real_copy2 = launcher_core.shutil.copy2
            calls = []

            def flaky_copy2(src, dst):
                calls.append(Path(dst).name)
                if Path(dst).name == "truepov_active.dem":
                    raise PermissionError("locked by CS2")
                return real_copy2(src, dst)

            with mock.patch.object(launcher_core.shutil, "copy2", side_effect=flaky_copy2):
                rel = launcher_core.stage_demo_for_cs2(src_dem, root)
            self.assertEqual(rel, "replays/truepov_active_2.dem")
            self.assertEqual(calls, ["truepov_active.dem", "truepov_active_2.dem"])
            # Second call with identical file reuses slot 2 without copying
            with mock.patch.object(launcher_core.shutil, "copy2", side_effect=AssertionError("should reuse")):
                rel2 = launcher_core.stage_demo_for_cs2(src_dem, root)
            self.assertEqual(rel2, "replays/truepov_active_2.dem")

    def test_headless_voice_mask_sync_interpolation_and_atomic_write_retry(self):
        eng = _HeadlessEngine()
        eng.cfg = dict(config.DEFAULT_OVERLAY_CFG)
        eng.tickrate = 64.0
        eng._is_preview = False
        eng._exact_tick = 128.0
        eng.exact_frame = 1.0
        eng.pov_idx = 0
        eng.players = [
            {"idx": 0, "steamid": "76561198000000001", "name": "A", "init_team": 3},
            {"idx": 1, "steamid": "76561198000000002", "name": "B", "init_team": 3},
            {"idx": 2, "steamid": "76561198000000003", "name": "C", "init_team": 2},
        ]
        eng._player_voice_slots = {0: 0, 1: 31, 2: 33}
        eng._voice_muted = set()
        eng._voice_solo = set()
        eng._voice_spectating_player = True
        eng.kill_events = [[[100, 2]], [], []]
        eng._kill_event_ticks = [[100], [], []]
        eng.frames = [
            [64, 0, [[0, 0.0, 0.0, 0.0, 0.0, 3, 1, "yellow", 0, []], [1, 10.0, 0.0, 0.0, 0.0, 3, 1, "blue", 0, []], [2, 50.0, 0.0, 0.0, 0.0, 2, 1, "orange", 0, []]]],
            [128, 0, [[0, 20.0, 0.0, 0.0, 90.0, 3, 1, "yellow", 0, []], [1, 10.0, 0.0, 0.0, 0.0, 3, 1, "blue", 0, []], [2, 50.0, 0.0, 0.0, 0.0, 2, 1, "orange", 0, []]]],
        ]
        eng._frame_ticks = [64, 128]
        eng.overview = {"pos_x": -100.0, "pos_y": 100.0, "scale": 0.0}

        # Zero-scale guard prevents ZeroDivisionError
        mx, my = eng._world_to_map_px(0.0, 0.0)
        self.assertEqual((mx, my), (20.0, 20.0))

        # Voice bitmask: team mode (slots 0 and 31 -> signed i32 bit 31 = -2147483647)
        lo, hi = eng._compute_voice_mask()
        self.assertEqual(lo, config._u32_to_i32((1 << 0) | (1 << 31)))
        self.assertEqual(hi, 0)

        # Enemy reaction adds enemy slot 33 -> hi bit 1 (value 2)
        eng.cfg["voice_enemy_reaction"] = True
        lo_r, hi_r = eng._compute_voice_mask()
        self.assertEqual(lo_r, lo)
        self.assertEqual(hi_r, 1 << (33 - 32))

        # Voice mode 'all' with no mutes -> (-1, -1); 'off' -> (0, 0)
        eng.cfg["voice_mode"] = "all"
        self.assertEqual(eng._compute_voice_mask(), (-1, -1))
        eng.cfg["voice_mode"] = "off"
        self.assertEqual(eng._compute_voice_mask(), (0, 0))

        # NetconWorker rejects empty/whitespace command cleanly
        worker = netcon.NetconWorker(models.SyncState(), auto_cvars=False)
        self.assertFalse(worker.send_cmd("   "))

        # atomic_write_text retries transient PermissionError then succeeds
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "cfg.json"
            real_replace = os.replace
            attempts = {"n": 0}

            def flaky_replace(src, dst):
                attempts["n"] += 1
                if attempts["n"] < 3:
                    raise PermissionError("transient lock")
                return real_replace(src, dst)

            with mock.patch("os.replace", side_effect=flaky_replace), mock.patch("time.sleep"):
                config.atomic_write_text(target, '{"ok": true}')
            self.assertEqual(attempts["n"], 3)
            self.assertEqual(target.read_text(encoding="utf-8"), '{"ok": true}')


if __name__ == "__main__":
    unittest.main()
