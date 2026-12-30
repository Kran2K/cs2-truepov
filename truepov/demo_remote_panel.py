from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from truepov.config import (
    HALFTIME_SKIP_DEFAULT,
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
    _normalize_round_lead,
)
from truepov.i18n import t, ui_font_css, ui_font_families
from truepov.ui_theme import (
    DarkCheckBox as _DarkCheckBox,
    StyledComboBox as _StyledComboBox,
    ToggleSwitch as _ToggleSwitch,
    configure_slider_page_step as _configure_slider_page_step,
    install_unfocused_wheel_guard as _install_unfocused_wheel_guard,
    make_settings_card as _make_settings_card,
)
from truepov.win32 import _sync_interactive_cursor

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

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
