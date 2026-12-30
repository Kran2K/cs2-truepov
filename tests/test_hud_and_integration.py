from __future__ import annotations

import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

import truepov_launcher as tl
from truepov import win32 as tp_win32
from truepov.config import (
    DEFAULT_OVERLAY_CFG,
    KEY_A,
    KEY_D,
    KEY_LMB,
    KEY_SHIFT,
    KEY_SPACE,
    KEY_W,
    KEYSTROKE_STYLE_KEYS,
    load_overlay_cfg_file,
)
from truepov.i18n import get_language, set_language
from truepov.models import (
    DeathSkip,
    FinalRoundPause,
    HalftimeSkip,
    SaveSkip,
    SyncState,
    UtilityChatMessage,
    UtilityHitCard,
    VoiceSpeaker,
)
from truepov.overlay import TruePovOverlay, load_preview_overlay_assets
from truepov.ui_theme import ConfirmActionButton


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _render_nonzero_alpha(widget) -> int:
    w = max(1, widget.width())
    h = max(1, widget.height())
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    widget.render(img)
    raw = bytes(img.constBits())[: w * h * 4]
    return sum(1 for b in raw[3::4] if b > 0)


class HudAndIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _ensure_qapp()

    def setUp(self):
        self._prev_lang = get_language()
        set_language("en")
        self._tmp_dir = tempfile.TemporaryDirectory()
        tmp_root = Path(self._tmp_dir.name)
        self._cfg_patcher = mock.patch.object(
            tl, "LAUNCHER_CFG_PATH", tmp_root / "launcher_config.json"
        )
        self._ov_cfg_patcher = mock.patch(
            "truepov.overlay.load_overlay_cfg_file",
            side_effect=lambda *a, **kw: load_overlay_cfg_file(tmp_root / "overlay_config.json"),
        )
        self._key_patcher = mock.patch.object(tp_win32.user32, "GetAsyncKeyState", return_value=0)
        self._cfg_patcher.start()
        self._ov_cfg_patcher.start()
        self._key_patcher.start()

    def tearDown(self):
        self._key_patcher.stop()
        self._ov_cfg_patcher.stop()
        self._cfg_patcher.stop()
        self._tmp_dir.cleanup()
        set_language(self._prev_lang)

    def _make_overlay(self):
        data, pm, lpm = load_preview_overlay_assets()
        data["players"] = [
            {"idx": 0, "steamid": "76561198000000001", "name": "Alice", "init_team": 3, "voice_slot": 0, "ping": 25},
            {"idx": 1, "steamid": "76561198000000002", "name": "Bob", "init_team": 2, "voice_slot": 1, "ping": 30},
        ]
        sync = SyncState()
        netcon = mock.Mock()
        netcon.is_connected.return_value = False
        netcon.send_cmd.return_value = False
        netcon.set_voice_indices.return_value = False
        mock_web = mock.Mock()
        mock_web.port = 8767
        mock_web.url = "http://127.0.0.1:8767"
        mock_web.client_count.return_value = 0
        mock_web.has_clients.return_value = False
        ov = TruePovOverlay(data, pm, lpm, sync, netcon, web_overlay_server=mock_web)
        ov.timer.stop()
        return ov

    def test_all_six_hud_overlays_render_and_clamp_placement(self):
        with (
            mock.patch("truepov.overlay.start_web_overlay_server", return_value=None),
            mock.patch("truepov.overlay.save_overlay_cfg_file"),
        ):
            ov = self._make_overlay()
            try:
                cs_rect = (50, 40, 1280, 720, True)

                # 1. KeystrokeOverlay across all 6 styles
                ko = ov.keystroke_overlay
                ov.has_keystrokes = True
                ko.display_mask = KEY_W | KEY_A | KEY_SHIFT | KEY_SPACE | KEY_LMB
                for style in KEYSTROKE_STYLE_KEYS:
                    ov.cfg["keys_style"] = style
                    ov.cfg["keys_rel_x"] = 0.99
                    ov.cfg["keys_rel_y"] = 0.99
                    ko.update_placement(cs_rect)
                    self.assertGreater(_render_nonzero_alpha(ko), 200, f"Keystroke style {style} rendered empty")
                    self.assertLessEqual(ko.x() + ko.width(), 50 + 1280)
                    self.assertLessEqual(ko.y() + ko.height(), 40 + 720)

                # 2. StrafeOverlay in both gauge & graph modes
                so = ov.strafe_overlay
                so.display_speed = 215.0
                so.weapon_max_speed = 215
                so.is_airborne = False
                so.display_key_mask = KEY_D
                so.spans = [(0.1, 0.4, 2), (0.5, 0.85, -3)]
                so.vel_samples = [
                    (0.1, 215.0, 215, False, True),
                    (0.4, 30.0, 215, False, True),
                    (0.7, 190.0, 215, True, True),
                    (0.95, 60.0, 215, False, True),
                ]
                so.recent_shots = [(0.42, 25, 215, 1, 0, 2), (0.8, 180, 215, 0, 1, 1)]
                so.recent_hits = [0.65]
                so.recent_deaths = [(0.9, 120.0)]
                for mode in ("gauge", "graph"):
                    ov.cfg["strafe_style"] = mode
                    so.update_placement(cs_rect)
                    self.assertGreater(_render_nonzero_alpha(so), 300, f"Strafe mode {mode} rendered empty")

                # 3. UtilityHitOverlay with flash, he, and fire cards (with kills & burning)
                uo = ov.utility_hit_overlay
                uo.active_hits = [
                    UtilityHitCard("flash", 100, 2, 3.4, 0.7, 1.0, 0, False),
                    UtilityHitCard("he", 120, 1, 58.0, 0.5, 1.0, 2, False),
                    UtilityHitCard("fire", 140, 1, 42.0, 0.8, 1.0, 1, True),
                ]
                uo.update_placement(cs_rect)
                self.assertGreater(_render_nonzero_alpha(uo), 300)

                # 4. UtilityChatOverlay
                co = ov.utility_chat_overlay
                co.active_messages = [
                    UtilityChatMessage(3, (126, 206, 252), "Alice", "smoke", 1.0, "Mid"),
                    UtilityChatMessage(3, (246, 238, 72), "Bob", "flash", 0.8, "A Ramp"),
                ]
                co.update_placement(cs_rect)
                self.assertGreater(_render_nonzero_alpha(co), 100)

                # 5. VoiceOverlay
                vo = ov.voice_overlay
                vo.active_speakers = [
                    VoiceSpeaker(0, "Alice", 3, (126, 206, 252), True, True, 1.0, False, 0.0, "Mid"),
                    VoiceSpeaker(1, "Bob", 2, (255, 166, 62), False, False, 0.9, True, 0.6, "A Site"),
                ]
                vo.update_placement(cs_rect)
                self.assertGreater(_render_nonzero_alpha(vo), 300)

                # 6. SkipBannerOverlay across all 4 SkipBanner variants + click-to-cancel
                sbo = ov.skip_banner_overlay
                for banner in (
                    DeathSkip(1, 1000, 0.5, 1.5, 3.0, "Next Round", (0, 500), 1.0),
                    SaveSkip(1, 1000, 0.4, 2.0, 4.0, "save_skip", "Skip to Next Round", (0, 600), 1.0),
                    HalftimeSkip(1, 1000, 0.6, 1.2, 4.0, "Skip to Next Round", (0, 700), 1.0),
                    FinalRoundPause(1, 1600, 0.3, 2.1, 3.0, "Pausing Demo", 1.0),
                ):
                    sbo.active_skip = banner
                    sbo.update_placement(cs_rect)
                    self.assertGreater(_render_nonzero_alpha(sbo), 300)

                sbo.active_skip = DeathSkip(1, 1000, 0.5, 1.5, 3.0, "Next Round", (0, 500), 1.0)
                ov._active_skip = sbo.active_skip
                ov.edit_mode = False
                press = QMouseEvent(
                    QEvent.MouseButtonPress,
                    QPointF(10.0, 10.0),
                    QPointF(10.0, 10.0),
                    Qt.LeftButton,
                    Qt.LeftButton,
                    Qt.NoModifier,
                )
                sbo.mousePressEvent(press)
                self.assertIsNone(ov._active_skip)
            finally:
                ov.quit_overlay()

    def test_hotkey_button_capture_validation_and_swap(self):
        with (
            mock.patch("truepov.overlay.start_web_overlay_server", return_value=None),
            mock.patch("truepov.overlay.save_overlay_cfg_file"),
        ):
            ov = self._make_overlay()
            try:
                sw = ov.settings_win
                btn = sw.btn_key_enemies

                # Start capture & cancel with Esc
                btn._toggle_capture()
                self.assertTrue(btn._capturing)
                btn.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
                self.assertFalse(btn._capturing)
                self.assertEqual(ov.cfg["key_enemies"], "F7")

                # Tab is blocked
                btn._toggle_capture()
                handled = btn.event(QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.NoModifier))
                self.assertTrue(handled)
                self.assertFalse(btn._capturing)
                self.assertFalse(sw.lbl_hotkey_status.isHidden())
                self.assertTrue(bool(sw.lbl_hotkey_status.text()))

                # Meta (Win) modifier is blocked
                btn._toggle_capture()
                btn.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F6, Qt.MetaModifier))
                self.assertFalse(btn._capturing)
                self.assertEqual(ov.cfg["key_enemies"], "F7")

                # Shift+A (typing key without Ctrl/Alt) is blocked
                btn._toggle_capture()
                btn.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.ShiftModifier))
                self.assertFalse(btn._capturing)
                self.assertEqual(ov.cfg["key_enemies"], "F7")

                # Valid Ctrl+F6 applies cleanly
                btn._toggle_capture()
                btn.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F6, Qt.ControlModifier))
                self.assertFalse(btn._capturing)
                self.assertEqual(ov.cfg["key_enemies"], "Ctrl+F6")

                # Assigning existing key_settings ("F8") swaps both cleanly
                btn._toggle_capture()
                btn.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F8, Qt.NoModifier))
                self.assertEqual(ov.cfg["key_enemies"], "F8")
                self.assertEqual(ov.cfg["key_settings"], "Ctrl+F6")
            finally:
                ov.quit_overlay()

    def test_reload_demo_and_launcher_port_rebind_and_death_jump_api(self):
        with (
            mock.patch("truepov.overlay.start_web_overlay_server", return_value=None),
            mock.patch("truepov.overlay.save_overlay_cfg_file"),
        ):
            ov = self._make_overlay()
            try:
                # Apply settings: valid succeeds, out-of-range rejected
                clean, errs = ov.apply_settings({"radar_scale": 0.55})
                self.assertEqual(errs, [])
                self.assertAlmostEqual(clean["radar_scale"], 0.55, places=2)
                bad_clean, bad_errs = ov.apply_settings({"radar_scale": 5.0})
                self.assertEqual(bad_clean, {})
                self.assertTrue(bad_errs)

                # reload_demo clears feedback and disables lock if locked player missing in new demo
                ov.set_player_lock(True, "76561198000000001")
                self.assertTrue(ov._lock_enabled)
                ov.settings_win.remote_panel._set_feedback_key("remote.feedback.not_connected")
                new_data, pm, lpm = load_preview_overlay_assets()
                new_data["players"] = [
                    {"idx": 0, "steamid": "76561198000000099", "name": "Charlie", "init_team": 3, "voice_slot": 0, "ping": 20}
                ]
                ov.reload_demo(new_data, pm, lpm)
                self.assertFalse(ov._lock_enabled)
                self.assertEqual(ov._lock_target_sid, "")
                self.assertEqual(ov.settings_win.remote_panel._feedback_text, "")
            finally:
                ov.quit_overlay()

        # LauncherWindow._set_web_overlay_port rebind & failure preservation
        old_srv = mock.Mock()
        old_srv.port = 8767
        old_srv.url = "http://127.0.0.1:8767"
        new_srv = mock.Mock()
        new_srv.port = 8780
        new_srv.url = "http://127.0.0.1:8780"
        win_stub = types.SimpleNamespace(
            web_overlay_server=old_srv,
            _web_overlay_port=8767,
            overlay=None,
            _write_api_info=mock.Mock(),
        )
        with mock.patch.object(tl, "start_web_overlay_server", return_value=new_srv):
            self.assertTrue(tl.LauncherWindow._set_web_overlay_port(win_stub, 8780))
        old_srv.stop.assert_called_once()
        self.assertIs(win_stub.web_overlay_server, new_srv)
        self.assertEqual(win_stub._web_overlay_port, 8780)
        win_stub._write_api_info.assert_called_once()

        with mock.patch.object(tl, "start_web_overlay_server", return_value=None):
            self.assertFalse(tl.LauncherWindow._set_web_overlay_port(win_stub, 8781))
        self.assertEqual(win_stub._web_overlay_port, 8780)

        # _ctl_jump_death error and success mapping
        ov_mock = mock.Mock()
        ov_mock.jump_locked_death.return_value = (1, 3)
        ov_mock.jump_to_locked_death.return_value = (2, 3)
        ov_mock._last_jump_status = ""
        api_win = types.SimpleNamespace(
            overlay=ov_mock,
            _require_demo_overlay=lambda: None,
        )
        code, body = tl.LauncherWindow._ctl_jump_death(api_win, "jump_death", {"delta": 1})
        self.assertEqual((code, body), (200, {"ok": True, "death": 1, "total_deaths": 3}))
        code2, body2 = tl.LauncherWindow._ctl_jump_death(api_win, "jump_death", {"death": 2})
        self.assertEqual((code2, body2), (200, {"ok": True, "death": 2, "total_deaths": 3}))
        ov_mock.jump_locked_death.return_value = None
        ov_mock._last_jump_status = "no_death"
        code3, _ = tl.LauncherWindow._ctl_jump_death(api_win, "jump_death", {"delta": 1})
        self.assertEqual(code3, 409)

        # ConfirmActionButton two-step arm -> confirm & disarm
        confirmed = []
        cbtn = ConfirmActionButton("Reset", "Confirm?", lambda: confirmed.append(True), timeout_ms=5000)
        self.assertFalse(cbtn.armed)
        cbtn.click()
        self.assertTrue(cbtn.armed)
        self.assertEqual(cbtn.text(), "Confirm?")
        self.assertEqual(confirmed, [])
        cbtn.disarm()
        self.assertFalse(cbtn.armed)
        self.assertEqual(cbtn.text(), "Reset")
        cbtn.click()
        cbtn.click()
        self.assertEqual(confirmed, [True])
        self.assertFalse(cbtn.armed)

        # SyncState.snapshot() immutability & staleness check
        st = SyncState(gsi_connected=True, gsi_last_ts=100.0, activity="playing", gsi_observer_slots={"a": 1})
        snap_fresh = st.snapshot(now=102.0)
        self.assertTrue(snap_fresh.gsi_fresh)
        snap_stale = st.snapshot(now=106.0)
        self.assertFalse(snap_stale.gsi_fresh)
        st.gsi_observer_slots["b"] = 2
        self.assertEqual(snap_fresh.gsi_observer_slots, {"a": 1})


if __name__ == "__main__":
    unittest.main()
