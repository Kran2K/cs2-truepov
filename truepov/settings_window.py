from __future__ import annotations

import math
import time
import webbrowser
from typing import TYPE_CHECKING

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from truepov.config import (
    HALFTIME_SKIP_DEFAULT,
    KEYSTROKE_STYLE_DEFAULT,
    KEYSTROKE_STYLE_KEYS,
    KEYSTROKE_STYLES,
    PLAYER_LOCK_DEATH_DELAY_DEFAULT,
    PLAYER_LOCK_DEATH_DELAY_MAX,
    PLAYER_LOCK_DEATH_DELAY_MIN,
    PLAYER_LOCK_DEATH_LEAD_DEFAULT,
    PLAYER_LOCK_DEATH_LEAD_MAX,
    PLAYER_LOCK_DEATH_LEAD_MIN,
    PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT,
    PLAYER_LOCK_KILL_LEAD_DEFAULT,
    PLAYER_LOCK_KILL_LEAD_MAX,
    PLAYER_LOCK_KILL_LEAD_MIN,
    PLAYER_LOCK_ROUND_LEAD_AUTO,
    PLAYER_LOCK_ROUND_LEAD_DEFAULT,
    PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC,
    PLAYER_LOCK_ROUND_LEAD_MAX,
    PLAYER_LOCK_ROUND_LEAD_MIN,
    PLAYER_LOCK_SAVE_SKIP_DEFAULT,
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
    VOICE_REACTION_SEC_DEFAULT,
    VOICE_REACTION_SEC_MAX,
    VOICE_REACTION_SEC_MIN,
    WEB_OVERLAY_PORT_DEFAULT,
    WEB_OVERLAY_PORT_MAX,
    WEB_OVERLAY_PORT_MIN,
    _normalize_round_lead,
)
from truepov.hud_widgets import (
    HUD_COLOR_PRESETS,
    HUD_TEAM_COLORS,
    VOICE_PLAYER_COLORS,
    _HotkeyButton,
    _make_hud_swatch_icon,
)
from truepov.i18n import (
    SUPPORTED_LANGUAGES,
    get_language,
    t,
    ui_font_css,
    ui_font_families,
)
from truepov.ui_theme import (
    DarkCheckBox as _DarkCheckBox,
    SCROLLBAR_CSS as _SCROLLBAR_CSS,
    StyledComboBox as _StyledComboBox,
    ToggleSwitch as _ToggleSwitch,
    _IgnoreUnfocusedWheelFilter,
    configure_slider_page_step as _configure_slider_page_step,
    install_unfocused_wheel_guard as _install_unfocused_wheel_guard,
    make_settings_card as _make_settings_card,
)
from truepov.win32 import (
    _primary_screen_geom,
    _screen_geom_for_rect,
    _sync_interactive_cursor,
    find_cs2_client_rect,
)

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay


class OverlaySettingsWindow(QWidget):
    def __init__(self, overlay: "TruePovOverlay"):
        super().__init__()
        self.overlay = overlay
        self._positioned_once = False
        self._drag_origin = None
        self._last_conn_sig: tuple | None = None
        self._slider_labels: list[QLabel] = []
        self._hotkey_status_msg: str = ""
        self.setObjectName("settingsRoot")
        self.setFocusPolicy(Qt.ClickFocus)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self._base_qss = (
            """
            QWidget#settingsRoot {
                background-color: #15171a;
                border: 1px solid #2c313a;
            }
            QScrollArea#settingsBodyScroll,
            QScrollArea#settingsBodyScroll > QWidget > QWidget,
            QWidget#settingsBodyWrap {
                background-color: #15171a;
                border: none;
            }
            QFrame#headerBar {
                background-color: #1a1e24;
                border: none;
                border-bottom: 1px solid #262c35;
            }
            QFrame#statusPill {
                background-color: rgba(255, 255, 255, 0.04);
                border: none;
                border-radius: 9px;
            }
            QFrame#footerBar {
                background-color: #1a1e24;
                border: none;
                border-top: 1px solid #262c35;
            }
            QFrame[class="card"] {
                background-color: #1b1f25;
                border: 1px solid #272d37;
                border-radius: 6px;
            }
            QFrame[class="tabBar"] {
                background-color: #111317;
                border: 1px solid #252a33;
                border-radius: 6px;
            }
            QLabel, QCheckBox {
                background: transparent;
                color: #dcdfe4;
                font-family: "Segoe UI", sans-serif;
                font-size: 12px;
            }
            QLabel:disabled, QCheckBox:disabled { color: #58606d; }
            QLabel[class="paneHdr"] {
                font-size: 10px;
                font-weight: 700;
                color: #7d8797;
                letter-spacing: 0.5px;
            }
            QLabel[class="cardTitle"] {
                font-size: 11px;
                font-weight: 600;
                color: #9aa4b2;
            }
            QLabel[class="hint"] {
                font-size: 10.5px;
                color: #788291;
            }
            QLabel[class="hint"]:disabled { color: #4e5561; }
            QLabel[class="valLbl"] {
                font-size: 11px;
                color: #b8c2d0;
                font-weight: 600;
                padding-right: 3px;
            }
            QLabel[class="valLbl"]:disabled { color: #58606d; }
            QSlider::groove:horizontal { height: 4px; background: #2a2e35; border-radius: 2px; }
            QSlider::sub-page:horizontal { height: 4px; background: #3b6998; border-radius: 2px; }
            QSlider::handle:horizontal { width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: #d4dbe4; }
            QSlider::handle:horizontal:hover { background: #ffffff; border: 1px solid #6ba6e0; }
            QSlider::handle:horizontal:pressed { background: #9bc4ee; }
            QSlider::handle:horizontal:disabled { background: #4a505b; }
            QSlider::sub-page:horizontal:disabled { background: #262b33; }
            QSlider[muted="true"]::sub-page:horizontal { background: #2a313c; }
            QSlider[muted="true"]::handle:horizontal { background: #7f8998; }
            QSlider[muted="true"]::handle:horizontal:hover { background: #d4dbe4; border: 1px solid #6ba6e0; }
            QSlider:focus { border: none; outline: none; }
            QSlider::handle:horizontal:focus { border: 1px solid #8cc4ff; background: #eaf2fb; }
            QPushButton {
                background: #1f2329; border: 1px solid #303640; border-radius: 4px;
                padding: 4px 10px; font-family: "Segoe UI", sans-serif; font-size: 12px; font-weight: 500; color: #dcdfe4;
            }
            QPushButton:hover { background: #282d35; border-color: #487bb0; }
            QPushButton:pressed { background: #16191e; border-color: #699dd1; }
            QPushButton:focus { border-color: #8cc4ff; }
            QPushButton:disabled { background: #181b20; color: #5b626e; border-color: #252932; }
            QPushButton#headerCloseBtn {
                background: transparent; border: none; border-radius: 4px;
                color: #8c96a6; font-size: 14px; font-weight: 600; padding: 0px;
            }
            QPushButton#headerCloseBtn:hover { background: #3a2326; color: #f4d8da; }
            QPushButton#headerCloseBtn:pressed { background: #4d2c30; color: #ffffff; }
            QPushButton#headerCloseBtn:focus { border: 1px solid #8cc4ff; }
            QPushButton[class="primary"] {
                background: #335d8a; border: 1px solid #487bb0; border-radius: 4px;
                padding: 5px 14px; font-weight: 600; color: #f0f4f8;
            }
            QPushButton[class="primary"]:hover { background: #3d6da1; }
            QPushButton[class="primary"]:pressed { background: #284a6e; }
            QPushButton[class="primary"]:focus { border-color: #8cc4ff; }
            QPushButton[class="tabBtn"] {
                background: transparent; border: none; border-radius: 4px;
                padding: 4px 8px; font-size: 11.5px; font-weight: 600; color: #8c96a6;
            }
            QPushButton[class="tabBtn"]:hover { color: #dcdfe4; background: #1d2229; }
            QPushButton[class="tabBtn"]:pressed { background: #242b34; }
            QPushButton[class="tabBtn"]:focus { border: 1px solid #8cc4ff; }
            QPushButton[class="tabBtn"][active="true"] {
                background: #2c4f75; border: 1px solid #4372a3; color: #f4f7fb;
            }
            QPushButton[class="segBtn"] {
                background: #16191e; border: 1px solid #2b303a; border-radius: 4px;
                padding: 3px 8px; font-size: 11px; font-weight: 500; color: #9aa4b2;
            }
            QPushButton[class="segBtn"]:hover { background: #21262e; border-color: #487bb0; color: #e4e8ee; }
            QPushButton[class="segBtn"]:pressed { background: #121519; }
            QPushButton[class="segBtn"]:focus { border-color: #8cc4ff; }
            QPushButton[class="segBtn"][active="true"] {
                background: #335d8a; border: 1px solid #487bb0; color: #f4f7fb; font-weight: 600;
            }
            QPushButton[class="segBtn"]:disabled {
                background: #16191e; border-color: #22262e; color: #525965;
            }
            QPushButton[class="segBtn"][active="true"]:disabled {
                background: #203144; border-color: #2f4966; color: #70869e;
            }
            QPushButton[class="keybtn"] {
                background: #16191e; border: 1px solid #303640; color: #e4e8ee; font-weight: 600;
                padding: 3px 8px; min-width: 72px;
            }
            QPushButton[class="keybtn"]:hover { background: #252b34; border-color: #487bb0; }
            QPushButton[class="keybtn"]:pressed { background: #121519; }
            QPushButton[class="keybtn"]:focus { border-color: #8cc4ff; }
            QPushButton[class="keybtn"][capturing="true"] {
                background: #223850; border: 1px solid #6aa8e8; color: #ffffff;
            }
            QCheckBox { spacing: 6px; }
            QComboBox {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 12px;
                padding: 3px 22px 3px 8px; min-height: 18px;
            }
            QComboBox:hover, QComboBox:focus { border-color: #487bb0; }
            QComboBox:disabled { background: #16181c; color: #58606d; border-color: #232730; }
            QComboBox::drop-down { border: none; width: 18px; }
            QComboBox QAbstractItemView {
                background: #1a1d22; border: 1px solid #303640; color: #dcdfe4;
                selection-background-color: #335d8a; selection-color: #f0f4f8; outline: 0;
            }
            QSpinBox {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 11.5px;
                padding: 2px 5px; min-height: 18px;
                selection-background-color: #335d8a; selection-color: #f0f4f8;
            }
            QSpinBox:hover, QSpinBox:focus { border-color: #487bb0; }
            QSpinBox:disabled { background: #16181c; color: #58606d; border-color: #232730; }
            QSpinBox[class="inlineSpin"] {
                background: transparent; border: none; border-radius: 4px;
                color: #b8c2d0; font-size: 11px; font-weight: 600; padding: 0px; min-height: 18px;
            }
            QSpinBox[class="inlineSpin"]:hover {
                background: #16191e; border: 1px solid #2e343f; color: #dcdfe4;
            }
            QSpinBox[class="inlineSpin"]:focus {
                background: #16191e; border: 1px solid #487bb0; color: #f0f4f8;
            }
            QSpinBox[class="inlineSpin"]:disabled {
                background: transparent; border: none; color: #58606d;
            }
            QSpinBox::up-button, QSpinBox::down-button {
                subcontrol-origin: border; width: 0px; height: 0px; border: none;
            }
            """
            + _SCROLLBAR_CSS
        )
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
        self._left_pane = left_pane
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

        make_card = _make_settings_card

        def add_slider(parent_l: QVBoxLayout, label: str, min_v: int, max_v: int, init_v: int, fmt, on_change):
            row = QHBoxLayout()
            row.setSpacing(8)
            lbl = QLabel(label)
            lbl.setMinimumWidth(80)
            self._slider_labels.append(lbl)
            val_lbl = QLabel(fmt(init_v))
            val_lbl.setProperty("class", "valLbl")
            val_lbl.setFixedWidth(52)
            val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            sld = QSlider(Qt.Horizontal)
            sld.setRange(min_v, max_v)
            sld.setValue(init_v)
            sld.setCursor(Qt.PointingHandCursor)
            _configure_slider_page_step(sld)
            _install_unfocused_wheel_guard(sld)

            def _changed(v):
                val_lbl.setText(fmt(v))
                on_change(v)

            sld.valueChanged.connect(_changed)
            row.addWidget(lbl)
            row.addWidget(sld, 1)
            row.addWidget(val_lbl)
            parent_l.addLayout(row)
            return lbl, sld, val_lbl

        self.left_hdr = QLabel(t("settings.pane.overlay"))
        self.left_hdr.setProperty("class", "paneHdr")
        self.left_hdr.setFixedHeight(22)
        self.left_hdr.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        left_l.addWidget(self.left_hdr)

        tab_bar = QFrame()
        tab_bar.setProperty("class", "tabBar")
        tab_bar_l = QHBoxLayout(tab_bar)
        tab_bar_l.setContentsMargins(3, 3, 3, 3)
        tab_bar_l.setSpacing(3)
        self._left_tab_btns: list[QPushButton] = []
        self._left_tab_keys = ("settings.tab.radar", "settings.tab.hud", "settings.tab.general")
        self.left_stack = QStackedWidget()
        for idx, t_key in enumerate(self._left_tab_keys):
            tb = QPushButton(t(t_key))
            tb.setProperty("class", "tabBtn")
            tb.setCursor(Qt.PointingHandCursor)
            tb.clicked.connect(lambda _=False, i=idx: self._set_left_tab(i))
            self._left_tab_btns.append(tb)
            tab_bar_l.addWidget(tb, 1)
        left_l.addWidget(tab_bar)
        left_l.addWidget(self.left_stack, 1)

        # --- Tab 0: Radar ---
        page_radar = QWidget()
        pr_l = QVBoxLayout(page_radar)
        pr_l.setContentsMargins(0, 0, 0, 0)
        pr_l.setSpacing(8)

        self.card_r_disp, crd_l = make_card(t("settings.card.display"))
        r_top = QHBoxLayout()
        r_top.setSpacing(8)
        self.chk_radar = _ToggleSwitch(t("settings.radar.toggle"))
        self.chk_radar.setToolTip(t("settings.radar.toggle_tooltip"))
        self.mode_btn = QPushButton()
        self.mode_btn.setCursor(Qt.PointingHandCursor)
        self.mode_btn.clicked.connect(self._toggle_mode)
        r_top.addWidget(self.chk_radar, 1)
        r_top.addWidget(self.mode_btn)
        crd_l.addLayout(r_top)

        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        self.lbl_hud_color = QLabel(t("settings.radar.hud_color"))
        self.lbl_hud_color.setMinimumWidth(80)
        hud_color_tip = t("settings.radar.hud_color_tooltip")
        self.lbl_hud_color.setToolTip(hud_color_tip)
        self._slider_labels.append(self.lbl_hud_color)
        self.cmb_hud_color = _StyledComboBox()
        self.cmb_hud_color.setToolTip(hud_color_tip)
        for cid, _label, col in HUD_COLOR_PRESETS:
            self.cmb_hud_color.addItem(_make_hud_swatch_icon(cid, col), t(f"settings.hud_color.{cid}"), cid)
        self.cmb_hud_color.currentIndexChanged.connect(self._on_hud_color_changed)
        theme_row.addWidget(self.lbl_hud_color)
        theme_row.addWidget(self.cmb_hud_color, 1)
        crd_l.addLayout(theme_row)
        pr_l.addWidget(self.card_r_disp)

        self.card_r_opts, cro_l = make_card(t("settings.card.map_options"))
        self.chk_rotate = _DarkCheckBox(t("settings.radar.rotate"))
        self.chk_rotate.setToolTip(t("settings.radar.rotate_tooltip"))
        self.chk_centered = _DarkCheckBox(t("settings.radar.always_centered"))
        self.chk_centered.setToolTip(t("settings.radar.always_centered_tooltip"))
        self.chk_square = _DarkCheckBox(t("settings.radar.square"))
        self.chk_square.setToolTip(t("settings.radar.square_tooltip"))
        self.chk_stretch = _DarkCheckBox(t("settings.radar.stretch_43"))
        self.chk_stretch.setToolTip(t("settings.radar.stretch_43_tooltip"))
        self.chk_utility = _DarkCheckBox(t("settings.radar.smokes_fire"))
        self.chk_elev_arrows = _DarkCheckBox(t("settings.radar.elev_arrows"))
        self.chk_elev_arrows.setToolTip(t("settings.radar.elev_arrows_tooltip"))
        r_grid = QGridLayout()
        r_grid.setContentsMargins(0, 0, 0, 0)
        r_grid.setHorizontalSpacing(10)
        r_grid.setVerticalSpacing(6)
        r_grid.addWidget(self.chk_rotate, 0, 0)
        r_grid.addWidget(self.chk_centered, 0, 1)
        r_grid.addWidget(self.chk_square, 1, 0)
        r_grid.addWidget(self.chk_stretch, 1, 1)
        r_grid.addWidget(self.chk_utility, 2, 0)
        r_grid.addWidget(self.chk_elev_arrows, 2, 1)
        cro_l.addLayout(r_grid)
        pr_l.addWidget(self.card_r_opts)

        for chk, key in (
            (self.chk_radar, "radar_enabled"),
            (self.chk_rotate, "rotate"),
            (self.chk_centered, "always_centered"),
            (self.chk_square, "square"),
            (self.chk_stretch, "stretch_43"),
            (self.chk_utility, "radar_utility"),
            (self.chk_elev_arrows, "radar_elev_arrows"),
        ):
            chk.setChecked(bool(self.overlay.cfg[key]))
            chk.toggled.connect(lambda val, k=key: self._on_toggle(k, bool(val)))

        self.card_r_dim, crdim_l = make_card(t("settings.card.size_opacity"))
        self.lbl_size_name, self.sld_size, self.lbl_size_val = add_slider(
            crdim_l,
            t("settings.radar.size"),
            160,
            720,
            self.overlay.radar_size(),
            lambda v: f"{v}px",
            self._on_size_slider,
        )
        self.lbl_zoom_name, self.sld_zoom, self.lbl_zoom_val = add_slider(
            crdim_l,
            t("settings.radar.zoom"),
            25,
            100,
            int(round(self.overlay.cfg["radar_scale"] * 100)),
            lambda v: f"{v / 100:.2f}",
            lambda v: self._set_cfg("radar_scale", round(v / 100.0, 2)),
        )
        self.lbl_icons_name, self.sld_icons, self.lbl_icons_val = add_slider(
            crdim_l,
            t("settings.radar.icons"),
            40,
            140,
            int(round(self.overlay.cfg["icon_scale"] * 100)),
            lambda v: f"{v / 100:.2f}",
            lambda v: self._set_cfg("icon_scale", round(v / 100.0, 2)),
        )
        self.lbl_opacity_name, self.sld_opacity, self.lbl_opacity_val = add_slider(
            crdim_l,
            t("settings.radar.opacity"),
            10,
            95,
            int(round(self.overlay.cfg["bg_alpha"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._set_cfg("bg_alpha", round(v / 100.0, 2)),
        )
        pr_l.addWidget(self.card_r_dim)
        pr_l.addStretch(1)
        self.left_stack.addWidget(page_radar)

        # --- Tab 1: HUD ---
        page_hud = QWidget()
        ph_l = QVBoxLayout(page_hud)
        ph_l.setContentsMargins(0, 0, 0, 0)
        ph_l.setSpacing(7)

        card_h_glob, chg_l = make_card()
        self.lbl_hud_alpha_name, self.sld_hud_alpha, self.lbl_hud_alpha_val = add_slider(
            chg_l,
            t("settings.hud.opacity"),
            15,
            95,
            int(round(self.overlay.cfg["hud_alpha"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._set_hud_cfg("hud_alpha", round(v / 100.0, 2)),
        )
        ph_l.addWidget(card_h_glob)

        card_h_keys, self.keys_card_layout = make_card()
        self.chk_keys = _ToggleSwitch(t("settings.hud.keystrokes"))
        self.keys_card_layout.addWidget(self.chk_keys)
        ks_style_row = QHBoxLayout()
        ks_style_row.setSpacing(8)
        self.lbl_keys_style_name = QLabel(t("settings.hud.layout"))
        self.lbl_keys_style_name.setMinimumWidth(80)
        self._slider_labels.append(self.lbl_keys_style_name)
        self.cmb_keys_style = _StyledComboBox()
        for ks_key, _ks_label in KEYSTROKE_STYLES:
            self.cmb_keys_style.addItem(t(f"settings.keystrokes.{ks_key}"), ks_key)
        self.cmb_keys_style.currentIndexChanged.connect(self._on_keys_style_changed)
        ks_style_row.addWidget(self.lbl_keys_style_name)
        ks_style_row.addWidget(self.cmb_keys_style, 1)
        self.keys_card_layout.addLayout(ks_style_row)
        self.lbl_keys_scale_name, self.sld_keys_scale, self.lbl_keys_scale_val = add_slider(
            self.keys_card_layout,
            t("settings.hud.scale"),
            50,
            180,
            int(round(self.overlay.cfg["keys_scale"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._on_hud_scale("keys_scale", v),
        )
        ph_l.addWidget(card_h_keys)

        card_h_strafe, chs_l = make_card()
        st_hdr = QHBoxLayout()
        st_hdr.setSpacing(6)
        self.chk_strafe = _ToggleSwitch(t("settings.hud.strafe"))
        st_hdr.addWidget(self.chk_strafe, 1)
        self._strafe_style_btns: dict[str, QPushButton] = {}
        for st_key, st_tkey in (("gauge", "settings.hud.strafe_gauge"), ("graph", "settings.hud.strafe_graph")):
            sb = QPushButton(t(st_tkey))
            sb.setProperty("class", "segBtn")
            sb.setMinimumWidth(56)
            sb.setCursor(Qt.PointingHandCursor)
            sb.clicked.connect(lambda _=False, sk=st_key: self._on_strafe_style_changed(sk))
            self._strafe_style_btns[st_key] = sb
            st_hdr.addWidget(sb)
        chs_l.addLayout(st_hdr)

        self.lbl_strafe_scale_name, self.sld_strafe_scale, self.lbl_strafe_scale_val = add_slider(
            chs_l,
            t("settings.hud.scale"),
            50,
            180,
            int(round(self.overlay.cfg["strafe_scale"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._on_hud_scale("strafe_scale", v),
        )
        sw_init = int(self.overlay.cfg.get("strafe_width", STRAFE_WIDTH_DEFAULT))
        sw_row = QHBoxLayout()
        sw_row.setSpacing(8)
        self.lbl_sw = QLabel(t("settings.hud.width"))
        self.lbl_sw.setMinimumWidth(80)
        self._slider_labels.append(self.lbl_sw)
        self.sld_strafe_width = QSlider(Qt.Horizontal)
        self.sld_strafe_width.setRange(STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX)
        self.sld_strafe_width.setValue(sw_init)
        self.sld_strafe_width.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_strafe_width)
        _install_unfocused_wheel_guard(self.sld_strafe_width)
        self.spn_strafe_width = QSpinBox()
        self.spn_strafe_width.setProperty("class", "inlineSpin")
        self.spn_strafe_width.setRange(STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX)
        self.spn_strafe_width.setSuffix("px")
        self.spn_strafe_width.setButtonSymbols(QSpinBox.NoButtons)
        self.spn_strafe_width.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spn_strafe_width.setFixedWidth(52)
        self.spn_strafe_width.setCursor(Qt.IBeamCursor)
        self.spn_strafe_width.setToolTip(t("settings.hud.width_tooltip"))
        self.spn_strafe_width.setContentsMargins(0, 0, 0, 0)
        if self.spn_strafe_width.lineEdit() is not None:
            self.spn_strafe_width.lineEdit().setStyleSheet(
                "QLineEdit { border: none; padding: 0px; margin: 0px; background: transparent; }"
            )
            self.spn_strafe_width.lineEdit().setTextMargins(0, 0, 0, 0)
            self.spn_strafe_width.lineEdit().setContentsMargins(0, 0, 0, 0)
        self.spn_strafe_width.setValue(sw_init)
        _install_unfocused_wheel_guard(self.spn_strafe_width)
        self.sld_strafe_width.valueChanged.connect(self._on_strafe_width)
        self.spn_strafe_width.valueChanged.connect(self._on_strafe_width)
        sw_row.addWidget(self.lbl_sw)
        sw_row.addWidget(self.sld_strafe_width, 1)
        sw_row.addWidget(self.spn_strafe_width)
        chs_l.addLayout(sw_row)

        self.lbl_strafe_time_name, self.sld_strafe_time, self.lbl_strafe_time_val = add_slider(
            chs_l,
            t("settings.hud.time_window"),
            int(round(STRAFE_TIME_MIN * 10)),
            int(round(STRAFE_TIME_MAX * 10)),
            int(round(self.overlay.cfg["strafe_window_sec"] * 10)),
            lambda v: f"{v / 10:.1f}{t('unit.sec_suffix')}",
            lambda v: self._set_hud_cfg("strafe_window_sec", round(v / 10.0, 1)),
        )
        ph_l.addWidget(card_h_strafe)

        self.card_h_alerts, cha_l = make_card(t("settings.card.alerts"))
        self.chk_utility_hit = _DarkCheckBox(t("settings.hud.utility_hit"))
        self.chk_utility_hit.setToolTip(t("settings.hud.utility_hit_tooltip"))
        self.chk_skip_banner = _DarkCheckBox(t("settings.hud.skip_banner"))
        self.chk_skip_banner.setToolTip(t("settings.hud.skip_banner_tooltip"))
        self.chk_utility_chat = _DarkCheckBox(t("settings.hud.utility_chat"))
        self.chk_utility_chat.setToolTip(t("settings.hud.utility_chat_tooltip"))
        a_grid = QGridLayout()
        a_grid.setContentsMargins(0, 0, 0, 0)
        a_grid.setHorizontalSpacing(10)
        a_grid.setVerticalSpacing(6)
        a_grid.addWidget(self.chk_utility_hit, 0, 0)
        a_grid.addWidget(self.chk_skip_banner, 0, 1)
        a_grid.addWidget(self.chk_utility_chat, 1, 0)
        cha_l.addLayout(a_grid)
        ph_l.addWidget(self.card_h_alerts)
        ph_l.addStretch(1)
        self.left_stack.addWidget(page_hud)

        for chk, key in (
            (self.chk_keys, "keys_enabled"),
            (self.chk_strafe, "strafe_enabled"),
            (self.chk_utility_hit, "utility_hit_enabled"),
            (self.chk_skip_banner, "skip_banner_enabled"),
            (self.chk_utility_chat, "utility_chat_enabled"),
        ):
            chk.setChecked(bool(self.overlay.cfg[key]))
            chk.toggled.connect(lambda val, k=key: self._on_toggle(k, bool(val)))

        # --- Tab 2: General ---
        page_keys = QWidget()
        pk_l = QVBoxLayout(page_keys)
        pk_l.setContentsMargins(0, 0, 0, 0)
        pk_l.setSpacing(7)

        self.card_lang, clang_l = make_card(t("settings.card.language"))
        self.cmb_language = _StyledComboBox()
        for code, native_name in SUPPORTED_LANGUAGES:
            self.cmb_language.addItem(native_name, code)
        cur_lang_idx = self.cmb_language.findData(get_language())
        if cur_lang_idx >= 0:
            self.cmb_language.setCurrentIndex(cur_lang_idx)
        self.cmb_language.currentIndexChanged.connect(self._on_language_changed)
        clang_l.addWidget(self.cmb_language)
        pk_l.addWidget(self.card_lang)

        self.card_sync, csync_l = make_card(t("settings.card.sync"))
        self.lbl_sync_name, self.sld_sync, self.lbl_sync_val = add_slider(
            csync_l,
            t("settings.radar.tick_sync"),
            SYNC_OFFSET_TICKS_MIN,
            SYNC_OFFSET_TICKS_MAX,
            int(self.overlay.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT)),
            self._format_sync_offset,
            self._on_sync_offset,
        )
        sync_tip = t("settings.radar.tick_sync_tooltip")
        self.lbl_sync_name.setToolTip(sync_tip)
        self.sld_sync.setToolTip(sync_tip)
        self.lbl_sync_val.setToolTip(sync_tip)

        trueview_row = QHBoxLayout()
        trueview_row.setSpacing(8)
        self.chk_trueview_sync = _ToggleSwitch(t("settings.radar.trueview_sync"))
        trueview_tip = t("settings.radar.trueview_sync_tooltip")
        self.chk_trueview_sync.setToolTip(trueview_tip)
        self.chk_trueview_sync.setChecked(bool(self.overlay.cfg["trueview_sync"]))
        self.chk_trueview_sync.toggled.connect(lambda val: self._on_toggle("trueview_sync", bool(val)))
        self.lbl_trueview_val = QLabel("")
        self.lbl_trueview_val.setProperty("class", "valLbl")
        self.lbl_trueview_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_trueview_val.setToolTip(trueview_tip)
        trueview_row.addWidget(self.chk_trueview_sync, 1)
        trueview_row.addWidget(self.lbl_trueview_val)
        csync_l.addLayout(trueview_row)
        pk_l.addWidget(self.card_sync)

        self.card_hk, chk_l = make_card(t("settings.card.shortcuts"))
        self.btn_key_enemies = _HotkeyButton(self, "key_enemies")
        self.btn_key_settings = _HotkeyButton(self, "key_settings")
        self._hk_title_lbls: list[tuple[QLabel, str]] = []
        self._hk_desc_lbls: list[tuple[QLabel, str]] = []
        for title_key, desc_key, key_btn in (
            ("settings.shortcuts.toggle_enemies", "settings.shortcuts.toggle_enemies_desc", self.btn_key_enemies),
            ("settings.shortcuts.toggle_settings", "settings.shortcuts.toggle_settings_desc", self.btn_key_settings),
        ):
            k_row = QHBoxLayout()
            k_row.setSpacing(8)
            info_col = QVBoxLayout()
            info_col.setSpacing(1)
            lbl_t = QLabel(t(title_key))
            lbl_t.setStyleSheet("font-weight: 600;")
            lbl_d = QLabel(t(desc_key))
            lbl_d.setProperty("class", "hint")
            lbl_d.setWordWrap(True)
            self._hk_title_lbls.append((lbl_t, title_key))
            self._hk_desc_lbls.append((lbl_d, desc_key))
            info_col.addWidget(lbl_t)
            info_col.addWidget(lbl_d)
            k_row.addLayout(info_col, 1)
            k_row.addWidget(key_btn)
            chk_l.addLayout(k_row)
        self.lbl_hotkey_status = QLabel("")
        self.lbl_hotkey_status.setProperty("class", "hint")
        self.lbl_hotkey_status.setWordWrap(True)
        self.lbl_hotkey_status.setVisible(False)
        chk_l.addWidget(self.lbl_hotkey_status)
        pk_l.addWidget(self.card_hk)

        self.card_web_overlay, cweb_l = make_card()
        init_web_port = max(
            WEB_OVERLAY_PORT_MIN,
            min(
                WEB_OVERLAY_PORT_MAX,
                int(
                    self.overlay.web_overlay_server.port
                    if self.overlay.web_overlay_server is not None
                    else self.overlay.cfg.get("web_overlay_port", WEB_OVERLAY_PORT_DEFAULT)
                ),
            ),
        )
        web_hdr = QHBoxLayout()
        web_hdr.setContentsMargins(0, 0, 0, 0)
        web_hdr.setSpacing(6)
        self.lbl_web_title = QLabel(t("settings.card.web_overlay"))
        self.lbl_web_title.setProperty("class", "cardTitle")
        self.card_web_overlay.title_label = self.lbl_web_title
        self._web_port_dirty = False
        self._web_port_err_port: int | None = None
        self._web_port_err_text = ""
        self._web_port_err_until = 0.0
        self._last_screen_name: str = ""
        self.lbl_web_overlay_status = QLabel("")
        self.lbl_web_overlay_status.setProperty("class", "hint")
        self.lbl_web_overlay_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        web_hdr.addWidget(self.lbl_web_title)
        web_hdr.addStretch(1)
        web_hdr.addWidget(self.lbl_web_overlay_status)
        cweb_l.addLayout(web_hdr)

        web_addr_row = QHBoxLayout()
        web_addr_row.setSpacing(6)
        web_url_box = QFrame()
        web_url_box.setObjectName("webUrlBox")
        web_url_box.setFixedHeight(26)
        web_url_box.setStyleSheet(
            "QFrame#webUrlBox { background: #14171c; border: 1px solid #2b313c; border-radius: 4px; }"
        )
        web_url_l = QHBoxLayout(web_url_box)
        web_url_l.setContentsMargins(8, 0, 6, 0)
        web_url_l.setSpacing(0)
        self.lbl_web_url_prefix = QLabel("http://127.0.0.1:")
        self.lbl_web_url_prefix.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 11px; color: #8c96a6; background: transparent;"
        )
        self.spn_web_port = QSpinBox()
        self.spn_web_port.setRange(WEB_OVERLAY_PORT_MIN, WEB_OVERLAY_PORT_MAX)
        self.spn_web_port.setValue(init_web_port)
        self.spn_web_port.setButtonSymbols(QSpinBox.NoButtons)
        self.spn_web_port.setFixedWidth(54)
        self.spn_web_port.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.spn_web_port.setToolTip(t("settings.web.port_tooltip"))
        self.spn_web_port.setStyleSheet(
            "QSpinBox { background: transparent; border: none; padding: 0px; margin: 0px; "
            "color: #e4e8ee; font-family: Consolas, monospace; font-size: 11px; font-weight: 600; }"
        )
        if self.spn_web_port.lineEdit() is not None:
            self.spn_web_port.lineEdit().setStyleSheet(
                "QLineEdit { background: transparent; border: none; padding: 0px; margin: 0px; "
                "color: #e4e8ee; font-family: Consolas, monospace; font-size: 11px; font-weight: 600; }"
            )
            self.spn_web_port.lineEdit().textChanged.connect(self._on_web_port_text_changed)
            self.spn_web_port.lineEdit().returnPressed.connect(self._on_apply_web_port)
        _install_unfocused_wheel_guard(self.spn_web_port)
        self.spn_web_port.valueChanged.connect(self._on_web_port_edited)
        web_url_l.addWidget(self.lbl_web_url_prefix)
        web_url_l.addWidget(self.spn_web_port)
        web_url_l.addStretch(1)

        self.btn_apply_web_port = QPushButton(t("settings.web.apply_port"))
        self.btn_apply_web_port.setCursor(Qt.PointingHandCursor)
        self.btn_apply_web_port.setFixedHeight(26)
        self.btn_apply_web_port.setStyleSheet(
            "QPushButton { background: #335d8a; border: 1px solid #487bb0; border-radius: 4px; "
            "padding: 0px 10px; font-size: 11px; font-weight: 600; color: #f0f4f8; }"
            "QPushButton:hover { background: #3d6da1; }"
            "QPushButton:pressed { background: #284a6e; }"
            "QPushButton:disabled { background: #181b20; border-color: #252932; color: #5b626e; font-weight: 500; }"
        )
        self.btn_apply_web_port.clicked.connect(self._on_apply_web_port)
        web_addr_row.addWidget(web_url_box, 1)
        web_addr_row.addWidget(self.btn_apply_web_port)
        cweb_l.addLayout(web_addr_row)

        web_btn_row = QHBoxLayout()
        web_btn_row.setSpacing(6)
        self.btn_copy_web_overlay_url = QPushButton(t("settings.web.copy_url"))
        self.btn_copy_web_overlay_url.setCursor(Qt.PointingHandCursor)
        self.btn_copy_web_overlay_url.clicked.connect(self._on_copy_web_overlay_url)
        self.btn_open_web_setup = QPushButton(t("settings.web.setup"))
        self.btn_open_web_setup.setCursor(Qt.PointingHandCursor)
        self.btn_open_web_setup.setToolTip(t("settings.web.setup_tooltip"))
        self.btn_open_web_setup.clicked.connect(self._on_open_web_setup)
        web_btn_row.addWidget(self.btn_copy_web_overlay_url, 1)
        web_btn_row.addWidget(self.btn_open_web_setup, 1)
        cweb_l.addLayout(web_btn_row)
        pk_l.addWidget(self.card_web_overlay)

        self._reset_armed: bool = False
        self._reset_arm_timer = QTimer(self)
        self._reset_arm_timer.setSingleShot(True)
        self._reset_arm_timer.timeout.connect(self._disarm_reset_layout)

        self.card_layout, clay_l = make_card(t("settings.card.layout"))
        self.btn_reset_layout = QPushButton(t("settings.layout.reset_btn"))
        self.btn_reset_layout.setCursor(Qt.PointingHandCursor)
        self.btn_reset_layout.setToolTip(t("settings.layout.reset_tooltip"))
        self._disarm_reset_layout()
        self.btn_reset_layout.clicked.connect(self._on_reset_layout)
        clay_l.addWidget(self.btn_reset_layout)
        self.lay_hint = QLabel(t("settings.layout.reset_hint"))
        self.lay_hint.setProperty("class", "hint")
        clay_l.addWidget(self.lay_hint)
        pk_l.addWidget(self.card_layout)
        pk_l.addStretch(1)
        self.left_stack.addWidget(page_keys)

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


class DemoRemotePanel(QWidget):
    def __init__(self, overlay: "TruePovOverlay", parent: QWidget | None = None):
        super().__init__(parent)
        self.overlay = overlay
        self._last_info_text: str | None = None
        self._last_info_kind: str | None = None
        self._feedback_key = ""
        self._feedback_text = ""
        self._feedback_until = 0.0

        init_lead = _normalize_round_lead(
            self.overlay.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT)
        )
        self._round_lead_auto = init_lead == PLAYER_LOCK_ROUND_LEAD_AUTO
        self._last_manual_round_lead = (
            PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC if self._round_lead_auto else int(init_lead)
        )

        self.setObjectName("remoteRoot")
        self._base_qss = """
            QWidget#remoteRoot QPushButton[class="navBtn"] {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                padding: 5px 8px; color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 11.5px; font-weight: 600;
            }
            QWidget#remoteRoot QPushButton[class="navBtn"]:hover { background: #232832; border-color: #487bb0; color: #f2f6fb; }
            QWidget#remoteRoot QPushButton[class="navBtn"]:disabled { background: #16181c; color: #525965; border-color: #22262e; }
            """
        self.setStyleSheet(self._base_qss.replace('"Segoe UI", sans-serif', ui_font_css()))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(7)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        self.hdr = QLabel(t("remote.pane"))
        self.hdr.setProperty("class", "paneHdr")
        self.hdr.setFixedHeight(22)
        self.hdr.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hdr_row.addWidget(self.hdr)
        hdr_row.addStretch(1)
        self.info_lbl = QLabel("")
        self.info_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.info_lbl.setFixedHeight(20)
        hdr_row.addWidget(self.info_lbl)
        root.addLayout(hdr_row)

        # Card 1: Navigation
        self.card_nav, cnav_l = _make_settings_card(t("remote.card.navigation"))
        nav_grid = QGridLayout()
        nav_grid.setContentsMargins(0, 0, 0, 0)
        nav_grid.setHorizontalSpacing(6)
        nav_grid.setVerticalSpacing(5)

        self.btn_prev_round = QPushButton(t("remote.prev_round"))
        self.btn_prev_round.setProperty("class", "navBtn")
        self.btn_prev_round.setCursor(Qt.PointingHandCursor)
        self.btn_prev_round.clicked.connect(lambda: self._on_remote_round(-1))

        self.btn_next_round = QPushButton(t("remote.next_round"))
        self.btn_next_round.setProperty("class", "navBtn")
        self.btn_next_round.setCursor(Qt.PointingHandCursor)
        self.btn_next_round.clicked.connect(lambda: self._on_remote_round(1))

        self.btn_prev_kill = QPushButton(t("remote.prev_kill"))
        self.btn_prev_kill.setProperty("class", "navBtn")
        self.btn_prev_kill.setCursor(Qt.PointingHandCursor)
        self.btn_prev_kill.setToolTip(t("remote.prev_kill_tooltip"))
        self.btn_prev_kill.clicked.connect(lambda: self._on_remote_kill(-1))

        self.btn_next_kill = QPushButton(t("remote.next_kill"))
        self.btn_next_kill.setProperty("class", "navBtn")
        self.btn_next_kill.setCursor(Qt.PointingHandCursor)
        self.btn_next_kill.setToolTip(t("remote.next_kill_tooltip"))
        self.btn_next_kill.clicked.connect(lambda: self._on_remote_kill(1))

        self.btn_prev_death = QPushButton(t("remote.prev_death"))
        self.btn_prev_death.setProperty("class", "navBtn")
        self.btn_prev_death.setCursor(Qt.PointingHandCursor)
        self.btn_prev_death.setToolTip(t("remote.prev_death_tooltip"))
        self.btn_prev_death.clicked.connect(lambda: self._on_remote_death(-1))

        self.btn_next_death = QPushButton(t("remote.next_death"))
        self.btn_next_death.setProperty("class", "navBtn")
        self.btn_next_death.setCursor(Qt.PointingHandCursor)
        self.btn_next_death.setToolTip(t("remote.next_death_tooltip"))
        self.btn_next_death.clicked.connect(lambda: self._on_remote_death(1))

        nav_grid.addWidget(self.btn_prev_round, 0, 0)
        nav_grid.addWidget(self.btn_next_round, 0, 1)
        nav_grid.addWidget(self.btn_prev_kill, 1, 0)
        nav_grid.addWidget(self.btn_next_kill, 1, 1)
        nav_grid.addWidget(self.btn_prev_death, 2, 0)
        nav_grid.addWidget(self.btn_next_death, 2, 1)
        cnav_l.addLayout(nav_grid)

        sep_nav = QWidget()
        sep_nav.setFixedHeight(1)
        sep_nav.setStyleSheet("background-color: #252b34;")
        cnav_l.addWidget(sep_nav)

        self.chk_halftime_skip = _DarkCheckBox(t("remote.skip_halftime"))
        self.chk_halftime_skip.setToolTip(t("remote.skip_halftime_tooltip"))
        self.chk_halftime_skip.setChecked(bool(self.overlay.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT)))
        self.chk_halftime_skip.toggled.connect(self._on_player_lock_changed)
        cnav_l.addWidget(self.chk_halftime_skip)
        root.addWidget(self.card_nav)

        # Card 2: Jump Point (uniform Round / Kill / Death lead sliders)
        self.card_jump_point, cjp_l = _make_settings_card(t("remote.card.jump_point"))

        round_lead_row = QHBoxLayout()
        round_lead_row.setSpacing(8)
        self.lbl_round_lead = QLabel(t("remote.round_lead"))
        self.sld_round_lead = QSlider(Qt.Horizontal)
        self.sld_round_lead.setRange(PLAYER_LOCK_ROUND_LEAD_MIN, PLAYER_LOCK_ROUND_LEAD_MAX)
        self.sld_round_lead.setValue(self._last_manual_round_lead)
        self.sld_round_lead.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_round_lead)
        _install_unfocused_wheel_guard(self.sld_round_lead)
        self.sld_round_lead.sliderPressed.connect(self._on_round_lead_pressed)
        self.sld_round_lead.valueChanged.connect(self._on_round_lead_slider)
        self.btn_round_lead_auto = QPushButton("")
        self.btn_round_lead_auto.setProperty("class", "segBtn")
        self.btn_round_lead_auto.setFixedHeight(22)
        self.btn_round_lead_auto.setStyleSheet(
            "QPushButton[class=\"segBtn\"] { padding: 0px 4px; font-size: 11px; font-weight: 600; }"
        )
        self.btn_round_lead_auto.setCursor(Qt.PointingHandCursor)
        self.btn_round_lead_auto.clicked.connect(self._toggle_round_lead_auto)
        self.lbl_round_lead_val = self.btn_round_lead_auto
        round_lead_row.addWidget(self.lbl_round_lead)
        round_lead_row.addWidget(self.sld_round_lead, 1)
        round_lead_row.addWidget(self.btn_round_lead_auto)
        cjp_l.addLayout(round_lead_row)

        kill_lead_row = QHBoxLayout()
        kill_lead_row.setSpacing(8)
        self.lbl_kill_lead = QLabel(t("remote.kill_lead"))
        init_kill_lead = max(
            PLAYER_LOCK_KILL_LEAD_MIN,
            min(
                PLAYER_LOCK_KILL_LEAD_MAX,
                int(self.overlay.cfg.get("player_lock_kill_lead", PLAYER_LOCK_KILL_LEAD_DEFAULT)),
            ),
        )
        self.sld_kill_lead = QSlider(Qt.Horizontal)
        self.sld_kill_lead.setRange(PLAYER_LOCK_KILL_LEAD_MIN, PLAYER_LOCK_KILL_LEAD_MAX)
        self.sld_kill_lead.setValue(init_kill_lead)
        self.sld_kill_lead.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_kill_lead)
        _install_unfocused_wheel_guard(self.sld_kill_lead)
        self.sld_kill_lead.valueChanged.connect(self._on_player_lock_changed)
        self.lbl_kill_lead_val = QLabel("")
        self.lbl_kill_lead_val.setProperty("class", "valLbl")
        self.lbl_kill_lead_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        kill_lead_row.addWidget(self.lbl_kill_lead)
        kill_lead_row.addWidget(self.sld_kill_lead, 1)
        kill_lead_row.addWidget(self.lbl_kill_lead_val)
        cjp_l.addLayout(kill_lead_row)

        death_lead_row = QHBoxLayout()
        death_lead_row.setSpacing(8)
        self.lbl_death_lead = QLabel(t("remote.death_lead"))
        init_death_lead = max(
            PLAYER_LOCK_DEATH_LEAD_MIN,
            min(
                PLAYER_LOCK_DEATH_LEAD_MAX,
                int(self.overlay.cfg.get("player_lock_death_lead", PLAYER_LOCK_DEATH_LEAD_DEFAULT)),
            ),
        )
        self.sld_death_lead = QSlider(Qt.Horizontal)
        self.sld_death_lead.setRange(PLAYER_LOCK_DEATH_LEAD_MIN, PLAYER_LOCK_DEATH_LEAD_MAX)
        self.sld_death_lead.setValue(init_death_lead)
        self.sld_death_lead.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_death_lead)
        _install_unfocused_wheel_guard(self.sld_death_lead)
        self.sld_death_lead.valueChanged.connect(self._on_player_lock_changed)
        self.lbl_death_lead_val = QLabel("")
        self.lbl_death_lead_val.setProperty("class", "valLbl")
        self.lbl_death_lead_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        death_lead_row.addWidget(self.lbl_death_lead)
        death_lead_row.addWidget(self.sld_death_lead, 1)
        death_lead_row.addWidget(self.lbl_death_lead_val)
        cjp_l.addLayout(death_lead_row)
        root.addWidget(self.card_jump_point)

        # Card 3: Player Lock & Auto-Skip Rules
        card_lock, clk_l = _make_settings_card()
        self.chk_player_lock = _ToggleSwitch(t("remote.player_lock"))
        self.chk_player_lock.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_player_lock)

        self.cmb_lock_player = _StyledComboBox()
        self.cmb_lock_player.currentIndexChanged.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.cmb_lock_player)

        sep_rules = QWidget()
        sep_rules.setFixedHeight(1)
        sep_rules.setStyleSheet("background-color: #252b34;")
        clk_l.addWidget(sep_rules)

        death_delay_row = QHBoxLayout()
        death_delay_row.setSpacing(8)
        self.lbl_lock_delay = QLabel(t("remote.death_wait"))
        self.lbl_lock_delay.setMinimumWidth(68)
        self.lbl_lock_delay.setToolTip(t("remote.death_wait_tooltip"))
        init_delay = max(
            PLAYER_LOCK_DEATH_DELAY_MIN,
            min(
                PLAYER_LOCK_DEATH_DELAY_MAX,
                int(self.overlay.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)),
            ),
        )
        self.sld_lock_delay = QSlider(Qt.Horizontal)
        self.sld_lock_delay.setRange(PLAYER_LOCK_DEATH_DELAY_MIN, PLAYER_LOCK_DEATH_DELAY_MAX)
        self.sld_lock_delay.setValue(init_delay)
        self.sld_lock_delay.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_lock_delay)
        _install_unfocused_wheel_guard(self.sld_lock_delay)
        self.sld_lock_delay.setToolTip(t("remote.death_wait_tooltip"))
        self.sld_lock_delay.valueChanged.connect(self._on_player_lock_changed)
        self.lbl_lock_delay_val = QLabel("")
        self.lbl_lock_delay_val.setProperty("class", "valLbl")
        self.lbl_lock_delay_val.setMinimumWidth(52)
        self.lbl_lock_delay_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        death_delay_row.addWidget(self.lbl_lock_delay)
        death_delay_row.addWidget(self.sld_lock_delay, 1)
        death_delay_row.addWidget(self.lbl_lock_delay_val)
        clk_l.addLayout(death_delay_row)

        self.chk_save_skip = _DarkCheckBox(t("remote.skip_own_save"))
        self.chk_save_skip.setToolTip(t("remote.skip_own_save_tooltip"))
        self.chk_save_skip.setChecked(bool(self.overlay.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT)))
        self.chk_save_skip.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_save_skip)

        self.chk_enemy_save_skip = _DarkCheckBox(t("remote.skip_enemy_save"))
        self.chk_enemy_save_skip.setToolTip(t("remote.skip_enemy_save_tooltip"))
        self.chk_enemy_save_skip.setChecked(
            bool(self.overlay.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT))
        )
        self.chk_enemy_save_skip.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_enemy_save_skip)
        root.addWidget(card_lock)
        root.addStretch(1)

        self.setMinimumWidth(296)
        self._sync_jump_label_widths()
        self._refresh_round_lead_ui()
        self._refresh_kill_death_lead_ui()
        self._refresh_death_delay_label()
        self.populate_players(self.overlay.players)

    def _sync_jump_label_widths(self):
        fm = QFontMetrics(self.lbl_round_lead.font())
        max_w = max(
            44,
            max(
                fm.horizontalAdvance(self.lbl_round_lead.text()),
                fm.horizontalAdvance(self.lbl_kill_lead.text()),
                fm.horizontalAdvance(self.lbl_death_lead.text()),
            )
            + 8,
        )
        for lbl in (self.lbl_round_lead, self.lbl_kill_lead, self.lbl_death_lead):
            lbl.setFixedWidth(max_w)

        val_font = QFont(self.lbl_round_lead.font())
        val_font.setPixelSize(11)
        val_font.setWeight(QFont.DemiBold)
        vfm = QFontMetrics(val_font)
        suf = t("unit.sec_suffix")
        val_samples = (
            t("remote.auto"),
            t("remote.round_lead_instant"),
            t("remote.round_lead_no_skip"),
            f"{PLAYER_LOCK_ROUND_LEAD_MAX}{suf}",
        )
        max_val_w = max(48, max(vfm.horizontalAdvance(s) for s in val_samples) + 16)
        for vlbl in (self.btn_round_lead_auto, self.lbl_kill_lead_val, self.lbl_death_lead_val):
            vlbl.setFixedWidth(max_val_w)

    def retranslate_ui(self):
        self.setStyleSheet(self._base_qss.replace('"Segoe UI", sans-serif', ui_font_css()))
        self.hdr.setText(t("remote.pane"))
        if getattr(self.card_nav, "title_label", None) is not None:
            self.card_nav.title_label.setText(t("remote.card.navigation"))
        if getattr(self.card_jump_point, "title_label", None) is not None:
            self.card_jump_point.title_label.setText(t("remote.card.jump_point"))
        self.btn_prev_round.setText(t("remote.prev_round"))
        self.btn_next_round.setText(t("remote.next_round"))
        self.btn_prev_kill.setText(t("remote.prev_kill"))
        self.btn_next_kill.setText(t("remote.next_kill"))
        self.btn_prev_death.setText(t("remote.prev_death"))
        self.btn_next_death.setText(t("remote.next_death"))
        self.lbl_round_lead.setText(t("remote.round_lead"))
        self.lbl_kill_lead.setText(t("remote.kill_lead"))
        self.lbl_death_lead.setText(t("remote.death_lead"))
        self.chk_halftime_skip.setText(t("remote.skip_halftime"))
        self.chk_halftime_skip.setToolTip(t("remote.skip_halftime_tooltip"))
        self.chk_player_lock.setText(t("remote.player_lock"))
        self.lbl_lock_delay.setText(t("remote.death_wait"))
        self.lbl_lock_delay.setToolTip(t("remote.death_wait_tooltip"))
        self.sld_lock_delay.setToolTip(t("remote.death_wait_tooltip"))
        self.chk_save_skip.setText(t("remote.skip_own_save"))
        self.chk_save_skip.setToolTip(t("remote.skip_own_save_tooltip"))
        self.chk_enemy_save_skip.setText(t("remote.skip_enemy_save"))
        self.chk_enemy_save_skip.setToolTip(t("remote.skip_enemy_save_tooltip"))
        if not self.overlay.players and self.cmb_lock_player.count() == 1 and not self.cmb_lock_player.itemData(0):
            msg = (
                t("remote.no_demo_loaded")
                if getattr(self.overlay, "_is_preview", False)
                else t("remote.no_players_found")
            )
            self.cmb_lock_player.setItemText(0, msg)
        if self._feedback_key and time.monotonic() < self._feedback_until:
            self._feedback_text = t(self._feedback_key)
        self._last_info_text = None
        self._sync_jump_label_widths()
        self._refresh_round_lead_ui()
        self._refresh_kill_death_lead_ui()
        self._refresh_death_delay_label()
        self._update_buttons()
        self.refresh_info()

    def _current_round_lead_value(self) -> str | int:
        return PLAYER_LOCK_ROUND_LEAD_AUTO if self._round_lead_auto else int(self.sld_round_lead.value())

    def _refresh_round_lead_ui(self):
        active_val = "true" if self._round_lead_auto else "false"
        if self.btn_round_lead_auto.property("active") != active_val:
            self.btn_round_lead_auto.setProperty("active", active_val)
            self.btn_round_lead_auto.style().unpolish(self.btn_round_lead_auto)
            self.btn_round_lead_auto.style().polish(self.btn_round_lead_auto)
        if self.sld_round_lead.property("muted") != active_val:
            self.sld_round_lead.setProperty("muted", active_val)
            self.sld_round_lead.style().unpolish(self.sld_round_lead)
            self.sld_round_lead.style().polish(self.sld_round_lead)

        if self._round_lead_auto:
            self.btn_round_lead_auto.setText(t("remote.auto"))
            r_tip = t("remote.round_start_tooltip")
            btn_tip = t("remote.round_toggle_manual_tooltip")
        else:
            sec = int(self.sld_round_lead.value())
            if sec == 0:
                self.btn_round_lead_auto.setText(t("remote.round_lead_instant"))
                r_tip = t("remote.round_lead_instant_hint")
            elif sec == PLAYER_LOCK_ROUND_LEAD_MAX:
                self.btn_round_lead_auto.setText(t("remote.round_lead_no_skip"))
                r_tip = t("remote.round_lead_no_skip_hint")
            else:
                self.btn_round_lead_auto.setText(f"{sec}{t('unit.sec_suffix')}")
                r_tip = t("remote.round_lead_sec_hint", sec=sec)
            btn_tip = t("remote.round_toggle_auto_tooltip")
        self.lbl_round_lead.setToolTip(r_tip)
        self.sld_round_lead.setToolTip(r_tip)
        self.btn_round_lead_auto.setToolTip(btn_tip)

    def _refresh_kill_death_lead_ui(self):
        k_sec = int(self.sld_kill_lead.value())
        d_sec = int(self.sld_death_lead.value())
        suf = t("unit.sec_suffix")
        self.lbl_kill_lead_val.setText(f"{k_sec}{suf}")
        self.lbl_death_lead_val.setText(f"{d_sec}{suf}")
        k_tip = t("remote.kill_lead_tooltip", sec=k_sec)
        d_tip = t("remote.death_lead_tooltip", sec=d_sec)
        self.lbl_kill_lead.setToolTip(k_tip)
        self.sld_kill_lead.setToolTip(k_tip)
        self.lbl_kill_lead_val.setToolTip(k_tip)
        self.lbl_death_lead.setToolTip(d_tip)
        self.sld_death_lead.setToolTip(d_tip)
        self.lbl_death_lead_val.setToolTip(d_tip)

    def _refresh_death_delay_label(self):
        sec = int(self.sld_lock_delay.value())
        self.lbl_lock_delay_val.setText(
            t("remote.round_lead_instant") if sec == 0 else f"{sec}{t('unit.sec_suffix')}"
        )

    def _toggle_round_lead_auto(self):
        self._round_lead_auto = not self._round_lead_auto
        if not self._round_lead_auto:
            self.sld_round_lead.blockSignals(True)
            self.sld_round_lead.setValue(self._last_manual_round_lead)
            self.sld_round_lead.blockSignals(False)
        self._on_player_lock_changed()

    def _on_round_lead_pressed(self):
        if self._round_lead_auto:
            self._round_lead_auto = False
            self._on_player_lock_changed()

    def _on_round_lead_slider(self, val: int):
        self._last_manual_round_lead = int(val)
        self._round_lead_auto = False
        self._on_player_lock_changed()

    def populate_players(self, players: list[dict]):
        prev_sid = str(self.cmb_lock_player.currentData() or "")
        self.cmb_lock_player.blockSignals(True)
        self.chk_player_lock.blockSignals(True)
        self.cmb_lock_player.clear()

        if not players:
            msg = (
                t("remote.no_demo_loaded")
                if getattr(self.overlay, "_is_preview", False)
                else t("remote.no_players_found")
            )
            self.cmb_lock_player.addItem(msg, "")
            self.cmb_lock_player.setEnabled(False)
            self.chk_player_lock.setChecked(False)
            self.chk_player_lock.setEnabled(False)
        else:
            ordered = sorted(players, key=lambda p: str(p.get("name", "")).lower())
            for p in ordered:
                self.cmb_lock_player.addItem(str(p.get("name", "Player")), str(p.get("steamid", "")))
            idx = self.cmb_lock_player.findData(prev_sid) if prev_sid else -1
            if idx >= 0:
                self.cmb_lock_player.setCurrentIndex(idx)
            else:
                self.chk_player_lock.setChecked(False)
                pov_pl = next((p for p in ordered if p.get("idx") == self.overlay.pov_idx), None)
                if pov_pl is not None:
                    pov_idx = self.cmb_lock_player.findData(str(pov_pl.get("steamid", "")))
                    if pov_idx >= 0:
                        self.cmb_lock_player.setCurrentIndex(pov_idx)
            self.cmb_lock_player.setEnabled(True)
            self.chk_player_lock.setEnabled(True)

        self.cmb_lock_player.blockSignals(False)
        self.chk_player_lock.blockSignals(False)
        self._sync_player_lock()

    def _sync_player_lock(self):
        enabled = self.chk_player_lock.isChecked()
        sid = str(self.cmb_lock_player.currentData() or "")
        if enabled and not sid:
            self.chk_player_lock.blockSignals(True)
            self.chk_player_lock.setChecked(False)
            self.chk_player_lock.blockSignals(False)
            enabled = False
        delay_sec = int(self.sld_lock_delay.value())
        round_lead = _normalize_round_lead(self._current_round_lead_value())
        kill_lead = int(self.sld_kill_lead.value())
        death_lead = int(self.sld_death_lead.value())
        save_skip = bool(self.chk_save_skip.isChecked())
        enemy_save_skip = bool(self.chk_enemy_save_skip.isChecked())
        halftime_skip = bool(self.chk_halftime_skip.isChecked())
        self.overlay.set_player_lock(
            enabled and bool(sid),
            sid,
            float(delay_sec),
            round_lead,
            save_skip=save_skip,
            enemy_save_skip=enemy_save_skip,
            halftime_skip=halftime_skip,
            kill_lead=kill_lead,
            death_lead=death_lead,
        )
        self._refresh_round_lead_ui()
        self._refresh_kill_death_lead_ui()
        self._refresh_death_delay_label()
        self._update_buttons()
        self.refresh_info()
        if hasattr(self.overlay, "settings_win"):
            self.overlay.settings_win.refresh_voice_ui()

    def _on_player_lock_changed(self):
        changed = False
        clamped_delay = max(
            PLAYER_LOCK_DEATH_DELAY_MIN,
            min(PLAYER_LOCK_DEATH_DELAY_MAX, int(self.sld_lock_delay.value())),
        )
        if int(self.overlay.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)) != clamped_delay:
            self.overlay.cfg["player_lock_delay"] = clamped_delay
            changed = True
        norm_lead = _normalize_round_lead(self._current_round_lead_value())
        if self.overlay.cfg.get("player_lock_round_lead") != norm_lead:
            self.overlay.cfg["player_lock_round_lead"] = norm_lead
            changed = True
        clamped_kill_lead = max(
            PLAYER_LOCK_KILL_LEAD_MIN,
            min(PLAYER_LOCK_KILL_LEAD_MAX, int(self.sld_kill_lead.value())),
        )
        if int(self.overlay.cfg.get("player_lock_kill_lead", PLAYER_LOCK_KILL_LEAD_DEFAULT)) != clamped_kill_lead:
            self.overlay.cfg["player_lock_kill_lead"] = clamped_kill_lead
            changed = True
        clamped_death_lead = max(
            PLAYER_LOCK_DEATH_LEAD_MIN,
            min(PLAYER_LOCK_DEATH_LEAD_MAX, int(self.sld_death_lead.value())),
        )
        if int(self.overlay.cfg.get("player_lock_death_lead", PLAYER_LOCK_DEATH_LEAD_DEFAULT)) != clamped_death_lead:
            self.overlay.cfg["player_lock_death_lead"] = clamped_death_lead
            changed = True
        save_skip_val = bool(self.chk_save_skip.isChecked())
        if bool(self.overlay.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT)) != save_skip_val:
            self.overlay.cfg["player_lock_save_skip"] = save_skip_val
            changed = True
        enemy_save_val = bool(self.chk_enemy_save_skip.isChecked())
        if bool(self.overlay.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT)) != enemy_save_val:
            self.overlay.cfg["player_lock_enemy_save_skip"] = enemy_save_val
            changed = True
        halftime_val = bool(self.chk_halftime_skip.isChecked())
        if bool(self.overlay.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT)) != halftime_val:
            self.overlay.cfg["halftime_skip"] = halftime_val
            changed = True
        if changed:
            self.overlay._save_cfg_debounced()
        self._feedback_text = ""
        self._feedback_until = 0.0
        self._sync_player_lock()

    def _update_buttons(self):
        with self.overlay.sync_state.lock:
            netcon_ok = bool(self.overlay.sync_state.netcon_connected)
        self._last_netcon_ok = netcon_ok
        has_rounds = bool(self.overlay.rounds)
        rounds_ok = has_rounds and netcon_ok
        self.btn_prev_round.setEnabled(rounds_ok)
        self.btn_next_round.setEnabled(rounds_ok)
        self.btn_prev_round.setToolTip(
            t("remote.prev_round_tooltip")
            if rounds_ok
            else (t("remote.connect_to_jump") if has_rounds else t("remote.no_rounds_loaded"))
        )
        self.btn_next_round.setToolTip(
            t("remote.next_round_tooltip")
            if rounds_ok
            else (t("remote.connect_to_jump") if has_rounds else t("remote.no_rounds_loaded"))
        )
        lock_active = bool(self.chk_player_lock.isChecked() and self.cmb_lock_player.currentData())
        has_kills = lock_active and self.overlay.locked_kill_count() > 0
        kills_ok = has_kills and netcon_ok
        self.btn_prev_kill.setEnabled(kills_ok)
        self.btn_next_kill.setEnabled(kills_ok)
        if not lock_active:
            k_tip_prev = k_tip_next = t("remote.enable_lock_for_kills")
        elif not has_kills:
            k_tip_prev = k_tip_next = t("remote.no_kills_for_player")
        elif not netcon_ok:
            k_tip_prev = k_tip_next = t("remote.connect_to_jump")
        else:
            k_tip_prev = t("remote.prev_kill_tooltip")
            k_tip_next = t("remote.next_kill_tooltip")
        self.btn_prev_kill.setToolTip(k_tip_prev)
        self.btn_next_kill.setToolTip(k_tip_next)
        has_deaths = lock_active and self.overlay.locked_death_count() > 0
        deaths_ok = has_deaths and netcon_ok
        self.btn_prev_death.setEnabled(deaths_ok)
        self.btn_next_death.setEnabled(deaths_ok)
        if not lock_active:
            d_tip_prev = d_tip_next = t("remote.enable_lock_for_deaths")
        elif not has_deaths:
            d_tip_prev = d_tip_next = t("remote.no_deaths_for_player")
        elif not netcon_ok:
            d_tip_prev = d_tip_next = t("remote.connect_to_jump")
        else:
            d_tip_prev = t("remote.prev_death_tooltip")
            d_tip_next = t("remote.next_death_tooltip")
        self.btn_prev_death.setToolTip(d_tip_prev)
        self.btn_next_death.setToolTip(d_tip_next)
        for w in (
            self.lbl_lock_delay,
            self.sld_lock_delay,
            self.lbl_lock_delay_val,
            self.chk_save_skip,
            self.chk_enemy_save_skip,
        ):
            w.setEnabled(lock_active)

    def clear_feedback(self):
        self._feedback_key = ""
        self._feedback_text = ""
        self._feedback_until = 0.0

    def _set_feedback(self, text: str, duration: float = 1.8, *, key: str = ""):
        self._feedback_key = key
        self._feedback_text = text
        self._feedback_until = time.monotonic() + duration
        self.refresh_info()

    def _set_feedback_key(self, key: str, duration: float = 1.8):
        self._set_feedback(t(key), duration=duration, key=key)

    def refresh_info(self):
        with self.overlay.sync_state.lock:
            netcon_ok = bool(self.overlay.sync_state.netcon_connected)
        if getattr(self, "_last_netcon_ok", None) != netcon_ok:
            self._update_buttons()
        now = time.monotonic()
        if self._feedback_text and now < self._feedback_until:
            text = self._feedback_text
            kind = "feedback"
        else:
            self._feedback_key = ""
            self._feedback_text = ""
            self._feedback_until = 0.0
            parts: list[str] = []
            round_info = self.overlay.current_round_info()
            if round_info is not None:
                parts.append(t("remote.round_counter", cur=round_info[0], total=round_info[1]))
            kill_info = self.overlay.current_locked_kill_info()
            if kill_info is not None:
                parts.append(t("remote.kill_counter", cur=kill_info[0], total=kill_info[1]))
            death_info = self.overlay.current_locked_death_info()
            if death_info is not None:
                parts.append(t("remote.death_counter", cur=death_info[0], total=death_info[1]))
            if parts:
                text = " · ".join(parts)
                kind = "live"
            elif getattr(self.overlay, "_is_preview", False):
                text = ""
                kind = "hidden"
            else:
                text = t("remote.ready")
                kind = "idle"
        if text != self._last_info_text or kind != self._last_info_kind:
            self._last_info_text = text
            self._last_info_kind = kind
            self.info_lbl.setVisible(kind != "hidden")
            self.info_lbl.setText(text)
            if kind == "feedback":
                self.info_lbl.setStyleSheet(
                    "background: rgba(240, 179, 106, 0.14); border: none; border-radius: 9px; "
                    "padding: 1px 8px; color: #f0b36a; font-size: 10.5px; font-weight: 600;"
                )
            elif kind == "live":
                self.info_lbl.setStyleSheet(
                    "background: rgba(72, 123, 176, 0.22); border: none; border-radius: 9px; "
                    "padding: 1px 8px; color: #b8d2ef; font-size: 10.5px; font-weight: 600;"
                )
            elif kind == "idle":
                self.info_lbl.setStyleSheet(
                    "background: rgba(255, 255, 255, 0.04); border: none; border-radius: 9px; "
                    "padding: 1px 8px; color: #8c96a6; font-size: 10.5px; font-weight: 500;"
                )

    def refresh_state(self):
        lock_sid = str(getattr(self.overlay, "_lock_target_sid", "") or "")
        if lock_sid:
            p_idx = self.cmb_lock_player.findData(lock_sid)
            if p_idx >= 0 and self.cmb_lock_player.currentIndex() != p_idx:
                self.cmb_lock_player.blockSignals(True)
                self.cmb_lock_player.setCurrentIndex(p_idx)
                self.cmb_lock_player.blockSignals(False)
        lock_on = bool(getattr(self.overlay, "_lock_enabled", False) and lock_sid)
        if self.chk_player_lock.isChecked() != lock_on:
            self.chk_player_lock.blockSignals(True)
            self.chk_player_lock.setChecked(lock_on)
            self.chk_player_lock.blockSignals(False)

        delay_sec = max(
            PLAYER_LOCK_DEATH_DELAY_MIN,
            min(
                PLAYER_LOCK_DEATH_DELAY_MAX,
                int(self.overlay.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)),
            ),
        )
        if self.sld_lock_delay.value() != delay_sec:
            self.sld_lock_delay.blockSignals(True)
            self.sld_lock_delay.setValue(delay_sec)
            self.sld_lock_delay.blockSignals(False)
        self._refresh_death_delay_label()

        round_lead = _normalize_round_lead(
            self.overlay.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT)
        )
        self._round_lead_auto = round_lead == PLAYER_LOCK_ROUND_LEAD_AUTO
        if not self._round_lead_auto:
            self._last_manual_round_lead = int(round_lead)
            if self.sld_round_lead.value() != self._last_manual_round_lead:
                self.sld_round_lead.blockSignals(True)
                self.sld_round_lead.setValue(self._last_manual_round_lead)
                self.sld_round_lead.blockSignals(False)
        self._refresh_round_lead_ui()

        kill_lead = max(
            PLAYER_LOCK_KILL_LEAD_MIN,
            min(
                PLAYER_LOCK_KILL_LEAD_MAX,
                int(self.overlay.cfg.get("player_lock_kill_lead", PLAYER_LOCK_KILL_LEAD_DEFAULT)),
            ),
        )
        if self.sld_kill_lead.value() != kill_lead:
            self.sld_kill_lead.blockSignals(True)
            self.sld_kill_lead.setValue(kill_lead)
            self.sld_kill_lead.blockSignals(False)
        death_lead = max(
            PLAYER_LOCK_DEATH_LEAD_MIN,
            min(
                PLAYER_LOCK_DEATH_LEAD_MAX,
                int(self.overlay.cfg.get("player_lock_death_lead", PLAYER_LOCK_DEATH_LEAD_DEFAULT)),
            ),
        )
        if self.sld_death_lead.value() != death_lead:
            self.sld_death_lead.blockSignals(True)
            self.sld_death_lead.setValue(death_lead)
            self.sld_death_lead.blockSignals(False)
        self._refresh_kill_death_lead_ui()

        save_skip = bool(self.overlay.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT))
        if self.chk_save_skip.isChecked() != save_skip:
            self.chk_save_skip.blockSignals(True)
            self.chk_save_skip.setChecked(save_skip)
            self.chk_save_skip.blockSignals(False)
        enemy_save = bool(
            self.overlay.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT)
        )
        if self.chk_enemy_save_skip.isChecked() != enemy_save:
            self.chk_enemy_save_skip.blockSignals(True)
            self.chk_enemy_save_skip.setChecked(enemy_save)
            self.chk_enemy_save_skip.blockSignals(False)
        halftime_skip = bool(self.overlay.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT))
        if self.chk_halftime_skip.isChecked() != halftime_skip:
            self.chk_halftime_skip.blockSignals(True)
            self.chk_halftime_skip.setChecked(halftime_skip)
            self.chk_halftime_skip.blockSignals(False)

        self._update_buttons()
        self.refresh_info()

    def _on_remote_round(self, delta: int):
        res = self.overlay.jump_locked_round(delta)
        if res is not None:
            self.clear_feedback()
            self.refresh_info()
        else:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                self._set_feedback_key("remote.feedback.not_connected")
            elif st == "at_first":
                self._set_feedback_key("remote.feedback.at_first")
            elif st == "at_last":
                self._set_feedback_key("remote.feedback.at_last")
            else:
                self._set_feedback_key("remote.feedback.no_rounds")

    def _on_remote_kill(self, delta: int):
        res = self.overlay.jump_locked_kill(delta)
        if res is not None:
            self.clear_feedback()
            self.refresh_info()
        else:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                self._set_feedback_key("remote.feedback.not_connected")
            else:
                self._set_feedback_key("remote.feedback.no_next_kill" if delta > 0 else "remote.feedback.no_prev_kill")

    def _on_remote_death(self, delta: int):
        res = self.overlay.jump_locked_death(delta)
        if res is not None:
            self.clear_feedback()
            self.refresh_info()
        else:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                self._set_feedback_key("remote.feedback.not_connected")
            else:
                self._set_feedback_key("remote.feedback.no_next_death" if delta > 0 else "remote.feedback.no_prev_death")


class VoicePanel(QWidget):
    def __init__(self, overlay: "TruePovOverlay", parent: QWidget | None = None):
        super().__init__(parent)
        self.overlay = overlay
        self._mixer_rows: dict[int, tuple[QLabel, QLabel, str, QPushButton, QPushButton]] = {}
        self._last_voice_ui_sig: tuple | None = None

        self.setObjectName("voiceRoot")
        self.setStyleSheet(
            """
            QScrollArea#voiceMixerScroll, QWidget#voiceMixerBody {
                background: transparent;
                border: none;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(7)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        self.hdr = QLabel(t("voice.pane"))
        self.hdr.setProperty("class", "paneHdr")
        self.hdr.setFixedHeight(22)
        self.hdr.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hdr_row.addWidget(self.hdr)
        hdr_row.addStretch(1)
        self.voice_status_lbl = QLabel("")
        self.voice_status_lbl.setFixedHeight(20)
        self.voice_status_lbl.setStyleSheet(
            "background: rgba(255, 255, 255, 0.04); border: none; border-radius: 9px; "
            "padding: 1px 8px; color: #9aa4b2; font-size: 10px; font-weight: 600;"
        )
        self.voice_status_lbl.setVisible(False)
        hdr_row.addWidget(self.voice_status_lbl)
        self.btn_voice_reset = QPushButton(t("voice.reset"))
        self.btn_voice_reset.setFixedHeight(20)
        self.btn_voice_reset.setToolTip(t("voice.reset_tooltip"))
        self.btn_voice_reset.setCursor(Qt.PointingHandCursor)
        self.btn_voice_reset.setStyleSheet(
            "QPushButton { background: #16191e; border: 1px solid #2e343f; border-radius: 4px; color: #b8c2d0; padding: 1px 8px; font-size: 10.5px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
            "QPushButton:disabled { background: #16181c; color: #4c535e; border-color: #22262e; }"
        )
        self.btn_voice_reset.clicked.connect(self.overlay.clear_voice_mixer)
        hdr_row.addWidget(self.btn_voice_reset)
        root.addLayout(hdr_row)

        self.card_comms, ccm_l = _make_settings_card(t("voice.card.comms"))
        voice_row = QHBoxLayout()
        voice_row.setSpacing(4)
        self._voice_mode_btns: dict[str, QPushButton] = {}
        for v_mode in ("off", "team", "all"):
            btn = QPushButton(t(f"voice.mode.{v_mode}"))
            btn.setProperty("class", "segBtn")
            btn.setToolTip(t(f"voice.mode.{v_mode}_tooltip"))
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, m=v_mode: self.overlay.set_voice_mode(m))
            self._voice_mode_btns[v_mode] = btn
            voice_row.addWidget(btn, 1)
        ccm_l.addLayout(voice_row)

        self.chk_voice_hud = _DarkCheckBox(t("voice.hud_toggle"))
        self.chk_voice_hud.setToolTip(t("voice.hud_tooltip"))
        self.chk_voice_hud.setChecked(bool(self.overlay.cfg.get("voice_hud_enabled", True)))
        self.chk_voice_hud.toggled.connect(lambda val: self.overlay.set_voice_hud_enabled(bool(val)))
        ccm_l.addWidget(self.chk_voice_hud)

        reaction_row = QHBoxLayout()
        reaction_row.setSpacing(4)
        self.chk_voice_reaction = _DarkCheckBox(t("voice.kill_reaction"))
        self.chk_voice_reaction.setToolTip(t("voice.kill_reaction_tooltip"))
        self.chk_voice_reaction.setChecked(bool(self.overlay.cfg.get("voice_enemy_reaction", False)))
        self.chk_voice_reaction.toggled.connect(lambda val: self.overlay.set_voice_enemy_reaction(bool(val)))
        reaction_row.addWidget(self.chk_voice_reaction, 1)

        step_css = (
            "QPushButton { background: #16191e; border: 1px solid #2e343f; border-radius: 4px; "
            "color: #dcdfe4; font-size: 12px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f4f7fb; }"
            "QPushButton:disabled { background: #16181c; color: #4c535e; border-color: #22262e; }"
        )
        self.btn_reaction_minus = QPushButton("−")
        self.btn_reaction_minus.setFixedSize(24, 24)
        self.btn_reaction_minus.setAutoRepeat(True)
        self.btn_reaction_minus.setCursor(Qt.PointingHandCursor)
        self.btn_reaction_minus.setToolTip(t("voice.kill_reaction_sec_tooltip"))
        self.btn_reaction_minus.setStyleSheet(step_css)
        self.btn_reaction_minus.clicked.connect(lambda: self._step_reaction_sec(-1))

        self.spn_voice_reaction_sec = QSpinBox()
        self.spn_voice_reaction_sec.setRange(VOICE_REACTION_SEC_MIN, VOICE_REACTION_SEC_MAX)
        self.spn_voice_reaction_sec.setSuffix(t("unit.sec_suffix"))
        self.spn_voice_reaction_sec.setButtonSymbols(QSpinBox.NoButtons)
        self.spn_voice_reaction_sec.setAlignment(Qt.AlignCenter)
        self.spn_voice_reaction_sec.setFixedSize(44, 24)
        self.spn_voice_reaction_sec.setKeyboardTracking(False)
        self.spn_voice_reaction_sec.setToolTip(t("voice.kill_reaction_sec_tooltip"))
        self.spn_voice_reaction_sec.setValue(
            int(self.overlay.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT))
        )
        _install_unfocused_wheel_guard(self.spn_voice_reaction_sec)
        self.spn_voice_reaction_sec.valueChanged.connect(self._on_voice_reaction_sec_changed)

        self.btn_reaction_plus = QPushButton("+")
        self.btn_reaction_plus.setFixedSize(24, 24)
        self.btn_reaction_plus.setAutoRepeat(True)
        self.btn_reaction_plus.setCursor(Qt.PointingHandCursor)
        self.btn_reaction_plus.setToolTip(t("voice.kill_reaction_sec_tooltip"))
        self.btn_reaction_plus.setStyleSheet(step_css)
        self.btn_reaction_plus.clicked.connect(lambda: self._step_reaction_sec(1))

        reaction_row.addWidget(self.btn_reaction_minus)
        reaction_row.addWidget(self.spn_voice_reaction_sec)
        reaction_row.addWidget(self.btn_reaction_plus)
        ccm_l.addLayout(reaction_row)
        root.addWidget(self.card_comms)

        self.card_mixer, cmx_l = _make_settings_card(t("voice.card.mixer"))
        cmx_l.setSpacing(4)
        self._col_hdr_w = QWidget()
        col_hdr_row = QHBoxLayout(self._col_hdr_w)
        col_hdr_row.setContentsMargins(2, 0, 4, 0)
        col_hdr_row.setSpacing(5)
        self.lbl_pl_col = QLabel(t("voice.col.player"))
        self.lbl_pl_col.setStyleSheet("color: #6b7380; font-size: 10px; font-weight: 600;")
        col_hdr_row.addWidget(self.lbl_pl_col, 1)
        self._col_ms_lbls: list[tuple[QLabel, str]] = []
        for ch_txt, ch_tkey in (("M", "voice.col.mute"), ("S", "voice.col.solo")):
            ch_lbl = QLabel(ch_txt)
            ch_lbl.setFixedWidth(22)
            ch_lbl.setAlignment(Qt.AlignCenter)
            ch_lbl.setToolTip(t(ch_tkey))
            ch_lbl.setStyleSheet("color: #6b7380; font-size: 10px; font-weight: 700;")
            self._col_ms_lbls.append((ch_lbl, ch_tkey))
            col_hdr_row.addWidget(ch_lbl)
        cmx_l.addWidget(self._col_hdr_w)

        self.voice_scroll = QScrollArea()
        self.voice_scroll.setObjectName("voiceMixerScroll")
        self.voice_scroll.setWidgetResizable(True)
        self.voice_scroll.setFrameShape(QFrame.NoFrame)
        self.voice_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.voice_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.voice_scroll.setMinimumHeight(276)
        self._mixer_body = QWidget()
        self._mixer_body.setObjectName("voiceMixerBody")
        self._mixer_layout = QVBoxLayout(self._mixer_body)
        self._mixer_layout.setContentsMargins(0, 1, 2, 1)
        self._mixer_layout.setSpacing(2)
        self.voice_scroll.setWidget(self._mixer_body)
        cmx_l.addWidget(self.voice_scroll, 1)
        root.addWidget(self.card_mixer, 1)

        self.setMinimumWidth(288)
        self.rebuild_voice_mixer(self.overlay.players)
        self.refresh_voice_ui()

    def retranslate_ui(self):
        self.hdr.setText(t("voice.pane"))
        self.btn_voice_reset.setText(t("voice.reset"))
        self.btn_voice_reset.setToolTip(t("voice.reset_tooltip"))
        if getattr(self.card_comms, "title_label", None) is not None:
            self.card_comms.title_label.setText(t("voice.card.comms"))
        for v_mode, btn in self._voice_mode_btns.items():
            btn.setText(t(f"voice.mode.{v_mode}"))
            btn.setToolTip(t(f"voice.mode.{v_mode}_tooltip"))
        self.chk_voice_hud.setText(t("voice.hud_toggle"))
        self.chk_voice_hud.setToolTip(t("voice.hud_tooltip"))
        self.chk_voice_reaction.setText(t("voice.kill_reaction"))
        self.chk_voice_reaction.setToolTip(t("voice.kill_reaction_tooltip"))
        sec_tip = t("voice.kill_reaction_sec_tooltip")
        self.btn_reaction_minus.setToolTip(sec_tip)
        self.btn_reaction_plus.setToolTip(sec_tip)
        self.spn_voice_reaction_sec.setSuffix(t("unit.sec_suffix"))
        self.spn_voice_reaction_sec.setToolTip(sec_tip)
        if getattr(self.card_mixer, "title_label", None) is not None:
            self.card_mixer.title_label.setText(t("voice.card.mixer"))
        self.lbl_pl_col.setText(t("voice.col.player"))
        for lbl, tkey in self._col_ms_lbls:
            lbl.setToolTip(t(tkey))
        self._last_voice_ui_sig = None
        self.rebuild_voice_mixer(self.overlay.players)
        self.refresh_voice_ui()

    def rebuild_voice_mixer(self, players: list[dict], team_overrides: dict[int, int] | None = None):
        while self._mixer_layout.count():
            item = self._mixer_layout.takeAt(0)
            w_item = item.widget()
            if w_item is not None:
                w_item.hide()
                w_item.setParent(None)
                w_item.deleteLater()
        self._mixer_rows.clear()
        self._last_voice_ui_sig = None
        self._mixer_team_sig = tuple(
            sorted(
                (int(p.get("idx", 0)), int((team_overrides or {}).get(int(p.get("idx", 0)), p.get("init_team", 0))))
                for p in players
            )
        )
        self._col_hdr_w.setVisible(bool(players))

        if not players:
            msg = (
                t("remote.no_demo_loaded")
                if getattr(self.overlay, "_is_preview", False)
                else t("remote.no_players_found")
            )
            empty_lbl = QLabel(msg)
            empty_lbl.setAlignment(Qt.AlignCenter)
            empty_lbl.setStyleSheet("color: #6b7380; font-size: 11px; padding: 36px 4px;")
            self._mixer_layout.addWidget(empty_lbl)
            self._mixer_layout.addStretch(1)
            return

        def _p_team(p: dict) -> int:
            pid = int(p.get("idx", 0))
            return int((team_overrides or {}).get(pid, p.get("init_team", 0)))

        ct_list = sorted((p for p in players if _p_team(p) == 3), key=lambda p: str(p.get("name", "")).lower())
        t_list = sorted((p for p in players if _p_team(p) == 2), key=lambda p: str(p.get("name", "")).lower())
        other_list = sorted((p for p in players if _p_team(p) not in (2, 3)), key=lambda p: str(p.get("name", "")).lower())
        groups = [
            (t("voice.group.ct"), "#7ab3ea", ct_list),
            (t("voice.group.t"), "#e3b859", t_list),
            (t("voice.group.other"), "#8c96a6", other_list),
        ]
        groups = [(title, col, grp) for title, col, grp in groups if grp]

        for g_idx, (grp_title, grp_col, grp) in enumerate(groups):
            if g_idx > 0:
                spacer = QWidget()
                spacer.setFixedHeight(4)
                spacer.setStyleSheet("background: transparent;")
                self._mixer_layout.addWidget(spacer)
            grp_lbl = QLabel(grp_title)
            grp_lbl.setStyleSheet(
                f"color: {grp_col}; font-size: 9.5px; font-weight: 700; padding: 1px 2px;"
            )
            self._mixer_layout.addWidget(grp_lbl)
            for p in grp:
                p_idx = int(p.get("idx", 0))
                raw_name = str(p.get("name", "Player"))
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(2, 0, 2, 0)
                row_l.setSpacing(5)

                dot_lbl = QLabel()
                dot_lbl.setFixedSize(8, 8)
                dot_lbl.setStyleSheet("background: #9aa4b2; border-radius: 4px;")
                row_l.addWidget(dot_lbl)

                name_lbl = QLabel()
                name_lbl.setTextFormat(Qt.PlainText)
                name_lbl.setMinimumWidth(0)
                name_font = QFont()
                name_font.setFamilies(ui_font_families())
                name_font.setPixelSize(11)
                name_font.setWeight(QFont.DemiBold)
                name_lbl.setFont(name_font)
                elided_name = QFontMetrics(name_font).elidedText(raw_name, Qt.ElideRight, 152)
                name_lbl.setText(elided_name)
                if elided_name != raw_name:
                    name_lbl.setToolTip(raw_name)
                row_l.addWidget(name_lbl, 1)

                btn_m = QPushButton("M")
                btn_m.setFixedSize(22, 18)
                btn_m.setCursor(Qt.PointingHandCursor)
                btn_m.setToolTip(t("voice.mute_tooltip"))
                btn_m.clicked.connect(lambda _=False, pid=p_idx: self.overlay.toggle_voice_mute(pid))
                row_l.addWidget(btn_m)

                btn_s = QPushButton("S")
                btn_s.setFixedSize(22, 18)
                btn_s.setCursor(Qt.PointingHandCursor)
                btn_s.setToolTip(t("voice.solo_tooltip"))
                btn_s.clicked.connect(lambda _=False, pid=p_idx: self.overlay.toggle_voice_solo(pid))
                row_l.addWidget(btn_s)

                self._mixer_layout.addWidget(row_w)
                self._mixer_rows[p_idx] = (dot_lbl, name_lbl, elided_name, btn_m, btn_s)
        self._mixer_layout.addStretch(1)

    def _step_reaction_sec(self, delta: int):
        new_val = max(
            VOICE_REACTION_SEC_MIN,
            min(VOICE_REACTION_SEC_MAX, int(self.spn_voice_reaction_sec.value()) + delta),
        )
        self.spn_voice_reaction_sec.setValue(new_val)

    def _on_voice_reaction_sec_changed(self, val: int):
        self.overlay.set_voice_enemy_reaction_sec(int(val))

    def refresh_voice_ui(self):
        vmode = str(self.overlay.cfg.get("voice_mode", "team"))
        hud_on = bool(self.overlay.cfg.get("voice_hud_enabled", True))
        reaction_on = bool(self.overlay.cfg.get("voice_enemy_reaction", False))
        reaction_sec = max(
            VOICE_REACTION_SEC_MIN,
            min(
                VOICE_REACTION_SEC_MAX,
                int(self.overlay.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT)),
            ),
        )
        muted = frozenset(self.overlay._voice_muted)
        solo = frozenset(self.overlay._voice_solo)
        allowed, use_all = self.overlay._effective_voice_pidxs()
        reaction_map = self.overlay._active_enemy_reaction_map()
        meta = self.overlay._get_player_frame_meta()
        cur_team_overrides = {
            int(p.get("idx", 0)): int(meta[int(p.get("idx", 0))][0])
            for p in self.overlay.players
            if int(p.get("idx", 0)) in meta and int(meta[int(p.get("idx", 0))][0]) in (2, 3)
        }
        cur_team_sig = tuple(
            sorted(
                (int(p.get("idx", 0)), int(cur_team_overrides.get(int(p.get("idx", 0)), p.get("init_team", 0))))
                for p in self.overlay.players
            )
        )
        if self.overlay.players and cur_team_sig != getattr(self, "_mixer_team_sig", None):
            self.rebuild_voice_mixer(self.overlay.players, cur_team_overrides)
        meta_sig = tuple(sorted((pid, meta[pid][0], meta[pid][2]) for pid in meta))
        sig = (
            vmode,
            hud_on,
            reaction_on,
            reaction_sec,
            muted,
            solo,
            frozenset(allowed),
            frozenset(reaction_map.keys()),
            use_all,
            meta_sig,
        )
        if sig == self._last_voice_ui_sig:
            return
        self._last_voice_ui_sig = sig

        for m_key, btn in self._voice_mode_btns.items():
            btn.setProperty("active", "true" if (m_key == vmode and not (solo and m_key != "off")) else "false")
            if m_key == vmode and (solo and m_key != "off"):
                btn.setStyleSheet(
                    "QPushButton { background: #223244; border: 1px solid #35506d; border-radius: 4px; color: #b8c8da; font-weight: 600; padding: 3px 8px; font-size: 11px; }"
                    "QPushButton:hover { background: #2a3e54; }"
                )
            else:
                btn.setStyleSheet("")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

        voice_on = vmode != "off"
        self.chk_voice_hud.blockSignals(True)
        self.chk_voice_hud.setChecked(hud_on)
        self.chk_voice_hud.blockSignals(False)
        self.chk_voice_hud.setEnabled(voice_on)
        self.chk_voice_hud.setToolTip(
            t("voice.hud_tooltip") if voice_on else t("voice.hud_disabled_tooltip")
        )

        reaction_avail = (vmode == "team") and (not solo)
        self.chk_voice_reaction.blockSignals(True)
        self.chk_voice_reaction.setChecked(reaction_on)
        self.chk_voice_reaction.blockSignals(False)
        self.chk_voice_reaction.setEnabled(reaction_avail)

        if self.spn_voice_reaction_sec.value() != reaction_sec:
            self.spn_voice_reaction_sec.blockSignals(True)
            self.spn_voice_reaction_sec.setValue(reaction_sec)
            self.spn_voice_reaction_sec.blockSignals(False)
        stepper_on = reaction_avail and reaction_on
        self.spn_voice_reaction_sec.setEnabled(stepper_on)
        self.btn_reaction_minus.setEnabled(stepper_on and reaction_sec > VOICE_REACTION_SEC_MIN)
        self.btn_reaction_plus.setEnabled(stepper_on and reaction_sec < VOICE_REACTION_SEC_MAX)

        self.btn_voice_reset.setEnabled(bool(muted or solo))
        status_parts: list[str] = []
        if solo:
            status_parts.append(t("voice.status.solo", count=len(solo)))
        if muted:
            status_parts.append(t("voice.status.muted", count=len(muted)))
        if reaction_map:
            status_parts.append(t("voice.status.reaction", count=len(reaction_map)))
        self.voice_status_lbl.setText(" · ".join(status_parts))
        self.voice_status_lbl.setVisible(bool(status_parts))

        m_off_css = (
            "QPushButton { background: #1f2329; border: 1px solid #303640; border-radius: 3px; "
            "color: #7c8594; font-size: 10px; font-weight: 600; padding: 0px; }"
            "QPushButton:hover { background: #282d35; border-color: #487bb0; color: #dcdfe4; }"
            "QPushButton:disabled { background: #16181c; border-color: #22262e; color: #464d58; }"
        )
        m_on_css = (
            "QPushButton { background: #9e343b; border: 1px solid #d45b63; border-radius: 3px; "
            "color: #ffffff; font-size: 10px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #b43c44; }"
            "QPushButton:disabled { background: #482326; border-color: #633136; color: #9c7b7e; }"
        )
        s_off_css = m_off_css
        s_on_css = (
            "QPushButton { background: #a87b22; border: 1px solid #e0b048; border-radius: 3px; "
            "color: #ffffff; font-size: 10px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #bf8d28; }"
            "QPushButton:disabled { background: #4c3b1b; border-color: #685226; color: #9e8d6a; }"
        )

        init_teams = {int(p["idx"]): int(p.get("init_team", 0)) for p in self.overlay.players}
        for p_idx, (dot_lbl, name_lbl, _, btn_m, btn_s) in self._mixer_rows.items():
            if p_idx in meta:
                p_team, _, p_color = meta[p_idx]
            else:
                p_team = init_teams.get(p_idx, 0)
                p_color = "gray"

            dot_col = VOICE_PLAYER_COLORS.get(p_color, VOICE_PLAYER_COLORS["gray"])
            audible = vmode != "off" and (use_all or p_idx in allowed)
            dot_a = 240 if audible else 85
            dot_lbl.setStyleSheet(
                f"background: rgba({dot_col.red()},{dot_col.green()},{dot_col.blue()},{dot_a}); border-radius: 4px;"
            )

            if p_idx in reaction_map:
                name_lbl.setStyleSheet(
                    "color: #ff747c; font-size: 11px; font-weight: 600;"
                )
            elif audible:
                t_col = HUD_TEAM_COLORS.get(p_team, QColor(220, 224, 232))
                name_lbl.setStyleSheet(
                    f"color: rgb({t_col.red()},{t_col.green()},{t_col.blue()}); font-size: 11px; font-weight: 600;"
                )
            elif p_idx in muted:
                name_lbl.setStyleSheet(
                    "color: #5d6572; font-size: 11px; font-weight: 600; text-decoration: line-through;"
                )
            else:
                name_lbl.setStyleSheet("color: #5d6572; font-size: 11px; font-weight: 600;")

            btn_m.setEnabled(voice_on)
            btn_s.setEnabled(voice_on)
            btn_m.setToolTip(t("voice.mute_tooltip") if voice_on else t("voice.enable_mode_tooltip"))
            btn_s.setToolTip(t("voice.solo_tooltip") if voice_on else t("voice.enable_mode_tooltip"))
            btn_m.setStyleSheet(m_on_css if p_idx in muted else m_off_css)
            btn_s.setStyleSheet(s_on_css if p_idx in solo else s_off_css)
            _sync_interactive_cursor(btn_m)
            _sync_interactive_cursor(btn_s)
