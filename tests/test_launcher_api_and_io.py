from __future__ import annotations

import io
import os
import tempfile
import threading
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import truepov_launcher
from tools import demo_extractor
from truepov import config as tp_config, http_server as tp_http, launcher_api as tp_api, models as tp_models, win32 as tp_win32

ROOT = Path(__file__).resolve().parent.parent


class _FakeSkipOverlay:
    def __init__(self, active_skip=None):
        self.active_skip = active_skip


class _FakeSettingsWin:
    def __init__(self):
        self.info_refreshes = 0

    def refresh_info(self):
        self.info_refreshes += 1


class _FakeOverlay:
    def __init__(self):
        self._last_jump_status = ""
        self.skip_banner_overlay = _FakeSkipOverlay(None)
        self.settings_win = _FakeSettingsWin()
        self.jump_round_result = None
        self.jump_kill_result = None
        self.jump_locked_to_ok = True
        self.skip_death_wait_ok = True
        self.active_death_skip = None
        self.manual_seeks: list[int] = []

    def jump_to_round(self, r_num: int):
        return self.jump_round_result

    def jump_locked_round(self, delta: int):
        return self.jump_round_result

    def jump_to_locked_kill(self, k_num: int):
        return self.jump_kill_result

    def jump_locked_kill(self, delta: int):
        return self.jump_kill_result

    def _jump_locked_to(self, tick: int, now=None) -> bool:
        return self.jump_locked_to_ok

    def _on_manual_seek(self, tick: int, clear_pending: bool = False):
        self.manual_seeks.append(tick)

    def _get_active_death_skip(self):
        return self.active_death_skip

    def skip_death_wait_now(self) -> bool:
        return self.skip_death_wait_ok


class LauncherApiAndIoTests(unittest.TestCase):
    def test_atomic_write_text_replaces_cleanly_and_cleans_tmp_on_error(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "cfg.json"
            tp_config.atomic_write_text(target, '{"v": 1}')
            self.assertEqual(target.read_text(encoding="utf-8"), '{"v": 1}')
            self.assertEqual(list(Path(td).glob("*.tmp")), [])

            with mock.patch("os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    tp_config.atomic_write_text(target, '{"v": 2}')

            self.assertEqual(target.read_text(encoding="utf-8"), '{"v": 1}')
            self.assertEqual(list(Path(td).glob("*.tmp")), [])

    def test_resolve_demo_zip_avoids_same_inner_name_collision(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            cache_dir = tmp_root / "cache"
            z1 = tmp_root / "match_a.zip"
            z2 = tmp_root / "match_b.zip"
            with zipfile.ZipFile(z1, "w") as zf:
                zf.writestr("__MACOSX/._match.dem", b"APPLE_DOUBLE_JUNK")
                zf.writestr("match.dem", b"DEMO_CONTENT_ALPHA")
            with zipfile.ZipFile(z2, "w") as zf:
                zf.writestr("match.dem", b"DEMO_CONTENT_BETA_LONGER")

            with mock.patch.object(demo_extractor, "CACHE_DIR", cache_dir):
                out1 = demo_extractor.resolve_demo_file(z1)
                out2 = demo_extractor.resolve_demo_file(z2)

            self.assertNotEqual(out1, out2)
            self.assertEqual(out1.read_bytes(), b"DEMO_CONTENT_ALPHA")
            self.assertEqual(out2.read_bytes(), b"DEMO_CONTENT_BETA_LONGER")
            self.assertEqual(list(cache_dir.glob("*.tmp")), [])

    def test_extractor_zst_collision_cache_key_pruning_bomb_events_and_c4_resilience(self):
        import zstandard as zstd

        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            cache_dir = tmp_root / "cache"
            cache_dir.mkdir()

            # Two .zst files with identical names in different directories must not collide
            d1 = tmp_root / "dir1"
            d2 = tmp_root / "dir2"
            d1.mkdir()
            d2.mkdir()
            cctx = zstd.ZstdCompressor()
            zst1 = d1 / "same.dem.zst"
            zst2 = d2 / "same.dem.zst"
            zst1.write_bytes(cctx.compress(b"ALPHA_ZST_DEMO"))
            zst2.write_bytes(cctx.compress(b"BETA_ZST_DEMO_2"))

            with mock.patch.object(demo_extractor, "CACHE_DIR", cache_dir):
                out1 = demo_extractor.resolve_demo_file(zst1)
                out2 = demo_extractor.resolve_demo_file(zst2)
                self.assertNotEqual(out1, out2)
                self.assertEqual(out1.read_bytes(), b"ALPHA_ZST_DEMO")
                self.assertEqual(out2.read_bytes(), b"BETA_ZST_DEMO_2")

                # Cancel token aborts resolve cleanly
                cancel_ev = threading.Event()
                cancel_ev.set()
                with self.assertRaises(demo_extractor.ParseCancelled):
                    demo_extractor.resolve_demo_file(zst1, cancel_event=cancel_ev)

                # get_cache_path includes tick_step
                p1 = demo_extractor.get_cache_path(out1, tick_step=1)
                p2 = demo_extractor.get_cache_path(out1, tick_step=2)
                self.assertNotEqual(p1, p2)

            # prune_cache_dir cleans stale .tmp and evicts oldest json while protecting active & crash log
            p_old = cache_dir / "old.json"
            p_mid = cache_dir / "mid.json"
            p_new = cache_dir / "new.json"
            p_tmp = cache_dir / ".stale.tmp"
            p_log = cache_dir / "truepov_crash.log"
            for idx, p in enumerate((p_old, p_mid, p_new)):
                p.write_text("{}", encoding="utf-8")
                os.utime(p, (1000 + idx * 10, 1000 + idx * 10))
            p_tmp.write_text("partial", encoding="utf-8")
            os.utime(p_tmp, (10, 10))
            p_log.write_text("log", encoding="utf-8")
            demo_extractor.prune_cache_dir(cache_dir, max_json_files=1, protect=(p_new,), tmp_max_age_sec=60.0)
            self.assertFalse(p_tmp.exists())
            self.assertFalse(p_old.exists())
            self.assertTrue(p_new.exists())
            self.assertTrue(p_log.exists())

        # _is_na catches +/-inf; _decode_vtex_to_png rejects truncated bytes safely
        self.assertTrue(demo_extractor._is_na(float("inf")))
        self.assertTrue(demo_extractor._is_na(float("-inf")))
        self.assertFalse(demo_extractor._decode_vtex_to_png(b"short", Path("ignored.png")))

        # build_round_facts respects explicit bomb_defused even after 39s clutch defuse
        rounds = [{"id": 0, "start_tick": 100, "freeze_end_tick": 200, "end_tick": 4000}]
        frames = [
            [3872, 1, [[0, 0.0, 0.0, 0.0, 0.0, 3, 1, "blue", 0, []], [1, 10.0, 0.0, 0.0, 0.0, 2, 0, "yellow", 0, []]]],
        ]
        bomb_events = [
            {"type": "bomb_planted", "tick": 1000, "user_sid": "2"},
            {"type": "bomb_defused", "tick": 3530, "user_sid": "1"},  # 39.53s after plant!
        ]
        facts = demo_extractor.build_round_facts(rounds, frames, [3872], bomb_events, tickrate=64.0)
        self.assertEqual(facts[0]["winner"], 3)
        self.assertEqual(facts[0]["reason"], "defused")

        # _collect_c4_timeline skips malformed/non-finite entries without crashing
        class _MockC4Proc:
            returncode = 0
            def communicate(self, timeout=None):
                return (
                    b'{"events": ["bad", [100, "dropped", "NaN", 0, 0, "", []], [200, "planted", 1.5, 2.5, 3.5, "s1", ["s2"]]]}',
                    None,
                )

        tl = demo_extractor._collect_c4_timeline(_MockC4Proc(), {"s1": 0, "s2": 1})
        self.assertEqual(tl, [[200, "planted", 1.5, 2.5, 3.5, 0, [1]]])

    def test_parse_demo_recovers_from_corrupt_cache_and_cleans_up_c4_proc(self):
        class _FakeProc:
            def __init__(self):
                self.killed = False
                self.waited = False

            def poll(self):
                return None if not self.killed else -9

            def kill(self):
                self.killed = True

            def wait(self, timeout=None):
                self.waited = True
                return -9

        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            cache_dir = tmp_root / "cache"
            cache_dir.mkdir()
            dem = tmp_root / "test.dem"
            dem.write_bytes(b"fake-demo-bytes")

            with mock.patch.object(demo_extractor, "CACHE_DIR", cache_dir):
                cache_json = demo_extractor.get_cache_path(dem)
                cache_json.write_text("{corrupt json", encoding="utf-8")
                fake_proc = _FakeProc()

                with (
                    mock.patch.object(demo_extractor, "_start_c4_extractor", return_value=fake_proc),
                    mock.patch.object(demo_extractor, "DemoParser", side_effect=RuntimeError("boom")),
                ):
                    with self.assertRaises(RuntimeError):
                        demo_extractor.parse_demo(dem)

                self.assertFalse(cache_json.exists())
                self.assertTrue(fake_proc.killed)
                self.assertTrue(fake_proc.waited)

    def test_win32_monitor_ctypes_signatures_declared(self):
        self.assertIsNotNone(tp_win32.user32.MonitorFromWindow.argtypes)
        self.assertEqual(len(tp_win32.user32.MonitorFromWindow.argtypes), 2)
        self.assertIsNotNone(tp_win32.user32.GetMonitorInfoW.argtypes)
        self.assertEqual(len(tp_win32.user32.GetMonitorInfoW.argtypes), 2)

    def test_event_broadcaster_tracks_ever_subscribed(self):
        bus = tp_http.EventBroadcaster()
        self.assertFalse(bus.has_subscribers())
        self.assertFalse(bus.has_ever_subscribed())
        bus.add_subscriber()
        self.assertTrue(bus.has_subscribers())
        self.assertTrue(bus.has_ever_subscribed())
        bus.remove_subscriber()
        self.assertFalse(bus.has_subscribers())
        self.assertTrue(bus.has_ever_subscribed())

    def test_control_jump_and_skip_error_mapping(self):
        ov = _FakeOverlay()
        win = types.SimpleNamespace(
            overlay=ov,
            _require_demo_overlay=lambda: None,
        )
        lw = truepov_launcher.LauncherWindow

        code, body = lw._ctl_jump_round(win, "jump_round", {"delta": 0})
        self.assertEqual(code, 400)
        self.assertIn("non-zero", body["error"])

        code, _ = lw._ctl_jump_round(win, "jump_round", {"round": True})
        self.assertEqual(code, 400)

        ov._last_jump_status = "disconnected"
        code, body = lw._ctl_jump_round(win, "jump_round", {"delta": 1})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], tp_api._NETCON_DISCONNECTED_MSG)

        ov._last_jump_status = "at_first"
        code, body = lw._ctl_jump_round(win, "jump_round", {"delta": -1})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], "Already at first round")

        ov._last_jump_status = "at_last"
        code, body = lw._ctl_jump_round(win, "jump_round", {"delta": 1})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], "Already at last round")

        ov._last_jump_status = "disconnected"
        code, body = lw._ctl_jump_kill(win, "jump_kill", {"delta": 1})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], tp_api._NETCON_DISCONNECTED_MSG)

        ov.jump_locked_to_ok = False
        code, body = lw._ctl_jump_tick(win, "jump_tick", {"tick": 500})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], tp_api._NETCON_DISCONNECTED_MSG)
        self.assertEqual(ov.manual_seeks, [])

        ov.jump_locked_to_ok = True
        code, body = lw._ctl_jump_tick(win, "jump_tick", {"tick": 500})
        self.assertEqual(code, 200)
        self.assertEqual(ov.manual_seeks, [500])

        code, body = lw._ctl_skip_now(win, "skip_now", {})
        self.assertEqual((code, body), (200, {"ok": True, "skipped": False}))

        ov.skip_banner_overlay.active_skip = tp_models.DeathSkip(
            2, 1000, 0.5, 3.0, 5.0, "Next Round", (1, 900), 1.0
        )
        ov.skip_death_wait_ok = False
        code, body = lw._ctl_skip_now(win, "skip_now", {})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], tp_api._NETCON_DISCONNECTED_MSG)

        ov.skip_death_wait_ok = True
        code, body = lw._ctl_skip_now(win, "skip_now", {})
        self.assertEqual((code, body), (200, {"ok": True, "skipped": True}))

    def test_edit_mode_control_and_renamed_action_hints(self):
        lw = truepov_launcher.LauncherWindow
        ov = types.SimpleNamespace(edit_mode=False)
        ov._toggle_edit_mode = lambda: setattr(ov, "edit_mode", not ov.edit_mode)
        synced = []
        win = types.SimpleNamespace(
            overlay=ov,
            _require_settings_overlay=lambda: None,
            _sync_settings_btn_state=lambda: synced.append(ov.edit_mode),
        )

        code, body = lw._ctl_edit_mode(win, "set_edit_mode", {"enabled": True})
        self.assertEqual((code, body), (200, {"ok": True, "edit_mode": True}))
        code, body = lw._ctl_edit_mode(win, "toggle_edit_mode", {})
        self.assertEqual((code, body), (200, {"ok": True, "edit_mode": False}))
        self.assertEqual(synced, [True, False])

        # Renamed actions return clear 400 hints
        stub_win = types.SimpleNamespace(
            **{
                name: getattr(lw, name).__get__(types.SimpleNamespace(), lw)
                for name in dir(lw)
                if name.startswith("_ctl_")
            }
        )
        for old_act, new_act in (("set_calib", "set_edit_mode"), ("toggle_calib", "toggle_edit_mode")):
            code, body = lw._handle_control_action(stub_win, {"action": old_act})
            self.assertEqual(code, 400)
            self.assertIn(f"renamed to '{new_act}'", body["error"])

    def test_handle_http_api_watch_executes_stage_off_ui_thread(self):
        ui_calls: list[str] = []
        stage_threads: list[int] = []
        finished_args: list[tuple[int, bool, str]] = []

        def fake_call_on_ui(fn, timeout=10.0):
            ui_calls.append("ui")
            return (True, fn(), None)

        def fake_exec(raw_dem, cs2_dir, radar_on, insecure, extra_args, *, expected_gen=None):
            stage_threads.append(threading.get_ident())
            self.assertEqual(len(ui_calls), 1)
            self.assertEqual(expected_gen, 7)
            return (True, "launching")

        def fake_finished(gen, ok, detail):
            finished_args.append((gen, ok, detail))
            return True

        win = types.SimpleNamespace(
            _closing=False,
            _call_on_ui=fake_call_on_ui,
            _prepare_api_watch=lambda payload: {
                "gen": 7,
                "raw_dem": Path("demo.dem"),
                "cs2_dir": Path("cs2"),
                "radar_on": True,
                "insecure": True,
                "extra_args": "",
            },
            _execute_watch_stage=fake_exec,
            _on_watch_finished=fake_finished,
        )

        code, body = truepov_launcher.LauncherWindow._handle_http_api(
            win, "POST", "/control", {}, {"action": "watch"}
        )
        self.assertEqual(code, 200)
        self.assertEqual(body, {"ok": True, "action": "watch", "mode": "launching"})
        self.assertEqual(stage_threads, [threading.get_ident()])
        self.assertEqual(len(ui_calls), 2)
        self.assertEqual(finished_args, [(7, True, "launching")])

    def test_forward_to_running_instance_lock_player_and_http_error(self):
        with tempfile.TemporaryDirectory() as td:
            tok_path = Path(td) / "api_token"
            info_path = Path(td) / "api_info.json"
            tok_path.write_text("secret-token", encoding="utf-8")

            sent_payloads: list[dict] = []

            def fake_send_ok(api_url, token, payload):
                sent_payloads.append(payload)
                return (True, 200, "")

            with (
                mock.patch.object(truepov_launcher, "API_TOKEN_PATH", tok_path),
                mock.patch.object(truepov_launcher, "API_INFO_PATH", info_path),
                mock.patch.object(truepov_launcher, "_send_control_request", side_effect=fake_send_ok),
            ):
                reached = truepov_launcher._forward_to_running_instance(None, lock_player="donk")
            self.assertTrue(reached)
            self.assertEqual(sent_payloads, [{"action": "lock_player", "enabled": True, "player": "donk"}])

            stderr_buf = io.StringIO()
            with (
                mock.patch.object(truepov_launcher, "API_TOKEN_PATH", tok_path),
                mock.patch.object(truepov_launcher, "API_INFO_PATH", info_path),
                mock.patch.object(
                    truepov_launcher,
                    "_send_control_request",
                    return_value=(False, 404, "HTTP 404: Preset not found"),
                ),
                mock.patch("sys.stderr", stderr_buf),
            ):
                reached_err = truepov_launcher._forward_to_running_instance(None, preset="missing")
            self.assertTrue(reached_err)
            self.assertIn("Preset not found", stderr_buf.getvalue())

            with (
                mock.patch.object(truepov_launcher, "API_TOKEN_PATH", tok_path),
                mock.patch.object(truepov_launcher, "API_INFO_PATH", info_path),
                mock.patch.object(
                    truepov_launcher,
                    "_send_control_request",
                    return_value=(False, None, "connection refused"),
                ),
            ):
                reached_down = truepov_launcher._forward_to_running_instance(None)
            self.assertFalse(reached_down)

    def test_unused_cs_italy_removed_and_nuget_version_pinned(self):
        self.assertNotIn("cs_italy", demo_extractor.SUPPORTED_MAPS)
        self.assertFalse((ROOT / "maps" / "cs_italy.json").exists())
        self.assertFalse((ROOT / "maps" / "cs_italy_bg.jpg").exists())
        csproj = (ROOT / "tools" / "c4_extractor" / "c4_extractor.csproj").read_text(encoding="utf-8")
        self.assertNotIn('Version="*"', csproj)
        self.assertIn('Version="0.47.1"', csproj)


if __name__ == "__main__":
    unittest.main()
