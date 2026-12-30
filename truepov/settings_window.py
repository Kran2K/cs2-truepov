from __future__ import annotations

import math
import time
import webbrowser
from typing import TYPE_CHECKING

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from truepov.config import (
    KEYSTROKE_STYLE_DEFAULT,
    KEYSTROKE_STYLE_KEYS,
    KEYSTROKE_STYLES,
    STRAFE_STYLES,
    STRAFE_TIME_DEFAULT,
    STRAFE_TIME_MAX,
    STRAFE_TIME_MIN,
    STRAFE_WIDTH_DEFAULT,
    STRAFE_WIDTH_MAX,
    STRAFE_WIDTH_MIN,
    SYNC_OFFSET_TICKS_DEFAULT,
    SYNC_OFFSET_TICKS_MAX,
    SYNC_OFFSET_TICKS_MIN,
    TRUEVIEW_SYNC_DEFAULT,
    WEB_OVERLAY_PORT_DEFAULT,
    WEB_OVERLAY_PORT_MAX,
    WEB_OVERLAY_PORT_MIN,
)
from truepov.demo_remote_panel import DemoRemotePanel
from truepov.i18n import (
    get_language,
    t,
    ui_font_css,
    ui_font_families,
)
from truepov.settings_controls import HUD_COLOR_PRESETS
from truepov.settings_tabs import SettingsTabsMixin
from truepov.ui_theme import build_settings_base_qss, set_dynamic_prop
from truepov.voice_panel import VoicePanel
from truepov.win32 import (
    _primary_screen_geom,
    _screen_geom_for_rect,
    find_cs2_client_rect,
)

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay


class OverlaySettingsWindow(SettingsTabsMixin, QWidget):
    def __init__(self, overlay: "TruePovOverlay"):
        super().__init__()
        self.overlay = overlay
        self._positioned_once = False
        self._drag_origin = None
        self._last_conn_sig: tuple | None = None
        self._slider_labels: list[QLabel] = []
        self.setObjectName("settingsRoot")
        self.setFocusPolicy(Qt.ClickFocus)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self._base_qss = build_settings_base_qss()
        self.setStyleSheet(self._base_qss.replace('"Segoe UI", sans-serif', ui_font_css()))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header_bar = QFrame()
        self._header_bar = header_bar
        header_bar.setObjectName("headerBar")
        header_bar.setFixedHeight(36)
        header_bar.setCursor(Qt.SizeAllCursor)
        hdr_l = QHBoxLayout(header_bar)
        hdr_l.setContentsMargins(14, 0, 10, 0)
        hdr_l.setSpacing(10)
        title_lbl = QLabel("TruePOV")
        title_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #eef2f7;")

        status_pill = QFrame()
        status_pill.setObjectName("statusPill")
        self._status_pill = status_pill
        sp_l = QHBoxLayout(status_pill)
        sp_l.setContentsMargins(7, 2, 8, 2)
        sp_l.setSpacing(5)
        self.status_dot = QLabel()
        self.status_dot.setFixedSize(7, 7)
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #9aa4b2;")
        sp_l.addWidget(self.status_dot)
        sp_l.addWidget(self.status_lbl)

        self.hint_lbl = QLabel(t("settings.header_hint"))
        self.hint_lbl.setStyleSheet("color: #747e8e; font-size: 10.5px;")
        self._btn_header_close = QPushButton("×")
        self._btn_header_close.setObjectName("headerCloseBtn")
        self._btn_header_close.setFixedSize(24, 24)
        self._btn_header_close.setFocusPolicy(Qt.NoFocus)
        self._btn_header_close.setCursor(Qt.PointingHandCursor)
        self._btn_header_close.setToolTip(t("settings.close_tooltip"))
        self._btn_header_close.clicked.connect(self.overlay._toggle_edit_mode)
        hdr_l.addWidget(title_lbl)
        hdr_l.addWidget(status_pill)
        hdr_l.addStretch(1)
        hdr_l.addWidget(self.hint_lbl)
        hdr_l.addWidget(self._btn_header_close)
        outer.addWidget(header_bar)

        body_wrap = QWidget()
        body_wrap.setObjectName("settingsBodyWrap")
        self._body_wrap = body_wrap
        panes = QHBoxLayout(body_wrap)
        panes.setContentsMargins(12, 10, 12, 10)
        panes.setSpacing(12)
        self._body_scroll = QScrollArea()
        self._body_scroll.setObjectName("settingsBodyScroll")
        self._body_scroll.setWidgetResizable(True)
        self._body_scroll.setFrameShape(QFrame.NoFrame)
        self._body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._body_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._body_scroll.setWidget(body_wrap)
        outer.addWidget(self._body_scroll, 1)

        left_pane = QWidget()
        left_pane.setMinimumWidth(340)
        left_l = QVBoxLayout(left_pane)
        left_l.setContentsMargins(0, 0, 0, 0)
        left_l.setSpacing(7)
        panes.addWidget(left_pane)

        v_sep1 = QWidget()
        v_sep1.setFixedWidth(1)
        v_sep1.setStyleSheet("background-color: #262b34;")
        panes.addWidget(v_sep1)

        self.remote_panel = DemoRemotePanel(self.overlay, self)
        panes.addWidget(self.remote_panel)

        v_sep2 = QWidget()
        v_sep2.setFixedWidth(1)
        v_sep2.setStyleSheet("background-color: #262b34;")
        panes.addWidget(v_sep2)

        self.voice_panel = VoicePanel(self.overlay, self)
        panes.addWidget(self.voice_panel)

        self._build_left_tabs(left_l)

        self._copy_url_timer = QTimer(self)
        self._copy_url_timer.setSingleShot(True)
        self._copy_url_timer.setInterval(1500)
        self._copy_url_timer.timeout.connect(lambda: self.btn_copy_web_overlay_url.setText(t("settings.web.copy_url")))

        self._quit_armed: bool = False
        self._quit_arm_timer = QTimer(self)
        self._quit_arm_timer.setSingleShot(True)
        self._quit_arm_timer.timeout.connect(self._disarm_quit_btn)

        footer_bar = QFrame()
        self._footer_bar = footer_bar
        footer_bar.setObjectName("footerBar")
        footer_l = QHBoxLayout(footer_bar)
        footer_l.setContentsMargins(12, 8, 12, 8)
        footer_l.setSpacing(8)
        self.quit_btn = QPushButton(t("settings.quit_overlay"))
        self.quit_btn.setMinimumWidth(96)
        self.quit_btn.setCursor(Qt.PointingHandCursor)
        self.quit_btn.setToolTip(t("settings.quit_overlay_tooltip"))
        self._disarm_quit_btn()
        self.quit_btn.clicked.connect(self._on_quit_clicked)
        footer_l.addWidget(self.quit_btn)

        footer_l.addStretch(1)

        self.done_btn = QPushButton()
        self.done_btn.setProperty("class", "primary")
        self.done_btn.setMinimumWidth(124)
        self.done_btn.setCursor(Qt.PointingHandCursor)
        self.done_btn.clicked.connect(self.overlay._toggle_edit_mode)
        footer_l.addWidget(self.done_btn)
        outer.addWidget(footer_bar)

        self._set_left_tab(0)
        self._sync_metric_widths()
        self.refresh_labels()
        self.refresh_connection_status()
        self._sync_window_size()

    def _set_left_tab(self, idx: int):
        idx = max(0, min(len(self._left_tab_btns) - 1, idx))
        if idx != 2 and getattr(self, "_reset_armed", False):
            self._disarm_reset_layout()
        self.left_stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._left_tab_btns):
            btn.setProperty("active", "true" if i == idx else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _toggle_mode(self):
        self.overlay.pov_mode = not self.overlay.pov_mode
        self.refresh_labels()
        self.overlay.update()

    def _on_language_changed(self, idx: int):
        code = self.cmb_language.itemData(idx)
        if isinstance(code, str) and code:
            self.overlay.set_ui_language(code)

    def _format_sync_offset(self, ticks: int) -> str:
        raw_tr = getattr(self.overlay, "tickrate", 64.0)
        try:
            tr = float(raw_tr)
        except (TypeError, ValueError):
            tr = 64.0
        if not math.isfinite(tr) or tr <= 0.0:
            tr = 64.0
        ms = int(round(ticks * 1000.0 / tr))
        sign = "+" if ticks > 0 else ""
        return f"{sign}{ticks}t ({ms}ms)"

    def _sync_metric_widths(self):
        fm = QFontMetrics(self.lbl_size_name.font())
        max_w = max(80, max((fm.horizontalAdvance(lbl.text()) for lbl in self._slider_labels), default=80) + 8)
        for lbl in self._slider_labels:
            lbl.setFixedWidth(max_w)
        if hasattr(self, "lbl_sync_val"):
            val_font = QFont(self.lbl_size_name.font())
            val_font.setPixelSize(11)
            val_font.setWeight(QFont.DemiBold)
            sync_val_w = max(52, QFontMetrics(val_font).horizontalAdvance("-8t (-125ms)") + 14)
            self.lbl_sync_val.setFixedWidth(sync_val_w)

    def retranslate_ui(self):
        self.setStyleSheet(self._base_qss.replace('"Segoe UI", sans-serif', ui_font_css()))
        self.hint_lbl.setText(t("settings.header_hint"))
        self._btn_header_close.setToolTip(t("settings.close_tooltip"))
        self.left_hdr.setText(t("settings.pane.overlay"))
        for btn, t_key in zip(self._left_tab_btns, self._left_tab_keys, strict=False):
            btn.setText(t(t_key))

        for card, t_key in (
            (self.card_r_disp, "settings.card.display"),
            (self.card_r_opts, "settings.card.map_options"),
            (self.card_r_dim, "settings.card.size_opacity"),
            (self.card_h_alerts, "settings.card.alerts"),
            (self.card_lang, "settings.card.language"),
            (self.card_sync, "settings.card.sync"),
            (self.card_hk, "settings.card.shortcuts"),
            (self.card_web_overlay, "settings.card.web_overlay"),
            (self.card_layout, "settings.card.layout"),
        ):
            if getattr(card, "title_label", None) is not None:
                card.title_label.setText(t(t_key))

        self.chk_radar.setText(t("settings.radar.toggle"))
        self.chk_radar.setToolTip(t("settings.radar.toggle_tooltip"))
        self.lbl_hud_color.setText(t("settings.radar.hud_color"))
        hud_color_tip = t("settings.radar.hud_color_tooltip")
        self.lbl_hud_color.setToolTip(hud_color_tip)
        self.cmb_hud_color.setToolTip(hud_color_tip)
        self.cmb_hud_color.blockSignals(True)
        for i in range(self.cmb_hud_color.count()):
            cid = self.cmb_hud_color.itemData(i)
            if cid is not None:
                self.cmb_hud_color.setItemText(i, t(f"settings.hud_color.{int(cid)}"))
        self.cmb_hud_color.blockSignals(False)

        self.lbl_sync_name.setText(t("settings.radar.tick_sync"))
        sync_tip = t("settings.radar.tick_sync_tooltip")
        self.lbl_sync_name.setToolTip(sync_tip)
        self.sld_sync.setToolTip(sync_tip)
        self.lbl_sync_val.setToolTip(sync_tip)

        self.chk_trueview_sync.setText(t("settings.radar.trueview_sync"))
        tv_tip = t("settings.radar.trueview_sync_tooltip")
        self.chk_trueview_sync.setToolTip(tv_tip)
        self.lbl_trueview_val.setToolTip(tv_tip)
        self._last_trueview_text = None

        self.chk_rotate.setText(t("settings.radar.rotate"))
        self.chk_rotate.setToolTip(t("settings.radar.rotate_tooltip"))
        self.chk_centered.setText(t("settings.radar.always_centered"))
        self.chk_centered.setToolTip(t("settings.radar.always_centered_tooltip"))
        self.chk_square.setText(t("settings.radar.square"))
        self.chk_square.setToolTip(t("settings.radar.square_tooltip"))
        self.chk_stretch.setText(t("settings.radar.stretch_43"))
        self.chk_stretch.setToolTip(t("settings.radar.stretch_43_tooltip"))
        self.chk_utility.setText(t("settings.radar.smokes_fire"))
        self.chk_elev_arrows.setText(t("settings.radar.elev_arrows"))
        self.chk_elev_arrows.setToolTip(t("settings.radar.elev_arrows_tooltip"))

        self.lbl_size_name.setText(t("settings.radar.size"))
        self.lbl_zoom_name.setText(t("settings.radar.zoom"))
        self.lbl_icons_name.setText(t("settings.radar.icons"))
        self.lbl_opacity_name.setText(t("settings.radar.opacity"))

        self.lbl_hud_alpha_name.setText(t("settings.hud.opacity"))
        self.chk_keys.setText(t("settings.hud.keystrokes"))
        self.lbl_keys_style_name.setText(t("settings.hud.layout"))
        self.cmb_keys_style.blockSignals(True)
        for i in range(self.cmb_keys_style.count()):
            ks_key = self.cmb_keys_style.itemData(i)
            if ks_key:
                self.cmb_keys_style.setItemText(i, t(f"settings.keystrokes.{ks_key}"))
        self.cmb_keys_style.blockSignals(False)
        self.lbl_keys_scale_name.setText(t("settings.hud.scale"))

        self.chk_strafe.setText(t("settings.hud.strafe"))
        self._strafe_style_btns["gauge"].setText(t("settings.hud.strafe_gauge"))
        self._strafe_style_btns["graph"].setText(t("settings.hud.strafe_graph"))
        self.lbl_strafe_scale_name.setText(t("settings.hud.scale"))
        self.lbl_sw.setText(t("settings.hud.width"))
        self.spn_strafe_width.setToolTip(t("settings.hud.width_tooltip"))
        self.lbl_strafe_time_name.setText(t("settings.hud.time_window"))

        self.chk_utility_hit.setText(t("settings.hud.utility_hit"))
        self.chk_utility_hit.setToolTip(t("settings.hud.utility_hit_tooltip"))
        self.chk_skip_banner.setText(t("settings.hud.skip_banner"))
        self.chk_skip_banner.setToolTip(t("settings.hud.skip_banner_tooltip"))
        self.chk_utility_chat.setText(t("settings.hud.utility_chat"))
        self.chk_utility_chat.setToolTip(t("settings.hud.utility_chat_tooltip"))

        lang_idx = self.cmb_language.findData(get_language())
        if lang_idx >= 0 and self.cmb_language.currentIndex() != lang_idx:
            self.cmb_language.blockSignals(True)
            self.cmb_language.setCurrentIndex(lang_idx)
            self.cmb_language.blockSignals(False)

        for lbl, key in self._hk_title_lbls:
            lbl.setText(t(key))
        for lbl, key in self._hk_desc_lbls:
            lbl.setText(t(key))
        if self.btn_key_enemies._capturing:
            self.btn_key_enemies.setText(t("settings.shortcuts.press_key"))
            self.set_hotkey_status(t("settings.shortcuts.press_hint"), "#9aa4b2")
        elif self.btn_key_settings._capturing:
            self.btn_key_settings.setText(t("settings.shortcuts.press_key"))
            self.set_hotkey_status(t("settings.shortcuts.press_hint"), "#9aa4b2")
        else:
            self.refresh_hotkey_status()

        if self._copy_url_timer.isActive():
            self.btn_copy_web_overlay_url.setText(t("settings.web.copied"))
        else:
            self.btn_copy_web_overlay_url.setText(t("settings.web.copy_url"))
        if self._web_port_err_port is not None and time.monotonic() < self._web_port_err_until:
            self._web_port_err_text = t("settings.web.port_in_use", port=self._web_port_err_port)
        self.btn_open_web_setup.setText(t("settings.web.setup"))
        self.btn_open_web_setup.setToolTip(t("settings.web.setup_tooltip"))
        self.spn_web_port.setToolTip(t("settings.web.port_tooltip"))
        self.btn_apply_web_port.setText(t("settings.web.apply_port"))

        self.btn_reset_layout.setToolTip(t("settings.layout.reset_tooltip"))
        self.lay_hint.setText(t("settings.layout.reset_hint"))
        if self._reset_armed:
            self.btn_reset_layout.setText(t("settings.layout.reset_confirm"))
        elif self._reset_arm_timer.isActive():
            self.btn_reset_layout.setText(t("settings.layout.reset_done"))
        else:
            self.btn_reset_layout.setText(t("settings.layout.reset_btn"))

        self.quit_btn.setToolTip(t("settings.quit_overlay_tooltip"))
        if not self._quit_armed:
            self.quit_btn.setText(t("settings.quit_overlay"))
        else:
            self.quit_btn.setText(t("settings.quit_overlay_confirm"))

        self._last_conn_sig = None
        self._last_web_overlay_sig = None
        self.remote_panel.retranslate_ui()
        self.voice_panel.retranslate_ui()
        self._sync_metric_widths()
        self.refresh_labels()
        self.refresh_connection_status()
        self._sync_window_size()
        if self.isVisible():
            from truepov.win32 import _clamp_window_to_screens

            _clamp_window_to_screens(self)

    def refresh_labels(self):
        k_enemies = str(self.overlay.cfg.get("key_enemies", "F7"))
        k_settings = str(self.overlay.cfg.get("key_settings", "F8"))
        k_disp = k_enemies if len(k_enemies) <= 10 else f"{k_enemies[:9]}…"
        if self.overlay.pov_mode:
            self.mode_btn.setText(t("settings.radar.enemies_off", key=k_disp))
            self.mode_btn.setStyleSheet(
                "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; font-weight: 500; padding: 3px 9px; font-size: 11.5px; }"
                "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
                "QPushButton:disabled { background: #16181c; color: #5b626e; border-color: #232730; }"
            )
        else:
            self.mode_btn.setText(t("settings.radar.enemies_on", key=k_disp))
            self.mode_btn.setStyleSheet(
                "QPushButton { background: #335d8a; border: 1px solid #487bb0; color: #f0f4f8; font-weight: 600; padding: 3px 9px; font-size: 11.5px; }"
                "QPushButton:hover { background: #3d6da1; }"
                "QPushButton:disabled { background: #16181c; color: #5b626e; border-color: #232730; }"
            )
        self.done_btn.setText(t("settings.done", key=k_settings))
        self.done_btn.setToolTip(t("settings.done_tooltip", key=k_settings))
        if not self.btn_key_enemies._capturing:
            self.btn_key_enemies.setText(k_enemies)
        if not self.btn_key_settings._capturing:
            self.btn_key_settings.setText(k_settings)

        for chk, key in (
            (self.chk_radar, "radar_enabled"),
            (self.chk_trueview_sync, "trueview_sync"),
            (self.chk_rotate, "rotate"),
            (self.chk_centered, "always_centered"),
            (self.chk_square, "square"),
            (self.chk_stretch, "stretch_43"),
            (self.chk_utility, "radar_utility"),
            (self.chk_elev_arrows, "radar_elev_arrows"),
            (self.chk_keys, "keys_enabled"),
            (self.chk_strafe, "strafe_enabled"),
            (self.chk_utility_hit, "utility_hit_enabled"),
            (self.chk_skip_banner, "skip_banner_enabled"),
            (self.chk_utility_chat, "utility_chat_enabled"),
        ):
            chk.blockSignals(True)
            chk.setChecked(bool(self.overlay.cfg.get(key, False)))
            chk.blockSignals(False)

        radar_on = bool(self.overlay.cfg.get("radar_enabled", True))
        for w in (
            self.mode_btn,
            self.lbl_hud_color,
            self.chk_square,
            self.chk_stretch,
            self.chk_utility,
            self.chk_elev_arrows,
            self.cmb_hud_color,
            self.lbl_size_name,
            self.sld_size,
            self.lbl_size_val,
            self.lbl_icons_name,
            self.sld_icons,
            self.lbl_icons_val,
            self.lbl_opacity_name,
            self.sld_opacity,
            self.lbl_opacity_val,
        ):
            w.setEnabled(radar_on)
        square_on = bool(self.overlay.cfg.get("square", False))
        for w in (
            self.chk_rotate,
            self.chk_centered,
            self.lbl_zoom_name,
            self.sld_zoom,
            self.lbl_zoom_val,
        ):
            w.setEnabled(radar_on and not square_on)

        keys_on = bool(self.overlay.cfg.get("keys_enabled", True))
        for w in (
            self.lbl_keys_style_name,
            self.cmb_keys_style,
            self.lbl_keys_scale_name,
            self.sld_keys_scale,
            self.lbl_keys_scale_val,
        ):
            w.setEnabled(keys_on)

        k_style = str(self.overlay.cfg.get("keys_style", KEYSTROKE_STYLE_DEFAULT))
        ks_idx = self.cmb_keys_style.findData(k_style)
        if ks_idx >= 0 and self.cmb_keys_style.currentIndex() != ks_idx:
            self.cmb_keys_style.blockSignals(True)
            self.cmb_keys_style.setCurrentIndex(ks_idx)
            self.cmb_keys_style.blockSignals(False)

        strafe_on = bool(self.overlay.cfg.get("strafe_enabled", True))
        for w in (
            self.lbl_strafe_scale_name,
            self.sld_strafe_scale,
            self.lbl_strafe_scale_val,
            self.lbl_sw,
            self.sld_strafe_width,
            self.spn_strafe_width,
            self.lbl_strafe_time_name,
            self.sld_strafe_time,
            self.lbl_strafe_time_val,
            *self._strafe_style_btns.values(),
        ):
            w.setEnabled(strafe_on)

        active_cid = self.overlay._active_hud_color_id()
        cmb_idx = self.cmb_hud_color.findData(active_cid)
        if cmb_idx >= 0:
            self.cmb_hud_color.blockSignals(True)
            self.cmb_hud_color.setCurrentIndex(cmb_idx)
            self.cmb_hud_color.blockSignals(False)

        h = self.overlay.radar_size()
        self.sld_size.blockSignals(True)
        self.sld_size.setValue(h)
        self.sld_size.blockSignals(False)
        self.lbl_size_val.setText(f"{h}px")

        z_val = max(25, min(100, int(round(float(self.overlay.cfg.get("radar_scale", 0.40)) * 100))))
        self.sld_zoom.blockSignals(True)
        self.sld_zoom.setValue(z_val)
        self.sld_zoom.blockSignals(False)
        self.lbl_zoom_val.setText(f"{z_val / 100:.2f}")

        ic_val = max(40, min(140, int(round(float(self.overlay.cfg.get("icon_scale", 1.00)) * 100))))
        self.sld_icons.blockSignals(True)
        self.sld_icons.setValue(ic_val)
        self.sld_icons.blockSignals(False)
        self.lbl_icons_val.setText(f"{ic_val / 100:.2f}")

        op_val = max(10, min(95, int(round(float(self.overlay.cfg.get("bg_alpha", 0.50)) * 100))))
        self.sld_opacity.blockSignals(True)
        self.sld_opacity.setValue(op_val)
        self.sld_opacity.blockSignals(False)
        self.lbl_opacity_val.setText(f"{op_val}%")

        ks_pct = max(50, min(180, int(round(float(self.overlay.cfg.get("keys_scale", 1.0)) * 100))))
        self.sld_keys_scale.blockSignals(True)
        self.sld_keys_scale.setValue(ks_pct)
        self.sld_keys_scale.blockSignals(False)
        self.lbl_keys_scale_val.setText(f"{ks_pct}%")

        ss_pct = max(50, min(180, int(round(float(self.overlay.cfg.get("strafe_scale", 1.0)) * 100))))
        self.sld_strafe_scale.blockSignals(True)
        self.sld_strafe_scale.setValue(ss_pct)
        self.sld_strafe_scale.blockSignals(False)
        self.lbl_strafe_scale_val.setText(f"{ss_pct}%")

        s_style = str(self.overlay.cfg.get("strafe_style", "gauge"))
        for st_key, btn in self._strafe_style_btns.items():
            btn.setProperty("active", "true" if st_key == s_style else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        sw_val = max(
            STRAFE_WIDTH_MIN,
            min(STRAFE_WIDTH_MAX, int(round(float(self.overlay.cfg.get("strafe_width", STRAFE_WIDTH_DEFAULT))))),
        )
        self.sld_strafe_width.blockSignals(True)
        self.sld_strafe_width.setValue(sw_val)
        self.sld_strafe_width.blockSignals(False)
        self.spn_strafe_width.blockSignals(True)
        self.spn_strafe_width.setValue(sw_val)
        self.spn_strafe_width.blockSignals(False)

        ha_pct = max(15, min(95, int(round(float(self.overlay.cfg.get("hud_alpha", 0.60)) * 100))))
        self.sld_hud_alpha.blockSignals(True)
        self.sld_hud_alpha.setValue(ha_pct)
        self.sld_hud_alpha.blockSignals(False)
        self.lbl_hud_alpha_val.setText(f"{ha_pct}%")

        st_ds = max(
            int(round(STRAFE_TIME_MIN * 10)),
            min(int(round(STRAFE_TIME_MAX * 10)), int(round(float(self.overlay.cfg.get("strafe_window_sec", STRAFE_TIME_DEFAULT)) * 10))),
        )
        self.sld_strafe_time.blockSignals(True)
        self.sld_strafe_time.setValue(st_ds)
        self.sld_strafe_time.blockSignals(False)
        self.lbl_strafe_time_val.setText(f"{st_ds / 10:.1f}{t('unit.sec_suffix')}")

        so_val = max(
            SYNC_OFFSET_TICKS_MIN,
            min(SYNC_OFFSET_TICKS_MAX, int(round(float(self.overlay.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT))))),
        )
        self.sld_sync.blockSignals(True)
        self.sld_sync.setValue(so_val)
        self.sld_sync.blockSignals(False)
        self.lbl_sync_val.setText(self._format_sync_offset(so_val))
        self._refresh_trueview_label()

    def _refresh_trueview_label(self):
        if bool(self.overlay.cfg.get("trueview_sync", TRUEVIEW_SYNC_DEFAULT)):
            lead, ping, source = self.overlay._trueview_pov_lead_ticks()
            if self.overlay._is_preview:
                txt = t("settings.radar.trueview_auto")
            elif source == "live":
                txt = (
                    t("settings.radar.trueview_live_zero")
                    if lead <= 0.05
                    else t("settings.radar.trueview_live", lead=f"{lead:.1f}")
                )
            elif ping is not None:
                txt = f"~+{lead:.1f}t ({int(round(ping))}ms)"
            else:
                txt = f"~+{lead:.1f}t"
        else:
            txt = t("settings.radar.trueview_off")
        if txt != getattr(self, "_last_trueview_text", None):
            self._last_trueview_text = txt
            self.lbl_trueview_val.setText(txt)

    def set_hotkey_status(self, text: str, color: str = "#8c96a6"):
        if hasattr(self, "lbl_hotkey_status"):
            self.lbl_hotkey_status.setText(text)
            self.lbl_hotkey_status.setStyleSheet(f"font-size: 10.5px; color: {color};")
            self.lbl_hotkey_status.setVisible(bool(text))

    def refresh_hotkey_status(self):
        reg_ok = getattr(self.overlay, "_hotkey_reg_ok", {})
        failed = []
        for cfg_key, t_key in (
            ("key_enemies", "settings.shortcuts.toggle_enemies"),
            ("key_settings", "settings.shortcuts.toggle_settings"),
        ):
            if reg_ok.get(cfg_key) is False:
                failed.append(f"{t(t_key)} ({self.overlay.cfg.get(cfg_key, '')})")
        if failed:
            self.set_hotkey_status(t("settings.shortcuts.in_use", items=", ".join(failed)), "#e5a95c")
        else:
            self.set_hotkey_status("", "#8c96a6")

    def _on_toggle(self, key: str, val: bool):
        if key == "radar_enabled":
            self.overlay.set_radar_enabled(val)
            return
        self.overlay.cfg[key] = val
        self.overlay._save_cfg_debounced()
        if key == "trueview_sync":
            self.overlay._desktop_radar_sig = None
            self.overlay._refresh_hud_overlays(force=True)
            self.overlay.update()
            self.refresh_labels()
        elif key == "square":
            self.overlay.update()
            self.refresh_labels()
        elif key == "stretch_43":
            self.overlay._apply_saved_placement()
            self.overlay.update()
        elif key == "keys_enabled":
            self.overlay.keystroke_overlay.sync_edit_mode(self.overlay.edit_mode)
            self.refresh_labels()
        elif key == "strafe_enabled":
            self.overlay.strafe_overlay.sync_edit_mode(self.overlay.edit_mode)
            self.overlay.keystroke_overlay.update()
            self.refresh_labels()
        elif key == "utility_hit_enabled":
            self.overlay.utility_hit_overlay.sync_edit_mode(self.overlay.edit_mode)
        elif key == "skip_banner_enabled":
            self.overlay.skip_banner_overlay.sync_edit_mode(self.overlay.edit_mode)
        elif key == "utility_chat_enabled":
            self.overlay.utility_chat_overlay.sync_edit_mode(self.overlay.edit_mode)
        else:
            self.overlay.update()

    def _on_hud_color_changed(self, idx: int):
        cid = self.cmb_hud_color.itemData(idx)
        if cid is not None:
            self.overlay.cfg["hud_color"] = int(cid)
            self.overlay._save_cfg_debounced()
            self.overlay.update()

    def _on_keys_style_changed(self, idx: int):
        style = self.cmb_keys_style.itemData(idx)
        if style in KEYSTROKE_STYLE_KEYS:
            self.overlay.cfg["keys_style"] = str(style)
            self.overlay._save_cfg_debounced()
            self.overlay.keystroke_overlay.update_placement()
            self.overlay.keystroke_overlay.update()

    def _on_strafe_style_changed(self, style: str):
        if style in STRAFE_STYLES:
            self.overlay.cfg["strafe_style"] = str(style)
            self.overlay._save_cfg_debounced()
            self.overlay.strafe_overlay.update_placement()
            self.overlay._refresh_hud_overlays()
            self.overlay.strafe_overlay.update()
            self.refresh_labels()

    def _set_cfg(self, key: str, val):
        self.overlay.cfg[key] = val
        self.overlay._save_cfg_debounced()
        self.overlay.update()

    def _on_hud_scale(self, key: str, pct: int):
        self.overlay.cfg[key] = round(pct / 100.0, 2)
        self.overlay._save_cfg_debounced()
        if key == "keys_scale":
            self.overlay.keystroke_overlay.update_placement()
            self.overlay.keystroke_overlay.update()
        elif key == "strafe_scale":
            self.overlay.strafe_overlay.update_placement()
            self.overlay.strafe_overlay.update()

    def _on_strafe_width(self, px: int):
        clamped = max(STRAFE_WIDTH_MIN, min(STRAFE_WIDTH_MAX, int(px)))
        self.overlay.cfg["strafe_width"] = clamped
        self.overlay._save_cfg_debounced()
        if self.sld_strafe_width.value() != clamped:
            self.sld_strafe_width.blockSignals(True)
            self.sld_strafe_width.setValue(clamped)
            self.sld_strafe_width.blockSignals(False)
        if self.spn_strafe_width.value() != clamped:
            self.spn_strafe_width.blockSignals(True)
            self.spn_strafe_width.setValue(clamped)
            self.spn_strafe_width.blockSignals(False)
        self.overlay.strafe_overlay.update_placement()
        self.overlay.strafe_overlay.update()

    def _set_hud_cfg(self, key: str, val):
        self.overlay.cfg[key] = val
        self.overlay._save_cfg_debounced()
        self.overlay._refresh_hud_overlays()

    def _on_sync_offset(self, ticks: int):
        clamped = max(SYNC_OFFSET_TICKS_MIN, min(SYNC_OFFSET_TICKS_MAX, int(ticks)))
        self.overlay.cfg["sync_offset_ticks"] = clamped
        self.overlay._save_cfg_debounced()
        self.overlay._last_frame_floor = -1
        self.overlay._refresh_hud_overlays()
        self.overlay.update()

    def _disarm_reset_layout(self):
        self._reset_arm_timer.stop()
        self._reset_armed = False
        self.btn_reset_layout.setText(t("settings.layout.reset_btn"))
        self.btn_reset_layout.setStyleSheet(
            "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; font-weight: 500; padding: 5px 10px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
        )

    def _on_reset_layout(self):
        if not self._reset_armed:
            self._reset_armed = True
            self.btn_reset_layout.setText(t("settings.layout.reset_confirm"))
            self.btn_reset_layout.setStyleSheet(
                "QPushButton { background: #4a2226; border: 1px solid #8a3a42; color: #ffd6da; font-weight: 600; padding: 5px 10px; }"
                "QPushButton:hover { background: #5c292e; border-color: #a6464f; color: #ffffff; }"
            )
            self._reset_arm_timer.start(3000)
            return
        self._disarm_reset_layout()
        self.overlay.reset_hud_layout()
        self.btn_reset_layout.setText(t("settings.layout.reset_done"))
        self._reset_arm_timer.start(1500)

    def _disarm_quit_btn(self):
        self._quit_arm_timer.stop()
        self._quit_armed = False
        self.quit_btn.setText(t("settings.quit_overlay"))
        self.quit_btn.setStyleSheet(
            "QPushButton { background: #1f2329; border: 1px solid #303640; color: #dcdfe4; font-weight: 500; padding: 5px 10px; }"
            "QPushButton:hover { background: #3a2326; border-color: #64383d; color: #f4d8da; }"
        )

    def _on_quit_clicked(self):
        if not self._quit_armed:
            self._quit_armed = True
            self.quit_btn.setText(t("settings.quit_overlay_confirm"))
            self.quit_btn.setStyleSheet(
                "QPushButton { background: #4a2226; border: 1px solid #8a3a42; color: #ffd6da; font-weight: 600; padding: 5px 10px; }"
                "QPushButton:hover { background: #5c292e; border-color: #a6464f; color: #ffffff; }"
            )
            self._quit_arm_timer.start(3000)
            return
        self._disarm_quit_btn()
        self.overlay.quit_overlay()

    def _on_copy_web_overlay_url(self):
        if self.overlay.web_overlay_server is None:
            return
        url = self.overlay.web_overlay_server.url
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(url)
        self.btn_copy_web_overlay_url.setText(t("settings.web.copied"))
        self._copy_url_timer.start()

    def _on_open_web_setup(self):
        if self.overlay.web_overlay_server is None:
            return
        webbrowser.open(f"{self.overlay.web_overlay_server.url}/setup")

    def _parse_web_port_input(self) -> int | None:
        le = self.spn_web_port.lineEdit()
        raw = le.text().strip() if le is not None else str(self.spn_web_port.value())
        if not raw.isdigit():
            return None
        val = int(raw)
        if WEB_OVERLAY_PORT_MIN <= val <= WEB_OVERLAY_PORT_MAX:
            return val
        return None

    def _update_web_port_dirty(self):
        web_srv = self.overlay.web_overlay_server
        active_port = int(web_srv.port) if web_srv is not None else None
        parsed = self._parse_web_port_input()
        self._web_port_dirty = parsed is None or active_port is None or parsed != active_port
        self._web_port_err_port = None
        self._web_port_err_text = ""
        self._web_port_err_until = 0.0
        self._sync_web_port_button()

    def _on_web_port_text_changed(self, _text: str):
        self._update_web_port_dirty()

    def _on_web_port_edited(self, _val: int):
        self._update_web_port_dirty()

    def _sync_web_port_button(self):
        web_srv = self.overlay.web_overlay_server
        active_port = int(web_srv.port) if web_srv is not None else None
        parsed = self._parse_web_port_input()
        can_apply = parsed is not None and (active_port is None or parsed != active_port)
        self.btn_apply_web_port.setEnabled(can_apply)

    def _on_apply_web_port(self):
        self._sync_web_port_button()
        if not self.btn_apply_web_port.isEnabled():
            return
        parsed = self._parse_web_port_input()
        if parsed is None:
            return
        target_port = parsed
        if self.spn_web_port.value() != target_port:
            self.spn_web_port.blockSignals(True)
            self.spn_web_port.setValue(target_port)
            self.spn_web_port.blockSignals(False)
        ok = self.overlay.set_web_overlay_port(target_port)
        if ok:
            self._web_port_dirty = False
            self._web_port_err_port = None
            self._web_port_err_text = ""
            self._web_port_err_until = 0.0
        else:
            self._web_port_dirty = True
            self._web_port_err_port = target_port
            self._web_port_err_text = t("settings.web.port_in_use", port=target_port)
            self._web_port_err_until = time.monotonic() + 3.5
        self._last_web_overlay_sig = None
        self.refresh_connection_status()

    def _on_size_slider(self, px: int):
        self.overlay._resize_by_height(px)
        _, _, _, ch = self.overlay._ref_rect()
        self.overlay.cfg["rel_size"] = self.overlay.radar_size() / max(1, ch)
        self.overlay._apply_saved_placement()
        self.overlay._save_cfg_debounced()
        self.overlay.update()

    def refresh_connection_status(self):
        now = time.monotonic()
        with self.overlay.sync_state.lock:
            gsi_ok = self.overlay.sync_state.gsi_connected and (now - self.overlay.sync_state.gsi_last_ts < 5.0)
            nc_ok = self.overlay.sync_state.netcon_connected
        is_preview = bool(getattr(self.overlay, "_is_preview", False))
        map_name = str(self.overlay.overview.get("map_name", "") or "").strip()
        if map_name == "preview":
            map_name = ""
        if gsi_ok or nc_ok:
            state = "live"
            txt = (
                t("settings.status.cs2_connected_map", map=map_name)
                if map_name
                else t("settings.status.cs2_connected")
            )
            dot_col = "#4cc38a"
            txt_col = "#b8e6cf"
        elif is_preview:
            state = "preview"
            txt = t("settings.status.preview")
            dot_col = "#6d7785"
            txt_col = "#8c96a6"
        else:
            state = "demo"
            txt = (
                t("settings.status.demo_map", map=map_name)
                if map_name
                else t("settings.status.demo_loaded")
            )
            dot_col = "#5e9ad6"
            txt_col = "#b8d2ef"
        sig = (state, txt)
        if sig != self._last_conn_sig:
            self._last_conn_sig = sig
            self.status_dot.setStyleSheet(f"background: {dot_col}; border-radius: 3px;")
            self.status_lbl.setText(txt)
            self.status_lbl.setStyleSheet(f"font-size: 10.5px; font-weight: 600; color: {txt_col};")
            self.status_lbl.adjustSize()
            self._status_pill.adjustSize()

        web_srv = self.overlay.web_overlay_server
        cfg_port = max(
            WEB_OVERLAY_PORT_MIN,
            min(
                WEB_OVERLAY_PORT_MAX,
                int(
                    web_srv.port
                    if web_srv is not None
                    else self.overlay.cfg.get("web_overlay_port", WEB_OVERLAY_PORT_DEFAULT)
                ),
            ),
        )
        if not self._web_port_dirty and not self.spn_web_port.hasFocus() and self.spn_web_port.value() != cfg_port:
            self.spn_web_port.blockSignals(True)
            self.spn_web_port.setValue(cfg_port)
            self.spn_web_port.blockSignals(False)
        self._sync_web_port_button()
        self.btn_copy_web_overlay_url.setEnabled(web_srv is not None)
        self.btn_open_web_setup.setEnabled(web_srv is not None)
        if self._web_port_err_text and now < self._web_port_err_until:
            web_txt = self._web_port_err_text
            web_col = "#e5a95c"
        elif web_srv is None:
            self._web_port_err_text = ""
            web_txt = t("settings.web.port_unavailable")
            web_col = "#e5a95c"
        else:
            self._web_port_err_text = ""
            cnt = web_srv.client_count()
            if cnt > 0:
                web_txt = (
                    t("settings.web.connected_one", count=cnt)
                    if cnt == 1
                    else t("settings.web.connected_many", count=cnt)
                )
                web_col = "#4cc38a"
            else:
                web_txt = t("settings.web.idle")
                web_col = "#8c96a6"
        web_sig = (web_txt, web_col)
        if web_sig != getattr(self, "_last_web_overlay_sig", None):
            self._last_web_overlay_sig = web_sig
            self.lbl_web_overlay_status.setText(web_txt)
            self.lbl_web_overlay_status.setStyleSheet(f"font-size: 10.5px; color: {web_col};")

    def populate_players(self, players: list[dict]):
        self.remote_panel.populate_players(players)
        self.voice_panel.rebuild_voice_mixer(players)
        self.voice_panel.refresh_voice_ui()
        self.refresh_connection_status()

    def refresh_state(self):
        self.remote_panel.refresh_state()
        self.voice_panel.refresh_voice_ui()
        self.refresh_connection_status()
        self._refresh_trueview_label()

    def refresh_info(self):
        self.remote_panel.refresh_info()
        self.refresh_connection_status()
        self._refresh_trueview_label()

    def refresh_voice_ui(self):
        self.voice_panel.refresh_voice_ui()

    def _sync_window_size(self, screen: QRect | None = None):
        if self._body_wrap.layout() is not None:
            self._body_wrap.layout().activate()
        body_sh = self._body_wrap.sizeHint()
        hdr_h = self._header_bar.height() or self._header_bar.sizeHint().height()
        ftr_h = self._footer_bar.sizeHint().height()
        natural_w = max(962, body_sh.width() + 2)
        natural_h = body_sh.height() + hdr_h + ftr_h + 2
        if screen is None:
            screen = _screen_geom_for_rect(
                self.x(), self.y(), max(1, self.width()), max(1, self.height()), available=True
            )
        max_w = max(480, screen.width() - 16)
        max_h = max(360, screen.height() - 16)
        need_v = natural_h > max_h
        need_h = (natural_w + (14 if need_v else 0)) > max_w
        self._body_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if need_v else Qt.ScrollBarAlwaysOff)
        self._body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded if need_h else Qt.ScrollBarAlwaysOff)
        target_w = min(natural_w + (14 if need_v else 0), max_w)
        target_h = min(natural_h + (14 if need_h else 0), max_h)
        self.setFixedSize(target_w, target_h)

    def position_center(self):
        cs_rect = find_cs2_client_rect()
        if cs_rect:
            rx, ry, rw, rh, _ = cs_rect
        else:
            sg = _primary_screen_geom()
            rx, ry, rw, rh = sg.left(), sg.top(), sg.width(), sg.height()
        screen = _screen_geom_for_rect(rx, ry, rw, rh, available=True)
        self._sync_window_size(screen)
        x = rx + max(0, (rw - self.width()) // 2)
        y = ry + max(0, (rh - self.height()) // 2)
        x = max(screen.left(), min(x, screen.right() + 1 - self.width()))
        y = max(screen.top(), min(y, screen.bottom() + 1 - self.height()))
        self.move(x, y)
        self._positioned_once = True

    def mousePressEvent(self, event):
        pt = event.position().toPoint()
        in_header = self._header_bar.rect().contains(self._header_bar.mapFrom(self, pt))
        in_close = self._btn_header_close.rect().contains(self._btn_header_close.mapFrom(self, pt))
        if event.button() == Qt.LeftButton and in_header and not in_close:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        self._drag_origin = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_origin is not None and (event.buttons() & Qt.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_origin
            sg = _screen_geom_for_rect(target.x(), target.y(), self.width(), self.height(), available=True)
            tx = max(sg.left() - self.width() + 80, min(target.x(), sg.right() - 79))
            ty = max(sg.top(), min(target.y(), sg.bottom() - self._header_bar.height() + 1))
            self.move(tx, ty)
            event.accept()
            return
        if not (event.buttons() & Qt.LeftButton):
            self._drag_origin = None
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            was_dragging = self._drag_origin is not None
            self._drag_origin = None
            if was_dragging:
                cur_scr = QApplication.screenAt(self.frameGeometry().center()) or self.screen()
                scr_name = cur_scr.name() if cur_scr is not None else ""
                if scr_name and scr_name != getattr(self, "_last_screen_name", ""):
                    self._last_screen_name = scr_name
                    self._sync_window_size(cur_scr.availableGeometry() if cur_scr is not None else None)
                    from truepov.win32 import _clamp_window_to_screens

                    _clamp_window_to_screens(self)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            fw = QApplication.focusWidget()
            if fw is not None and isinstance(fw, (QSpinBox, QLineEdit, QComboBox)):
                if fw is self.spn_web_port or fw is self.spn_web_port.lineEdit():
                    self._reset_web_port_input()
                fw.clearFocus()
                self.setFocus(Qt.OtherFocusReason)
                event.accept()
                return
            if not (self.btn_key_enemies._capturing or self.btn_key_settings._capturing):
                self.overlay._toggle_edit_mode()
                event.accept()
                return
        super().keyPressEvent(event)

    def _reset_web_port_input(self):
        self._web_port_dirty = False
        self._web_port_err_port = None
        self._web_port_err_text = ""
        self._web_port_err_until = 0.0
        web_srv = self.overlay.web_overlay_server
        active_port = max(
            WEB_OVERLAY_PORT_MIN,
            min(
                WEB_OVERLAY_PORT_MAX,
                int(
                    web_srv.port
                    if web_srv is not None
                    else self.overlay.cfg.get("web_overlay_port", WEB_OVERLAY_PORT_DEFAULT)
                ),
            ),
        )
        self.spn_web_port.blockSignals(True)
        self.spn_web_port.setValue(active_port)
        self.spn_web_port.blockSignals(False)
        self._sync_web_port_button()

    def closeEvent(self, event):
        if self.overlay.edit_mode and not getattr(self.overlay, "_quitting", False):
            self.overlay._toggle_edit_mode()
            event.ignore()
            return
        super().closeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        cur_scr = QApplication.screenAt(self.frameGeometry().center()) or self.screen()
        self._last_screen_name = cur_scr.name() if cur_scr is not None else ""
        self.setFocus(Qt.OtherFocusReason)

    def hideEvent(self, event):
        self._drag_origin = None
        if hasattr(self, "btn_key_enemies") and self.btn_key_enemies._capturing:
            self.btn_key_enemies._end_capture()
        if hasattr(self, "btn_key_settings") and self.btn_key_settings._capturing:
            self.btn_key_settings._end_capture()
        if getattr(self, "_reset_armed", False) or (hasattr(self, "_reset_arm_timer") and self._reset_arm_timer.isActive()):
            self._disarm_reset_layout()
        if getattr(self, "_quit_armed", False) or (hasattr(self, "_quit_arm_timer") and self._quit_arm_timer.isActive()):
            self._disarm_quit_btn()
        if hasattr(self, "_copy_url_timer") and self._copy_url_timer.isActive():
            self._copy_url_timer.stop()
            self.btn_copy_web_overlay_url.setText(t("settings.web.copy_url"))
        if hasattr(self, "spn_web_port"):
            self._reset_web_port_input()
        super().hideEvent(event)
