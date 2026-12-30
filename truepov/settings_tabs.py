from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from truepov.config import (
    KEYSTROKE_STYLE_DEFAULT,
    KEYSTROKE_STYLES,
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
from truepov.i18n import SUPPORTED_LANGUAGES, get_language, t
from truepov.settings_controls import (
    HUD_COLOR_PRESETS,
    _HotkeyButton,
    _make_hud_swatch_icon,
)
from truepov.ui_theme import (
    DarkCheckBox as _DarkCheckBox,
    StyledComboBox as _StyledComboBox,
    ToggleSwitch as _ToggleSwitch,
    configure_slider_page_step as _configure_slider_page_step,
    install_unfocused_wheel_guard as _install_unfocused_wheel_guard,
    make_settings_card as _make_settings_card,
)


class SettingsTabsMixin:
    def _add_slider_row(self, parent_l: QVBoxLayout, label: str, min_v: int, max_v: int, init_v: int, fmt, on_change):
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

    def _build_left_tabs(self, left_l: QVBoxLayout) -> None:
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

        self._build_radar_tab()
        self._build_hud_tab()
        self._build_general_tab()

    def _build_radar_tab(self) -> None:
        make_card = _make_settings_card
        add_slider = self._add_slider_row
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

    def _build_hud_tab(self) -> None:
        make_card = _make_settings_card
        add_slider = self._add_slider_row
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

    def _build_general_tab(self) -> None:
        make_card = _make_settings_card
        add_slider = self._add_slider_row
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
