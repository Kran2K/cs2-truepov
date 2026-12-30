from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from truepov.config import (
    VOICE_REACTION_SEC_DEFAULT,
    VOICE_REACTION_SEC_MAX,
    VOICE_REACTION_SEC_MIN,
)
from truepov.i18n import t, ui_font_families
from truepov.settings_controls import HUD_TEAM_COLORS, VOICE_PLAYER_COLORS
from truepov.ui_theme import (
    DarkCheckBox as _DarkCheckBox,
    configure_slider_page_step as _configure_slider_page_step,
    install_unfocused_wheel_guard as _install_unfocused_wheel_guard,
    make_settings_card as _make_settings_card,
)
from truepov.win32 import _sync_interactive_cursor

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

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
