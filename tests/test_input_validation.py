from __future__ import annotations

import http.client
import json
import math
import socket
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import truepov_launcher as tl
from tools import demo_extractor as de
from tools.web_overlay_server import start_web_overlay_server
from truepov import config, http_server, models, overlay as tp_overlay


class InputValidationTests(unittest.TestCase):
    def test_config_rejects_and_sanitizes_non_finite_and_invalid_types(self):
        bad_vals = [None, "", "   ", 0, -1, True, False, float("nan"), float("inf"), float("-inf"), [], {}]
        for key in (
            "radar_scale",
            "player_lock_delay",
            "player_lock_round_lead",
            "hud_color",
            "voice_mode",
            "key_enemies",
            "rotate",
        ):
            for val in bad_vals:
                clean, errs = config.validate_overlay_cfg_updates({key: val})
                if isinstance(val, float) and not math.isfinite(val):
                    self.assertTrue(errs, f"Non-finite {key}={val!r} should produce validation error")
                    self.assertEqual(clean, {})
                norm = config.normalize_overlay_cfg({key: val})
                spec = config.OVERLAY_SPECS_BY_KEY[key]
                if spec.kind == "float":
                    self.assertTrue(math.isfinite(float(norm[key])))
                    if isinstance(val, float) and not math.isfinite(val):
                        self.assertEqual(norm[key], config.DEFAULT_OVERLAY_CFG[key])
                if spec.kind == "int" and isinstance(val, float) and not math.isfinite(val):
                    self.assertEqual(norm[key], config.DEFAULT_OVERLAY_CFG[key])

        self.assertEqual(config._normalize_round_lead(float("inf")), config.PLAYER_LOCK_ROUND_LEAD_DEFAULT)
        self.assertEqual(config._normalize_round_lead(float("nan")), config.PLAYER_LOCK_ROUND_LEAD_DEFAULT)
        self.assertEqual(config._normalize_round_lead(True), config.PLAYER_LOCK_ROUND_LEAD_DEFAULT)
        self.assertIsNone(config._steamid64_to_accountid(12345))  # type: ignore[arg-type]
        self.assertIsNone(config._steamid64_to_accountid(None))  # type: ignore[arg-type]

        # Out-of-range numeric values must be rejected in API validation (not silently clamped)
        for bad_update in (
            {"web_overlay_port": 80},
            {"web_overlay_port": 70000},
            {"web_overlay_port": 8767.5},
            {"radar_scale": 0.1},
            {"radar_scale": 1.5},
            {"player_lock_delay": -1},
            {"player_lock_delay": 11},
            {"player_lock_round_lead": -1},
            {"player_lock_round_lead": 25},
            {"player_lock_round_lead": 3.5},
        ):
            clean_oob, errs_oob = config.validate_overlay_cfg_updates(bad_update)
            self.assertEqual(clean_oob, {}, f"Expected rejection for {bad_update}")
            self.assertTrue(errs_oob, f"Expected error message for {bad_update}")

        # normalize_overlay_cfg handles string booleans safely without truthy coercion of "false"
        norm_bool = config.normalize_overlay_cfg({"rotate": "false", "square": "true", "radar_enabled": "0"})
        self.assertFalse(norm_bool["rotate"])
        self.assertTrue(norm_bool["square"])
        self.assertFalse(norm_bool["radar_enabled"])

        # _resolve_safe_map_asset ignores directories and prevents fallback traversal
        maps_root = config.MAPS_DIR.resolve()
        self.assertEqual(config._resolve_safe_map_asset("maps", "de_mirage.json"), maps_root / "de_mirage.json")
        self.assertEqual(
            config._resolve_safe_map_asset(None, "../outside.json").resolve().parent,
            maps_root,
        )

    def test_single_key_hotkey_collision_rejected_but_swap_allowed(self):
        cur = dict(config.DEFAULT_OVERLAY_CFG)  # F7 / F8
        _, errs_single = config.validate_overlay_cfg_updates({"key_enemies": "F8"}, current_cfg=cur)
        self.assertTrue(errs_single)

        clean_swap, errs_swap = config.validate_overlay_cfg_updates(
            {"key_enemies": "F8", "key_settings": "F7"},
            current_cfg=cur,
        )
        self.assertEqual(errs_swap, [])
        self.assertEqual(clean_swap["key_enemies"], "F8")
        self.assertEqual(clean_swap["key_settings"], "F7")

        ov = tp_overlay.TruePovOverlay.__new__(tp_overlay.TruePovOverlay)
        ov.cfg = dict(config.DEFAULT_OVERLAY_CFG)
        _, ov_errs = ov.apply_settings({"key_enemies": "F8"})
        self.assertTrue(ov_errs)
        self.assertEqual(ov.cfg["key_enemies"], "F7")

    def test_http_api_rejects_nan_json_and_chunked_encoding_and_handles_gsi_and_sse(self):
        sync = models.SyncState()
        bus = http_server.EventBroadcaster(maxlen=8)

        def api_handler(method, path, query, payload):
            if path == "/status":
                return (200, {"ok": True})
            return (200, {"ok": True, "payload": payload})

        srv = http_server.start_local_http_server(
            sync,
            api_handler=api_handler,
            api_token="tok",
            event_broadcaster=bus,
            port=0,
        )
        port = srv.server_port
        try:
            for raw_json in ('{"radar_scale": NaN}', '{"player_lock_delay": Infinity}', '{"value": -Infinity}'):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                conn.request(
                    "POST",
                    "/settings",
                    body=raw_json.encode("utf-8"),
                    headers={
                        "Host": f"127.0.0.1:{port}",
                        "Authorization": "Bearer tok",
                        "Content-Type": "application/json",
                    },
                )
                resp = conn.getresponse()
                resp.read()
                conn.close()
                self.assertEqual(resp.status, 400, f"Expected 400 for {raw_json}")

            # Transfer-Encoding: chunked must be rejected with 411 instead of treated as {}
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.sendall(
                    (
                        f"POST /control HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Authorization: Bearer tok\r\n"
                        f"Content-Type: application/json\r\n"
                        f"Transfer-Encoding: chunked\r\n"
                        f"\r\n"
                        f"0\r\n\r\n"
                    ).encode("ascii")
                )
                resp_bytes = s.recv(4096)
            self.assertIn(b"411", resp_bytes.splitlines()[0])

            # Malformed GSI payloads must not crash handler or store non-finite floats
            gsi_cases = [
                {"player": "bad"},
                {"map": []},
                {"map": {"round": "abc"}},
                {"allplayers": []},
                {"player": {"steamid": "123", "position": [1, 2, 3]}},
                {"player": {"steamid": "123", "state": "bad"}},
                {"player": {"steamid": "123", "state": {"health": "100"}, "position": "1,2,3"}},
                {"phase_countdowns": {"phase": "live", "phase_ends_in": "NaN"}},
                {"phase_countdowns": {"phase": "live", "phase_ends_in": "Infinity"}},
            ]
            for gsi_obj in gsi_cases:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                conn.request(
                    "POST",
                    "/",
                    body=json.dumps(gsi_obj).encode("utf-8"),
                    headers={"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"},
                )
                resp = conn.getresponse()
                resp.read()
                conn.close()
                self.assertEqual(resp.status, 200)
            with sync.lock:
                self.assertTrue(math.isfinite(sync.gsi_phase_ends_in))

            # SSE client reconnecting with stale future Last-Event-ID (> current_seq) receives new events
            bus.publish("cs2_state", {"v": 1})
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.settimeout(1.0)
                s.sendall(
                    (
                        f"GET /events HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Authorization: Bearer tok\r\n"
                        f"Last-Event-ID: 999\r\n"
                        f"\r\n"
                    ).encode("ascii")
                )
                data = s.recv(4096)
                bus.publish("cs2_state", {"v": 2})
                while b'"v": 2' not in data:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            self.assertIn(b'"v": 2', data)
        finally:
            bus.close()
            srv.shutdown()
            srv.server_close()

    def test_launcher_controls_reject_bad_types_and_preserve_extra_args_and_watch_gen(self):
        ov_stub = mock.Mock()
        ov_stub._exact_tick = 100.0
        ov_stub.current_round_info.return_value = (1, 10)
        ov_stub._jump_locked_to.return_value = True
        ov_stub.resolve_player.return_value = {"idx": 0}
        ov_stub.get_status_snapshot.return_value = {"voice": {}}

        win = types.SimpleNamespace(
            cfg={"insecure": False, "extra_args": "-novid", "last_demo_dir": ""},
            _allow_extra_args=False,
            _allow_raw_netcon=False,
            overlay=ov_stub,
            netcon=mock.Mock(),
            chk_insecure=mock.Mock(),
            args_edit=mock.Mock(),
            _save_launcher_cfg=lambda k, v: win.cfg.__setitem__(k, v),
            _emit_settings_changed=lambda: None,
            _require_demo_overlay=lambda: None,
            _require_settings_overlay=lambda: None,
        )
        win.netcon.send_cmd.return_value = True

        for bad_ts in (True, False, float("nan"), float("inf"), "nan", "inf", None):
            code, _ = tl.LauncherWindow._ctl_timescale(win, "timescale", {"value": bad_ts})
            self.assertEqual(code, 400, f"timescale should reject {bad_ts!r}")

        code_ok, body_ok = tl.LauncherWindow._ctl_timescale(win, "timescale", {"value": 2.5})
        self.assertEqual(code_ok, 200)
        self.assertEqual(body_ok["value"], 2.5)

        for fn, act, pl in [
            (tl.LauncherWindow._ctl_jump_tick, "jump_tick", {"tick": float("inf")}),
            (tl.LauncherWindow._ctl_jump_tick, "jump_tick", {"tick": 12.9}),
            (tl.LauncherWindow._ctl_jump_round, "jump_round", {"round": float("inf")}),
            (tl.LauncherWindow._ctl_jump_round, "jump_round", {"round": 1.9}),
            (tl.LauncherWindow._ctl_jump_round, "jump_round", {"delta": float("inf")}),
            (tl.LauncherWindow._ctl_jump_round, "jump_round", {"delta": 1.5}),
            (tl.LauncherWindow._ctl_jump_kill, "jump_kill", {"kill": float("inf")}),
            (tl.LauncherWindow._ctl_jump_kill, "jump_kill", {"kill": 2.5}),
            (tl.LauncherWindow._ctl_jump_kill, "jump_kill", {"delta": float("inf")}),
            (tl.LauncherWindow._ctl_jump_death, "jump_death", {"death": 1.7}),
            (tl.LauncherWindow._ctl_jump_death, "jump_death", {"delta": -1.2}),
        ]:
            code, _ = fn(win, act, pl)
            self.assertEqual(code, 400, f"{act}({pl}) should return 400, not crash")

        code_v, _ = tl.LauncherWindow._ctl_voice(win, "voice", {"clear_mixer": "false"})
        self.assertEqual(code_v, 400)
        ov_stub.clear_voice_mixer.assert_not_called()

        # Validate-before-mutate: invalid player in _ctl_voice must not apply mode changes
        ov_stub.resolve_player.return_value = None
        code_v2, _ = tl.LauncherWindow._ctl_voice(
            win, "voice", {"mode": "all", "mute": ["nonexistent_player"]}
        )
        self.assertEqual(code_v2, 404)
        ov_stub.set_voice_mode.assert_not_called()
        ov_stub.apply_settings.assert_not_called()
        ov_stub.resolve_player.return_value = {"idx": 0}

        # _ctl_load rejects non-bool watch flag
        code_l, _ = tl.LauncherWindow._ctl_load(win, "load", {"path": "x.dem", "watch": "false"})
        self.assertEqual(code_l, 400)

        # _ctl_pause_resume("resume") clears _lock_final_paused
        ov_stub._lock_final_paused = True
        code_r, _ = tl.LauncherWindow._ctl_pause_resume(win, "resume", {})
        self.assertEqual(code_r, 200)
        self.assertFalse(ov_stub._lock_final_paused)

        # _reset_all_settings(include_launcher=True) must not wipe extra_args when _allow_extra_args=False
        win.overlay = None
        with mock.patch("truepov.launcher_api.save_overlay_cfg_file"):
            tl.LauncherWindow._reset_all_settings(win, include_launcher=True)
        self.assertTrue(win.cfg["insecure"])
        self.assertEqual(win.cfg["extra_args"], "-novid")

        # _prepare_api_watch ignores whitespace-only lock_player instead of returning 404
        win_w = types.SimpleNamespace(
            drop_banner=types.SimpleNamespace(_parsing=False),
            _ready_assets=({"players": []}, None, None),
            _ready_raw_dem=Path("x.dem"),
            _apply_remote_lock=mock.Mock(return_value=(False, "should not be called")),
            _prepare_watch_stage=lambda: ({"gen": 1}, ""),
            showMinimized=lambda: None,
        )
        res = tl.LauncherWindow._prepare_api_watch(win_w, {"lock_player": "   "})
        self.assertIsInstance(res, dict)
        win_w._apply_remote_lock.assert_not_called()

    def test_web_overlay_ws_rejects_empty_origin_and_non_ascii_key(self):
        wsrv = start_web_overlay_server(port=0)
        assert wsrv is not None
        try:
            self.assertTrue(wsrv._allowed_ws_origin(None))
            self.assertFalse(wsrv._allowed_ws_origin(""))
            self.assertFalse(wsrv._allowed_ws_origin("   "))

            with socket.create_connection(("127.0.0.1", wsrv.port), timeout=2) as s:
                s.sendall(
                    (
                        f"GET /ws HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{wsrv.port}\r\n"
                        f"Origin: \r\n"
                        f"Upgrade: websocket\r\n"
                        f"Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                        f"\r\n"
                    ).encode("ascii")
                )
                resp = s.recv(1024)
            self.assertIn(b"403 Forbidden", resp)

            with socket.create_connection(("127.0.0.1", wsrv.port), timeout=2) as s:
                s.sendall(
                    (
                        f"GET /ws HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{wsrv.port}\r\n"
                        f"Upgrade: websocket\r\n"
                        f"Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: \xff\xfe\r\n"
                        f"\r\n"
                    ).encode("latin-1")
                )
                resp = s.recv(1024)
            self.assertIn(b"400 Bad Request", resp)
        finally:
            wsrv.stop()

    def test_demo_extractor_empty_zst_stem_and_non_positive_tick_step(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bad_zst = tmp / ".zst"
            bad_zst.write_bytes(b"")
            with mock.patch.object(de, "CACHE_DIR", tmp / "cache"):
                with self.assertRaises(ValueError):
                    de.resolve_demo_file(bad_zst)

        monotonic, sampled, slices, _ = de._sample_tick_rows([10, 10, 20, 20], 20, 0)
        self.assertTrue(monotonic)
        self.assertEqual(sampled, [0, 1, 2, 3])
        self.assertEqual(len(slices), 2)

    def test_offscreen_qt_overlay_full_init_and_render(self):
        import subprocess
        import sys

        script = """
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from pathlib import Path
import tempfile
from truepov import config as _cfg_mod, models as _models_mod, netcon as _netcon_mod, overlay as _ov_mod, win32 as _win32_mod

_win32_mod.user32.GetAsyncKeyState = lambda *_: 0
_ov_mod.load_overlay_cfg_file = lambda *a, **kw: _cfg_mod.load_overlay_cfg_file(
    Path(tempfile.gettempdir()) / "__truepov_test_nonexistent_overlay_cfg__.json"
)

class _OffscreenOverlay(_ov_mod.TruePovOverlay):
    def _register_hotkeys(self): pass
    def _unregister_hotkeys(self): pass
    def _apply_win32_styles(self, click_through: bool): pass

app = QApplication.instance() or QApplication(sys.argv)
data, pm, lpm = _ov_mod.load_preview_overlay_assets()
# Populate rich demo fields to exercise all _init_demo_state code paths (bisect, shots, kills, voice, etc.)
data["players"] = [
    {"idx": 0, "steamid": "76561198000000001", "name": "Alice", "init_team": 3, "voice_slot": 0, "ping": 25},
    {"idx": 1, "steamid": "76561198000000002", "name": "Bob", "init_team": 2, "voice_slot": 1, "ping": 30},
]
data["rounds"] = [{"start_tick": 10, "freeze_end_tick": 20, "end_tick": 60}]
data["shots"] = [[[25, 100, 100, 0, 1, 1]], []]
data["kills"] = [[30], []]
data["kill_events"] = [[[30, 1]], []]
data["voice_intervals"] = [[[20, 40]], []]
data["has_voice"] = True
data["nade_throws"] = [[24, 0, "flash", 3]]

sync = _models_mod.SyncState()
netcon = _netcon_mod.NetconWorker(sync, auto_cvars=False)
ov = _OffscreenOverlay(data, pm, lpm, sync, netcon)
ov.timer.stop()
ov.resize(400, 440)
for sq, em in ((False, False), (True, False), (False, True)):
    ov.cfg["square"] = sq
    ov.edit_mode = em
    img = QImage(400, 440, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    ov.render(img)
    raw = bytes(img.constBits())[: 400 * 440 * 4]
    assert sum(1 for b in raw[3::4] if b > 0) > 20000
ov.close()
"""
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(Path(__file__).resolve().parent.parent),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

    def test_hardened_http_ws_extractor_i18n_and_launcher_edges(self):
        from truepov import i18n

        # 1. Oversized digit strings rejected cleanly without ValueError
        huge = "9" * 5000
        self.assertIsNone(config._steamid64_to_accountid(huge))
        self.assertIsNone(tl.LauncherWindow._parse_strict_int(huge))

        # 2. _ctl_timescale rejects out-of-range values with 400
        fake_win = types.SimpleNamespace(netcon=mock.Mock())
        for bad_ts in (0.05, 10.5, float("nan"), True):
            code, _ = tl.LauncherWindow._ctl_timescale(fake_win, "timescale", {"value": bad_ts})
            self.assertEqual(code, 400)
        fake_win.netcon.send_cmd.assert_not_called()

        # 3. 3-subtag BCP 47 normalization & null catalog entry skipping
        self.assertEqual(i18n.normalize_language("zh-Hant-TW"), "zh-TW")
        self.assertEqual(i18n.normalize_language("zh_Hant_HK"), "zh-TW")
        self.assertEqual(i18n.normalize_language("zh-Hans-CN"), "zh-CN")

        # 4. demo_extractor NA handling: string "NaN"/"inf" preserved; round_freeze_end None/NaN & inventory None safe
        self.assertFalse(de._is_na("NaN"))
        self.assertFalse(de._is_na("inf"))
        self.assertTrue(de._is_na(float("nan")))
        self.assertTrue(de._is_na(None))
        rounds, _, freeze_ticks, _, _ = de._extract_rounds_and_bombs(
            {
                "round_freeze_end": {"tick": [None, float("nan"), 300]},
                "round_end": {"tick": [1000]},
            }
        )
        self.assertEqual(freeze_ticks, [300])
        self.assertEqual(len(rounds), 1)
        ov_meta = de._parse_overview_txt('"pos_x" "bad" "scale" "0" "pos_y" "nan"', "de_test")
        self.assertEqual(ov_meta["scale"], 5.5)
        self.assertEqual(ov_meta["pos_x"], -2000.0)

        # 5. Truncated POST body returns 400 & single-player GSI preserves existing observer slots/names
        sync = models.SyncState()
        sync.gsi_observer_slots = {"76561198000000002": 2}
        sync.gsi_player_names = {"76561198000000002": "Bob"}
        srv = http_server.start_local_http_server(
            sync,
            api_handler=lambda m, p, q, b: (200, {"ok": True}),
            api_token="tok",
            port=0,
        )
        port = srv.server_port
        try:
            # Truncated body -> 400
            with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
                req = (
                    f"POST /settings HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\n"
                    f"Authorization: Bearer tok\r\n"
                    f"Content-Type: application/json\r\n"
                    f"Content-Length: 50\r\n"
                    f"Connection: close\r\n\r\n"
                    f"{{\"a\":1"
                ).encode("utf-8")
                s.sendall(req)
                s.shutdown(socket.SHUT_WR)
                resp_raw = s.recv(1024)
            self.assertIn(b"400", resp_raw.split(b"\r\n", 1)[0])

            # Single-player GSI packet without allplayers merges instead of wiping
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            gsi_body = json.dumps(
                {
                    "player": {
                        "activity": "playing",
                        "steamid": "76561198000000001",
                        "name": "Alice",
                        "observer_slot": 1,
                    }
                }
            )
            conn.request("POST", "/", body=gsi_body)
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            conn.close()
            import time as _time
            deadline = _time.monotonic() + 1.0
            while _time.monotonic() < deadline:
                with sync.lock:
                    if "76561198000000001" in sync.gsi_observer_slots:
                        break
                _time.sleep(0.01)
            with sync.lock:
                self.assertEqual(sync.gsi_observer_slots["76561198000000001"], 1)
                self.assertEqual(sync.gsi_observer_slots["76561198000000002"], 2)
                self.assertEqual(sync.gsi_player_names["76561198000000002"], "Bob")
        finally:
            srv.shutdown()
            srv.server_close()

        # 6. WebOverlayServer closes socket cleanly on bind OSError (no ResourceWarning)
        busy_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        busy_sock.bind(("127.0.0.1", 0))
        busy_sock.listen(1)
        busy_port = busy_sock.getsockname()[1]
        try:
            self.assertIsNone(start_web_overlay_server(port=busy_port))
        finally:
            busy_sock.close()


if __name__ == "__main__":
    unittest.main()
