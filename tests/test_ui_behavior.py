from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QFocusEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

import truepov_launcher as tl
from tools import web_overlay_server as wos
from truepov.config import DEFAULT_OVERLAY_CFG, STRAFE_WIDTH_MAX, load_overlay_cfg_file
from truepov.i18n import get_language, set_language, t
from truepov.models import SyncState
from truepov.overlay import TruePovOverlay, load_preview_overlay_assets
from truepov.ui_theme import ConfirmActionButton, DarkCheckBox


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class UiBehaviorTests(unittest.TestCase):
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
        self._cfg_patcher.start()
        self._ov_cfg_patcher.start()

    def tearDown(self):
        self._ov_cfg_patcher.stop()
        self._cfg_patcher.stop()
        self._tmp_dir.cleanup()
        set_language(self._prev_lang)

    def test_launcher_drop_banner_click_and_error_copy(self):
        banner = tl.DemoDropBanner()
        clicked = []
        banner.clicked.connect(lambda: clicked.append(True))

        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(20.0, 20.0),
            QPointF(20.0, 20.0),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        banner.mousePressEvent(press)
        self.assertEqual(clicked, [True])

        banner.set_state("Corrupted header", "", None, is_error=True)
        banner.mousePressEvent(press)
        self.assertEqual(len(clicked), 1)
        self.assertTrue(banner._copied_error)
        self.assertEqual(QApplication.clipboard().text(), "Corrupted header")

    def test_launcher_uses_dark_checkbox_and_clean_status(self):
        with (
            mock.patch.object(tl, "start_local_http_server", return_value=None),
            mock.patch.object(tl, "start_web_overlay_server", return_value=None),
            mock.patch.object(tl, "NetconWorker", return_value=mock.Mock()),
            mock.patch.object(tl, "ensure_gsi_installed"),
            mock.patch.object(tl, "atomic_write_text"),
            mock.patch.object(tl, "_fetch_latest_release_tag", return_value=None),
        ):
            win = tl.LauncherWindow()
            try:
                self.assertIsInstance(win.chk_insecure, DarkCheckBox)
                self.assertEqual(win.status_lbl.text(), "Ready")
                self.assertEqual(win.status_lbl.toolTip(), "")
                win._set_status_key("launcher.status.cs2_closed")
                self.assertEqual(win.status_lbl.toolTip(), "")

                self.assertEqual(win.focusPolicy(), Qt.ClickFocus)
                for btn in (win.pick_btn, win.watch_btn, win.settings_btn, win.chk_insecure):
                    self.assertEqual(btn.focusPolicy(), Qt.TabFocus)

                win.show()
                press = QMouseEvent(
                    QEvent.MouseButtonPress,
                    QPointF(4, 4),
                    QPointF(4, 4),
                    Qt.LeftButton,
                    Qt.LeftButton,
                    Qt.NoModifier,
                )
                win.args_edit.setFocus()
                win.eventFilter(win.pick_btn, press)
                self.assertFalse(win.args_edit.hasFocus())
                self.assertFalse(win.pick_btn.hasFocus())

                win.pick_btn.setFocus()
                win.mousePressEvent(press)
                self.assertFalse(win.pick_btn.hasFocus())

                win.drop_banner.set_state("demo.dem", "de_mirage")
                win.settings_btn.setFocus()
                win.drop_banner.mousePressEvent(press)
                self.assertFalse(win.settings_btn.hasFocus())
            finally:
                win._cleanup_resources()
                win.close()

    def test_settings_window_interactions_and_states(self):
        data, pm, lpm = load_preview_overlay_assets()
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

        with (
            mock.patch("truepov.overlay.start_web_overlay_server", return_value=None),
            mock.patch("truepov.overlay.save_overlay_cfg_file"),
        ):
            ov = TruePovOverlay(data, pm, lpm, sync, netcon, web_overlay_server=mock_web)
            try:
                sw = ov.settings_win
                self.assertEqual(sw._body_wrap.objectName(), "settingsBodyWrap")
                self.assertEqual(sw._status_pill.objectName(), "statusPill")
                self.assertEqual(sw._btn_header_close.focusPolicy(), Qt.NoFocus)

                # Preview mode hides redundant Preview Mode badge on Demo Remote
                sw.refresh_state()
                self.assertFalse(sw.remote_panel.info_lbl.isVisible())
                self.assertIs(sw.remote_panel.info_lbl.parent(), sw.remote_panel.card_nav)

                # Disabled Demo Remote nav buttons have no redundant disabled tooltips
                rp = sw.remote_panel
                for nav_btn in (
                    rp.btn_prev_round,
                    rp.btn_next_round,
                    rp.btn_prev_kill,
                    rp.btn_next_kill,
                    rp.btn_prev_death,
                    rp.btn_next_death,
                ):
                    self.assertFalse(nav_btn.isEnabled())
                    self.assertEqual(nav_btn.toolTip(), "")

                # Large Round/Kill/Death counters never left-clip in the Navigation card pill
                sw.show()
                with (
                    mock.patch.object(ov, "current_round_info", return_value=(31, 31)),
                    mock.patch.object(ov, "current_locked_kill_info", return_value=(45, 45)),
                    mock.patch.object(ov, "current_locked_death_info", return_value=(18, 19)),
                ):
                    rp.refresh_info()
                self.assertTrue(rp.info_lbl.isVisible())
                self.assertTrue(rp.info_lbl.text().startswith("Round 31/31"))
                self.assertFalse(bool(rp.info_lbl.alignment() & Qt.AlignRight))
                sw.hide()

                # TrueView Sync remains interactive when Radar is disabled
                ov.cfg["radar_enabled"] = False
                sw.refresh_labels()
                self.assertFalse(sw.cmb_hud_color.isEnabled())
                self.assertTrue(sw.sld_sync.isEnabled())
                self.assertTrue(sw.chk_trueview_sync.isEnabled())

                # Round Start slider stays interactive in Auto mode and leaves Auto on press
                self.assertTrue(rp._round_lead_auto)
                self.assertTrue(rp.sld_round_lead.isEnabled())
                self.assertEqual(rp.sld_round_lead.property("muted"), "true")
                rp._on_round_lead_pressed()
                self.assertFalse(rp._round_lead_auto)
                self.assertEqual(rp.sld_round_lead.property("muted"), "false")

                # Hotkey status label hides when empty, shows on warning, and retranslates on language switch
                sw.set_hotkey_status("")
                self.assertFalse(sw.lbl_hotkey_status.isVisible())
                sw.set_hotkey_status(t("settings.shortcuts.tab_blocked"), "#e5a95c", key="settings.shortcuts.tab_blocked")
                self.assertFalse(sw.lbl_hotkey_status.isHidden())
                set_language("ko")
                sw.retranslate_ui()
                self.assertEqual(sw.lbl_hotkey_status.text(), t("settings.shortcuts.tab_blocked", lang="ko"))
                set_language("en")
                sw.retranslate_ui()

                # ConfirmActionButton wired to quit_btn and btn_reset_layout
                self.assertIsInstance(sw.quit_btn, ConfirmActionButton)
                self.assertIsInstance(sw.btn_reset_layout, ConfirmActionButton)
                sw.btn_reset_layout.click()
                self.assertTrue(sw.btn_reset_layout.armed)
                sw._set_left_tab(0)
                self.assertFalse(sw.btn_reset_layout.armed)

                # SkipBannerOverlay shrinks cleanly to 0.50 scale
                ov.cfg["skip_banner_scale"] = 0.50
                self.assertAlmostEqual(ov.skip_banner_overlay._effective_scale(), 0.50, places=2)

                # Voice Off disables both Mute and Solo buttons; All mode sets disabled tooltip on Kill Reaction
                players = [
                    {"idx": 0, "name": "p1", "steamid": "76561198000000001", "init_team": 3, "voice_slot": 0},
                ]
                ov._is_preview = False
                ov.players = players
                ov.sid_to_idx = {p["steamid"]: p["idx"] for p in players}
                sw.populate_players(players)
                ov.cfg["voice_mode"] = "all"
                sw.refresh_voice_ui()
                self.assertFalse(sw.voice_panel.chk_voice_reaction.isEnabled())
                self.assertEqual(
                    sw.voice_panel.chk_voice_reaction.toolTip(),
                    t("voice.kill_reaction_disabled_tooltip"),
                )
                ov.cfg["voice_mode"] = "off"
                sw.refresh_voice_ui()
                _, _, _, btn_m, btn_s = sw.voice_panel._mixer_rows[0]
                self.assertFalse(btn_m.isEnabled())
                self.assertFalse(btn_s.isEnabled())

                # FocusOut on invalid web port resets to active port instead of clamping to 1024
                sw.spn_web_port.lineEdit().setText("80")
                sw.eventFilter(sw.spn_web_port.lineEdit(), QFocusEvent(QEvent.FocusOut))
                self.assertEqual(sw.spn_web_port.value(), 8767)
                self.assertFalse(sw.btn_apply_web_port.isEnabled())

                # Setup button opens /setup
                with mock.patch("truepov.settings_window.webbrowser.open") as m_open:
                    sw._on_open_web_setup()
                    m_open.assert_called_once_with("http://127.0.0.1:8767/setup")
            finally:
                ov.quit_overlay()

    def test_web_overlay_setup_html_consistency(self):
        html = wos.render_web_overlay_setup_html("en").decode("utf-8")
        for label in ("Radar", "Keystrokes", "Velocity / Strafe", "Utility Hit", "Voice HUD", "Skip Banner", "Utility Chat"):
            self.assertIn(f'"label": "{label}"', html)
        self.assertIn("syncActivePreset", html)
        self.assertIn('id="empty-hint"', html)
        self.assertIn('id="lang-select"', html)
        self.assertIn('data-preset="keys,strafe,utility_hit,voice,skip_banner,utility_chat"', html)
        self.assertIn('initLayersParam', html)
        self.assertIn('copied: "Copied"', html)
        self.assertIn("copyBtn.textContent = I18N.copied", html)
        self.assertNotIn("Copied!", html)

        for code in ("ko", "ru", "de", "ja"):
            loc_html = wos.render_web_overlay_setup_html(code).decode("utf-8")
            self.assertIn(f'<html lang="{code}">', loc_html)
            self.assertIn(t("web_setup.heading", lang=code), loc_html)

    def test_live_language_switching_across_launcher_and_settings(self):
        prev_lang = get_language()
        set_language("en")
        try:
            with (
                mock.patch.object(tl, "start_local_http_server", return_value=None),
                mock.patch.object(tl, "start_web_overlay_server", return_value=None),
                mock.patch.object(tl, "NetconWorker", return_value=mock.Mock()),
                mock.patch.object(tl, "ensure_gsi_installed"),
                mock.patch.object(tl, "atomic_write_text"),
                mock.patch.object(tl, "_fetch_latest_release_tag", return_value=None),
                mock.patch("truepov.overlay.start_web_overlay_server", return_value=None),
                mock.patch("truepov.overlay.save_overlay_cfg_file"),
            ):
                win = tl.LauncherWindow()
                data, pm, lpm = load_preview_overlay_assets()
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
                ov = TruePovOverlay(
                    data,
                    pm,
                    lpm,
                    sync,
                    netcon,
                    web_overlay_server=mock_web,
                    on_language_changed=win._set_language,
                )
                try:
                    sw = ov.settings_win
                    # Start in English
                    win._set_language("en")
                    self.assertEqual(get_language(), "en")
                    self.assertEqual(win.status_lbl.text(), t("launcher.status.ready", lang="en"))
                    self.assertEqual(sw._left_tab_btns[0].text(), t("settings.tab.radar", lang="en"))

                    # Switch from Launcher -> propagates to Settings, DemoRemote, Voice, DropBanner
                    win._set_language("ko")
                    self.assertEqual(get_language(), "ko")
                    self.assertEqual(win.cfg["language"], "ko")
                    self.assertEqual(win.lang_combo.currentData(), "ko")
                    self.assertEqual(win.status_lbl.text(), t("launcher.status.ready", lang="ko"))
                    self.assertEqual(win.drop_banner._title, t("launcher.drop_idle_title", lang="ko"))
                    self.assertEqual(sw.cmb_language.currentData(), "ko")
                    self.assertEqual(sw._left_tab_btns[0].text(), t("settings.tab.radar", lang="ko"))
                    self.assertEqual(sw.remote_panel.btn_round_lead_auto.text(), t("remote.auto", lang="ko"))
                    self.assertEqual(sw.voice_panel.spn_voice_reaction_sec.suffix(), t("unit.sec_suffix", lang="ko"))
                    self.assertTrue(sw.lbl_strafe_time_val.text().endswith(t("unit.sec_suffix", lang="ko")))
                    self.assertEqual(sw.voice_panel.card_mixer.title_label.text(), t("voice.card.mixer", lang="ko"))
                    self.assertEqual(sw.voice_panel.lbl_pl_col.text(), t("voice.col.player", lang="ko"))
                    self.assertEqual(win.status_lbl.text(), "준비됨")
                    self.assertEqual(sw.card_sync.title_label.text(), t("settings.card.sync", lang="ko"))
                    self.assertEqual(sw.card_r_opts.title_label.text(), "레이더 옵션")
                    self.assertIn("cl_radar_rotate", sw.chk_rotate.toolTip())
                    self.assertIn("cl_radar_always_centered", sw.chk_centered.toolTip())
                    self.assertIn("cl_radar_square_always", sw.chk_square.toolTip())
                    self.assertEqual(sw.remote_panel.card_jump_point.title_label.text(), t("remote.card.jump_point", lang="ko"))
                    self.assertEqual(sw.remote_panel.btn_prev_death.text(), t("remote.prev_death", lang="ko"))
                    self.assertEqual(sw.remote_panel.btn_next_death.text(), t("remote.next_death", lang="ko"))
                    self.assertEqual(sw.remote_panel.sld_kill_lead.toolTip(), "킬 발생 3초 전으로 이동")
                    self.assertEqual(sw.remote_panel.sld_death_lead.toolTip(), "데스 발생 3초 전으로 이동")
                    sw.remote_panel.sld_kill_lead.setValue(5)
                    sw.remote_panel.sld_death_lead.setValue(2)
                    self.assertEqual(sw.remote_panel.sld_kill_lead.toolTip(), "킬 발생 5초 전으로 이동")
                    self.assertEqual(sw.remote_panel.sld_death_lead.toolTip(), "데스 발생 2초 전으로 이동")
                    self.assertEqual(ov.cfg["player_lock_kill_lead"], 5)
                    self.assertEqual(ov.cfg["player_lock_death_lead"], 2)
                    self.assertEqual(sw.mode_btn.toolTip(), "")
                    self.assertEqual(sw.remote_panel.chk_player_lock.toolTip(), "")
                    from PySide6.QtGui import QShortcut

                    self.assertEqual(win.findChildren(QShortcut), [])
                    for w in (win.drop_banner, win.lang_combo, win.pick_btn, win.watch_btn, win.settings_btn):
                        self.assertEqual(w.toolTip(), "")
                    self.assertEqual(sw.remote_panel.btn_round_lead_auto.text(), t("remote.auto", lang="ko"))
                    # Clicking the round value button toggles Auto <-> Manual ("3초")
                    sw.remote_panel.btn_round_lead_auto.click()
                    self.assertFalse(sw.remote_panel._round_lead_auto)
                    self.assertEqual(sw.remote_panel.btn_round_lead_auto.text(), "3초")
                    sw.remote_panel.btn_round_lead_auto.click()
                    self.assertTrue(sw.remote_panel._round_lead_auto)
                    self.assertEqual(sw.remote_panel.btn_round_lead_auto.text(), t("remote.auto", lang="ko"))
                    self.assertEqual(
                        sw.remote_panel.lbl_round_lead.width(),
                        sw.remote_panel.lbl_kill_lead.width(),
                    )
                    self.assertEqual(
                        sw.remote_panel.lbl_round_lead_val.width(),
                        sw.remote_panel.lbl_death_lead_val.width(),
                    )
                    # Web overlay port apply flow via typing into lineEdit + clicking Apply button
                    new_mock_web = mock.Mock()
                    new_mock_web.port = 8771
                    new_mock_web.url = "http://127.0.0.1:8771"
                    new_mock_web.client_count.return_value = 0
                    new_mock_web.has_clients.return_value = False
                    with mock.patch("truepov.overlay.start_web_overlay_server", return_value=new_mock_web):
                        sw.spn_web_port.lineEdit().setText("8771")
                        self.assertTrue(sw.btn_apply_web_port.isEnabled())
                        sw.btn_apply_web_port.click()
                    self.assertEqual(ov.cfg["web_overlay_port"], 8771)
                    self.assertEqual(sw.spn_web_port.value(), 8771)
                    self.assertFalse(sw.btn_apply_web_port.isEnabled())
                    with mock.patch("truepov.overlay.start_web_overlay_server", return_value=None):
                        sw.spn_web_port.lineEdit().setText("8772")
                        self.assertTrue(sw.btn_apply_web_port.isEnabled())
                        sw.btn_apply_web_port.click()
                    self.assertEqual(ov.cfg["web_overlay_port"], 8771)
                    self.assertEqual(sw.lbl_web_overlay_status.text(), "포트 8772 사용 중")
                    self.assertEqual(sw.lbl_sync_val.text(), "0t (0ms)")
                    sw.sld_sync.setValue(1)
                    self.assertEqual(sw.lbl_sync_val.text(), "+1t (16ms)")
                    sw.sld_sync.setValue(-2)
                    self.assertEqual(sw.lbl_sync_val.text(), "-2t (-31ms)")
                    ov.tickrate = 128.0
                    sw.sld_sync.setValue(1)
                    self.assertEqual(sw.lbl_sync_val.text(), "+1t (8ms)")
                    ov.tickrate = 64.0
                    sw.sld_sync.setValue(0)
                    self.assertEqual(sw.lbl_sync_val.text(), "0t (0ms)")

                    # Switch from Settings combo -> propagates back to Launcher
                    de_idx = sw.cmb_language.findData("de")
                    self.assertGreaterEqual(de_idx, 0)
                    sw.cmb_language.setCurrentIndex(de_idx)
                    self.assertEqual(get_language(), "de")
                    self.assertEqual(win.cfg["language"], "de")
                    self.assertEqual(win.lang_combo.currentData(), "de")
                    self.assertEqual(win.status_lbl.text(), t("launcher.status.ready", lang="de"))

                    # Error state on DropBanner is preserved across language switches
                    win.drop_banner.set_state("Custom parse error", "", None, is_error=True)
                    win._set_language("ja")
                    self.assertEqual(win.drop_banner._title, "Custom parse error")

                    # Web port UI: revert clears dirty, Enter on invalid port is ignored, hideEvent resets
                    sw.show()
                    sw.spn_web_port.lineEdit().setText("8800")
                    self.assertTrue(sw._web_port_dirty)
                    self.assertTrue(sw.btn_apply_web_port.isEnabled())
                    sw.spn_web_port.lineEdit().setText("8771")
                    self.assertFalse(sw._web_port_dirty)
                    self.assertFalse(sw.btn_apply_web_port.isEnabled())
                    sw.spn_web_port.lineEdit().setText("80")
                    self.assertFalse(sw.btn_apply_web_port.isEnabled())
                    with mock.patch.object(ov, "set_web_overlay_port") as mock_set_port:
                        sw._on_apply_web_port()
                        mock_set_port.assert_not_called()
                    sw.hide()
                    self.assertFalse(sw._web_port_dirty)
                    self.assertEqual(sw.spn_web_port.lineEdit().text(), "8771")

                    # reset_all_settings still resets other fields even if port 8767 is busy
                    ov.cfg["hud_alpha"] = 0.25
                    with mock.patch("truepov.overlay.start_web_overlay_server", return_value=None):
                        ov.reset_all_settings()
                    self.assertAlmostEqual(ov.cfg["hud_alpha"], DEFAULT_OVERLAY_CFG["hud_alpha"], places=2)
                    self.assertEqual(ov.cfg["web_overlay_port"], 8771)

                    # VoiceOverlay clamps horizontally and vertically inside cs2_rect
                    vo = ov.voice_overlay
                    ov.cfg["voice_rel_x"] = 0.99
                    ov.cfg["voice_rel_y"] = 0.99
                    vo.update_placement((100, 100, 800, 600, True))
                    self.assertLessEqual(vo.x() + vo.width(), 900)
                    self.assertLessEqual(vo.y() + vo.height(), 700)
                    self.assertGreaterEqual(vo.x(), 100)
                    self.assertGreaterEqual(vo.y(), 100)

                    # StrafeOverlay left-edge drag clamps width without sliding the right edge
                    so = ov.strafe_overlay
                    ov.edit_mode = True
                    ov.cfg["strafe_scale"] = 1.0
                    ov.cfg["strafe_width"] = 300
                    ov.cfg["strafe_rel_x"] = 0.5
                    ov.cfg["strafe_rel_y"] = 0.5
                    so.update_placement((0, 0, 1920, 1080, True))
                    orig_right = so.x() + so.width()
                    so._drag_ref_rect = (0, 0, 1920, 1080)
                    so._drag_mode = "resize_w_left"
                    so._resize_start_pos = QPoint(so.x(), 10)
                    so._resize_start_w_log = so._logical_width()
                    so._resize_start_right = orig_right
                    move_ev = QMouseEvent(
                        QEvent.MouseMove,
                        QPointF(0.0, 10.0),
                        QPointF(float(so.x() - 2000), 10.0),
                        Qt.NoButton,
                        Qt.LeftButton,
                        Qt.NoModifier,
                    )
                    so.mouseMoveEvent(move_ev)
                    self.assertEqual(ov.cfg["strafe_width"], STRAFE_WIDTH_MAX)
                    self.assertEqual(so.x() + so.width(), orig_right)
                    ov.edit_mode = False
                finally:
                    ov.quit_overlay()
                    win._cleanup_resources()
                    win.close()
        finally:
            set_language(prev_lang)


if __name__ == "__main__":
    unittest.main()
