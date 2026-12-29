from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from tools.web_overlay_server import WEB_OVERLAY_URL
from truepov.config import (
    HALFTIME_SKIP_DEFAULT,
    KEYSTROKE_STYLE_DEFAULT,
    KEYSTROKE_STYLE_KEYS,
    KEYSTROKE_STYLES,
    PLAYER_LOCK_DEATH_DELAY_DEFAULT,
    PLAYER_LOCK_DEATH_DELAY_MAX,
    PLAYER_LOCK_DEATH_DELAY_MIN,
    PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT,
    PLAYER_LOCK_ROUND_LEAD_AUTO,
    PLAYER_LOCK_ROUND_LEAD_AUTO_TOOLTIP,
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
    _normalize_round_lead,
)
from truepov.hud_widgets import (
    HUD_COLOR_PRESETS,
    HUD_TEAM_COLORS,
    VOICE_PLAYER_COLORS,
    _HotkeyButton,
    _make_hud_swatch_icon,
)
from truepov.win32 import (
    _primary_screen_geom,
    _screen_geom_for_rect,
    _sync_interactive_cursor,
    find_cs2_client_rect,
)

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay


class _DarkCheckBox(QCheckBox):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        _sync_interactive_cursor(self)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange:
            _sync_interactive_cursor(self)
        super().changeEvent(event)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        tw = fm.horizontalAdvance(self.text()) if self.text() else 0
        w = 16 + (6 + tw if tw else 0) + 4
        h = max(20, fm.height() + 4)
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        enabled = self.isEnabled()
        checked = self.isChecked()
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        focused = self.hasFocus() and enabled

        box_sz = 14.0
        bx = 1.0
        by = (self.height() - box_sz) * 0.5
        box_rect = QRectF(bx, by, box_sz, box_sz)

        if not enabled:
            fill = QColor("#223244") if checked else QColor("#15181d")
            border = QColor("#354b62") if checked else QColor("#2a2f38")
        elif checked:
            fill = QColor("#284a6e") if pressed else (QColor("#3a699b") if hovered else QColor("#335d8a"))
            border = QColor("#8cc4ff") if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
        else:
            fill = QColor("#121519") if pressed else (QColor("#1b2027") if hovered else QColor("#16191e"))
            border = QColor("#8cc4ff") if focused else (QColor("#6994c2") if hovered else QColor("#4a5363"))

        p.setBrush(fill)
        p.setPen(QPen(border, 1.5 if focused else 1.25))
        p.drawRoundedRect(box_rect, 3.0, 3.0)

        if checked:
            ck_col = QColor("#f4f7fb") if enabled else QColor("#8d99a8")
            p.setPen(QPen(ck_col, 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(
                QPolygonF(
                    [
                        QPointF(bx + 3.2, by + 7.2),
                        QPointF(bx + 6.0, by + 10.0),
                        QPointF(bx + 10.9, by + 4.1),
                    ]
                )
            )

        txt = self.text()
        if txt:
            p.setFont(self.font())
            p.setPen(QColor("#dcdfe4") if enabled else QColor("#616975"))
            p.drawText(
                QRectF(bx + box_sz + 7.0, 0.0, max(0.0, self.width() - (bx + box_sz + 8.0)), float(self.height())),
                Qt.AlignLeft | Qt.AlignVCenter,
                txt,
            )


class _ToggleSwitch(QCheckBox):
    def __init__(self, text: str = "", parent: QWidget | None = None, bold_label: bool = True):
        super().__init__(text, parent)
        self._bold_label = bold_label
        _sync_interactive_cursor(self)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange:
            _sync_interactive_cursor(self)
        super().changeEvent(event)

    def _label_font(self) -> QFont:
        f = QFont(self.font())
        if self._bold_label:
            f.setWeight(QFont.DemiBold)
        return f

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._label_font())
        tw = fm.horizontalAdvance(self.text()) if self.text() else 0
        w = 32 + (8 + tw if tw else 0) + 4
        h = max(20, fm.height() + 4)
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        enabled = self.isEnabled()
        checked = self.isChecked()
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        focused = self.hasFocus() and enabled

        tw, th = 30.0, 16.0
        tx = 1.0
        ty = (self.height() - th) * 0.5
        track = QRectF(tx, ty, tw, th)

        if not enabled:
            t_fill = QColor("#223244") if checked else QColor("#15181d")
            t_border = QColor("#354b62") if checked else QColor("#2a2f38")
            knob_col = QColor("#8d99a8") if checked else QColor("#4b525e")
        elif checked:
            t_fill = QColor("#284a6e") if pressed else (QColor("#3a699b") if hovered else QColor("#335d8a"))
            t_border = QColor("#8cc4ff") if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
            knob_col = QColor("#f4f7fb")
        else:
            t_fill = QColor("#121519") if pressed else (QColor("#1a1f26") if hovered else QColor("#14171c"))
            t_border = QColor("#8cc4ff") if focused else (QColor("#6994c2") if hovered else QColor("#454e5e"))
            knob_col = QColor("#b4becb") if hovered else QColor("#8b95a5")

        p.setBrush(t_fill)
        p.setPen(QPen(t_border, 1.5 if focused else 1.2))
        p.drawRoundedRect(track, th * 0.5, th * 0.5)

        knob_d = 11.2
        kx = (tx + tw - knob_d - 2.4) if checked else (tx + 2.4)
        ky = ty + (th - knob_d) * 0.5
        p.setPen(Qt.NoPen)
        p.setBrush(knob_col)
        p.drawEllipse(QRectF(kx, ky, knob_d, knob_d))

        txt = self.text()
        if txt:
            p.setFont(self._label_font())
            p.setPen(QColor("#e6ebf2") if (enabled and checked) else (QColor("#dcdfe4") if enabled else QColor("#616975")))
            p.drawText(
                QRectF(tx + tw + 8.0, 0.0, max(0.0, self.width() - (tx + tw + 9.0)), float(self.height())),
                Qt.AlignLeft | Qt.AlignVCenter,
                txt,
            )


class _IgnoreUnfocusedWheelFilter(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and isinstance(watched, QWidget) and not watched.hasFocus():
            event.ignore()
            return True
        return False


_unfocused_wheel_filter: _IgnoreUnfocusedWheelFilter | None = None


def _install_unfocused_wheel_guard(widget: QWidget):
    global _unfocused_wheel_filter
    if _unfocused_wheel_filter is None:
        _unfocused_wheel_filter = _IgnoreUnfocusedWheelFilter(QApplication.instance())
    widget.setFocusPolicy(Qt.StrongFocus)
    widget.installEventFilter(_unfocused_wheel_filter)


def _configure_slider_page_step(sld: QSlider):
    span = max(1, sld.maximum() - sld.minimum())
    sld.setPageStep(1 if span <= 25 else max(1, span // 10))


class _StyledComboBox(QComboBox):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        _install_unfocused_wheel_guard(self)
        _sync_interactive_cursor(self)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange:
            _sync_interactive_cursor(self)
        super().changeEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        enabled = self.isEnabled()
        hovered = self.underMouse() and enabled
        col = QColor("#dbe4f0") if hovered else (QColor("#9aa4b2") if enabled else QColor("#535b67"))
        cx = self.width() - 11.5
        cy = self.height() * 0.5 + 0.5
        p.setPen(QPen(col, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(cx - 3.3, cy - 1.6),
                    QPointF(cx, cy + 1.8),
                    QPointF(cx + 3.3, cy - 1.6),
                ]
            )
        )


def _make_settings_card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setProperty("class", "card")
    cl = QVBoxLayout(card)
    cl.setContentsMargins(10, 7, 10, 7)
    cl.setSpacing(5)
    if title:
        tl = QLabel(title)
        tl.setProperty("class", "cardTitle")
        cl.addWidget(tl)
    return card, cl


class RadarSettingsWindow(QWidget):
    def __init__(self, overlay: "TruePovOverlay"):
        super().__init__()
        self.overlay = overlay
        self._positioned_once = False
        self._drag_origin = None
        self._last_conn_sig: tuple | None = None
        self.setObjectName("settingsRoot")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setStyleSheet(
            """
            QWidget#settingsRoot {
                background-color: #15171a;
                border: 1px solid #2c313a;
            }
            QFrame#headerBar {
                background-color: #1a1e24;
                border: none;
                border-bottom: 1px solid #262c35;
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
            QLabel:disabled, QCheckBox:disabled { color: #616975; }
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
            QLabel[class="valLbl"] {
                font-size: 11px;
                color: #b8c2d0;
                font-weight: 600;
            }
            QSlider::groove:horizontal { height: 4px; background: #2a2e35; border-radius: 2px; }
            QSlider::sub-page:horizontal { height: 4px; background: #3b6998; border-radius: 2px; }
            QSlider::handle:horizontal { width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: #d4dbe4; }
            QSlider::handle:horizontal:hover { background: #ffffff; border: 1px solid #6ba6e0; }
            QSlider::handle:horizontal:pressed { background: #9bc4ee; }
            QSlider::handle:horizontal:disabled { background: #4a505b; }
            QSlider::sub-page:horizontal:disabled { background: #262b33; }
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
            QPushButton[class="primary"] {
                background: #335d8a; border: 1px solid #487bb0; border-radius: 4px;
                padding: 5px 12px; font-weight: 600; color: #f0f4f8;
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
            QComboBox:disabled { background: #16181c; color: #636b78; border-color: #232730; }
            QScrollArea#settingsBodyScroll { background: transparent; border: none; }
            QComboBox::drop-down { border: none; width: 18px; }
            QComboBox QAbstractItemView {
                background: #1a1d22; border: 1px solid #303640; color: #dcdfe4;
                selection-background-color: #335d8a; selection-color: #f0f4f8; outline: 0;
            }
            QSpinBox {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 12px;
                padding: 2px 6px; min-height: 18px;
                selection-background-color: #335d8a; selection-color: #f0f4f8;
            }
            QSpinBox:hover, QSpinBox:focus { border-color: #487bb0; }
            QSpinBox:disabled { background: #16181c; color: #636b78; border-color: #232730; }
            QSpinBox::up-button, QSpinBox::down-button {
                subcontrol-origin: border; width: 0px; height: 0px; border: none;
            }
            """
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header_bar = QFrame()
        self._header_bar = header_bar
        header_bar.setObjectName("headerBar")
        header_bar.setFixedHeight(34)
        header_bar.setCursor(Qt.SizeAllCursor)
        hdr_l = QHBoxLayout(header_bar)
        hdr_l.setContentsMargins(14, 0, 14, 0)
        hdr_l.setSpacing(8)
        title_lbl = QLabel("TruePOV")
        title_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #eef2f7;")
        sub_lbl = QLabel("Overlay & Demo Control")
        sub_lbl.setStyleSheet("font-size: 11px; color: #7f8a9a;")

        status_pill = QFrame()
        status_pill.setStyleSheet(
            "QFrame { background: #14171c; border: 1px solid #262c35; border-radius: 4px; }"
        )
        sp_l = QHBoxLayout(status_pill)
        sp_l.setContentsMargins(7, 2, 8, 2)
        sp_l.setSpacing(5)
        self.status_dot = QLabel()
        self.status_dot.setFixedSize(8, 8)
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #9aa4b2;")
        sp_l.addWidget(self.status_dot)
        sp_l.addWidget(self.status_lbl)

        hint_pill = QLabel("Drag HUDs on screen · Scroll to resize")
        hint_pill.setStyleSheet(
            "background: #14171c; border: 1px solid #262c35; border-radius: 4px; "
            "padding: 2px 8px; color: #8c96a6; font-size: 10.5px;"
        )
        self._btn_header_close = QPushButton("×")
        self._btn_header_close.setObjectName("headerCloseBtn")
        self._btn_header_close.setFixedSize(22, 22)
        self._btn_header_close.setCursor(Qt.PointingHandCursor)
        self._btn_header_close.setToolTip("Close settings")
        self._btn_header_close.clicked.connect(self.overlay._toggle_calib_mode)
        hdr_l.addWidget(title_lbl)
        hdr_l.addWidget(sub_lbl)
        hdr_l.addWidget(status_pill)
        hdr_l.addStretch(1)
        hdr_l.addWidget(hint_pill)
        hdr_l.addWidget(self._btn_header_close)
        outer.addWidget(header_bar)

        body_wrap = QWidget()
        self._body_wrap = body_wrap
        panes = QHBoxLayout(body_wrap)
        panes.setContentsMargins(12, 8, 12, 8)
        panes.setSpacing(10)
        self._body_scroll = QScrollArea()
        self._body_scroll.setObjectName("settingsBodyScroll")
        self._body_scroll.setWidgetResizable(True)
        self._body_scroll.setFrameShape(QFrame.NoFrame)
        self._body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._body_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._body_scroll.setWidget(body_wrap)
        outer.addWidget(self._body_scroll, 1)

        left_pane = QWidget()
        left_pane.setFixedWidth(326)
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
            row.setSpacing(6)
            lbl = QLabel(label)
            lbl.setFixedWidth(80)
            val_lbl = QLabel(fmt(init_v))
            val_lbl.setProperty("class", "valLbl")
            val_lbl.setFixedWidth(44)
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

        left_hdr = QLabel("OVERLAY SETTINGS")
        left_hdr.setProperty("class", "paneHdr")
        left_l.addWidget(left_hdr)

        tab_bar = QFrame()
        tab_bar.setProperty("class", "tabBar")
        tab_bar_l = QHBoxLayout(tab_bar)
        tab_bar_l.setContentsMargins(3, 3, 3, 3)
        tab_bar_l.setSpacing(3)
        self._left_tab_btns: list[QPushButton] = []
        self.left_stack = QStackedWidget()
        for idx, t_label in enumerate(("Radar", "POV HUD", "Hotkeys")):
            tb = QPushButton(t_label)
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

        card_r_disp, crd_l = make_card("Display")
        r_top = QHBoxLayout()
        r_top.setSpacing(6)
        self.chk_radar = _ToggleSwitch("Enable Radar")
        self.chk_radar.setToolTip("Show TruePOV radar overlay (when unchecked, restores CS2's default radar).")
        self.mode_btn = QPushButton()
        self.mode_btn.setCursor(Qt.PointingHandCursor)
        self.mode_btn.clicked.connect(self._toggle_mode)
        r_top.addWidget(self.chk_radar, 1)
        r_top.addWidget(self.mode_btn)
        crd_l.addLayout(r_top)

        theme_row = QHBoxLayout()
        theme_row.setSpacing(6)
        self.lbl_hud_color = QLabel("HUD Color")
        self.lbl_hud_color.setFixedWidth(74)
        self.cmb_hud_color = _StyledComboBox()
        for cid, label, col in HUD_COLOR_PRESETS:
            self.cmb_hud_color.addItem(_make_hud_swatch_icon(cid, col), label, cid)
        self.cmb_hud_color.currentIndexChanged.connect(self._on_hud_color_changed)
        theme_row.addWidget(self.lbl_hud_color)
        theme_row.addWidget(self.cmb_hud_color, 1)
        crd_l.addLayout(theme_row)

        self.lbl_sync_name, self.sld_sync, self.lbl_sync_val = add_slider(
            crd_l,
            "Tick Sync",
            SYNC_OFFSET_TICKS_MIN,
            SYNC_OFFSET_TICKS_MAX,
            int(self.overlay.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT)),
            lambda v: f"+{v}t" if v > 0 else f"{v}t",
            self._on_sync_offset,
        )
        sync_tip = "Shift all overlay drawing forward (+) or backward (-) in ticks."
        self.lbl_sync_name.setToolTip(sync_tip)
        self.sld_sync.setToolTip(sync_tip)

        tv_row = QHBoxLayout()
        tv_row.setSpacing(6)
        self.chk_trueview_sync = _ToggleSwitch("Auto TrueView Sync")
        tv_tip = "Automatically syncs the overlay with the TrueView offset."
        self.chk_trueview_sync.setToolTip(tv_tip)
        self.lbl_trueview_val = QLabel("")
        self.lbl_trueview_val.setProperty("class", "valLbl")
        self.lbl_trueview_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_trueview_val.setToolTip(tv_tip)
        tv_row.addWidget(self.chk_trueview_sync, 1)
        tv_row.addWidget(self.lbl_trueview_val)
        crd_l.addLayout(tv_row)
        pr_l.addWidget(card_r_disp)

        card_r_opts, cro_l = make_card("Map Options")
        self.chk_rotate = _DarkCheckBox("Rotate")
        self.chk_centered = _DarkCheckBox("Always Centered")
        self.chk_square = _DarkCheckBox("Square")
        self.chk_stretch = _DarkCheckBox("4:3 Stretch")
        self.chk_utility = _DarkCheckBox("Smokes / Fire")
        self.chk_elev_arrows = _DarkCheckBox("Elevation Arrows")
        self.chk_elev_arrows.setToolTip("Show up/down triangle markers on players above or below your elevation.")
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
        pr_l.addWidget(card_r_opts)

        for chk, key in (
            (self.chk_radar, "radar_enabled"),
            (self.chk_trueview_sync, "trueview_sync"),
            (self.chk_rotate, "rotate"),
            (self.chk_centered, "always_centered"),
            (self.chk_square, "square"),
            (self.chk_stretch, "stretch_43"),
            (self.chk_utility, "radar_utility"),
            (self.chk_elev_arrows, "radar_elev_arrows"),
        ):
            chk.setChecked(bool(self.overlay.cfg[key]))
            chk.toggled.connect(lambda val, k=key: self._on_toggle(k, bool(val)))

        card_r_dim, crdim_l = make_card("Size & Opacity")
        self.lbl_size_name, self.sld_size, self.lbl_size_val = add_slider(
            crdim_l,
            "Size",
            160,
            720,
            self.overlay.radar_size(),
            lambda v: f"{v}px",
            self._on_size_slider,
        )
        self.lbl_zoom_name, self.sld_zoom, self.lbl_zoom_val = add_slider(
            crdim_l,
            "Zoom",
            25,
            100,
            int(round(self.overlay.cfg["radar_scale"] * 100)),
            lambda v: f"{v / 100:.2f}",
            lambda v: self._set_cfg("radar_scale", round(v / 100.0, 2)),
        )
        self.lbl_icons_name, self.sld_icons, self.lbl_icons_val = add_slider(
            crdim_l,
            "Icons",
            40,
            140,
            int(round(self.overlay.cfg["icon_scale"] * 100)),
            lambda v: f"{v / 100:.2f}",
            lambda v: self._set_cfg("icon_scale", round(v / 100.0, 2)),
        )
        self.lbl_opacity_name, self.sld_opacity, self.lbl_opacity_val = add_slider(
            crdim_l,
            "Opacity",
            10,
            95,
            int(round(self.overlay.cfg["bg_alpha"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._set_cfg("bg_alpha", round(v / 100.0, 2)),
        )
        pr_l.addWidget(card_r_dim)
        pr_l.addStretch(1)
        self.left_stack.addWidget(page_radar)

        # --- Tab 1: POV HUD ---
        page_hud = QWidget()
        ph_l = QVBoxLayout(page_hud)
        ph_l.setContentsMargins(0, 0, 0, 0)
        ph_l.setSpacing(7)

        card_h_glob, chg_l = make_card()
        _, self.sld_hud_alpha, self.lbl_hud_alpha_val = add_slider(
            chg_l,
            "HUD Opacity",
            15,
            95,
            int(round(self.overlay.cfg["hud_alpha"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._set_hud_cfg("hud_alpha", round(v / 100.0, 2)),
        )
        ph_l.addWidget(card_h_glob)

        card_h_keys, self.keys_card_layout = make_card()
        self.chk_keys = _ToggleSwitch("Keystrokes")
        self.keys_card_layout.addWidget(self.chk_keys)
        ks_style_row = QHBoxLayout()
        ks_style_row.setSpacing(6)
        self.lbl_keys_style_name = QLabel("Layout")
        self.lbl_keys_style_name.setFixedWidth(74)
        self.cmb_keys_style = _StyledComboBox()
        for ks_key, ks_label in KEYSTROKE_STYLES:
            self.cmb_keys_style.addItem(ks_label, ks_key)
        self.cmb_keys_style.currentIndexChanged.connect(self._on_keys_style_changed)
        ks_style_row.addWidget(self.lbl_keys_style_name)
        ks_style_row.addWidget(self.cmb_keys_style, 1)
        self.keys_card_layout.addLayout(ks_style_row)
        self.lbl_keys_scale_name, self.sld_keys_scale, self.lbl_keys_scale_val = add_slider(
            self.keys_card_layout,
            "Scale",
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
        self.chk_strafe = _ToggleSwitch("Velocity / Strafe")
        st_hdr.addWidget(self.chk_strafe, 1)
        self._strafe_style_btns: dict[str, QPushButton] = {}
        for st_key, st_label in (("gauge", "Gauge"), ("graph", "Graph")):
            sb = QPushButton(st_label)
            sb.setProperty("class", "segBtn")
            sb.setFixedWidth(56)
            sb.setCursor(Qt.PointingHandCursor)
            sb.clicked.connect(lambda _=False, sk=st_key: self._on_strafe_style_changed(sk))
            self._strafe_style_btns[st_key] = sb
            st_hdr.addWidget(sb)
        chs_l.addLayout(st_hdr)

        self.lbl_strafe_scale_name, self.sld_strafe_scale, self.lbl_strafe_scale_val = add_slider(
            chs_l,
            "Scale",
            50,
            180,
            int(round(self.overlay.cfg["strafe_scale"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._on_hud_scale("strafe_scale", v),
        )
        sw_init = int(self.overlay.cfg.get("strafe_width", STRAFE_WIDTH_DEFAULT))
        sw_row = QHBoxLayout()
        sw_row.setSpacing(6)
        self.lbl_sw = QLabel("Width")
        self.lbl_sw.setFixedWidth(80)
        self.sld_strafe_width = QSlider(Qt.Horizontal)
        self.sld_strafe_width.setRange(STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX)
        self.sld_strafe_width.setValue(sw_init)
        self.sld_strafe_width.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_strafe_width)
        _install_unfocused_wheel_guard(self.sld_strafe_width)
        self.spn_strafe_width = QSpinBox()
        self.spn_strafe_width.setRange(STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX)
        self.spn_strafe_width.setSuffix("px")
        self.spn_strafe_width.setButtonSymbols(QSpinBox.NoButtons)
        self.spn_strafe_width.setAlignment(Qt.AlignRight)
        self.spn_strafe_width.setFixedWidth(44)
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
            "Time Window",
            int(round(STRAFE_TIME_MIN * 10)),
            int(round(STRAFE_TIME_MAX * 10)),
            int(round(self.overlay.cfg["strafe_window_sec"] * 10)),
            lambda v: f"{v / 10:.1f}s",
            lambda v: self._set_hud_cfg("strafe_window_sec", round(v / 10.0, 1)),
        )
        ph_l.addWidget(card_h_strafe)

        card_h_alerts, cha_l = make_card("Alerts & Radio")
        self.chk_flash = _DarkCheckBox("Utility Hit")
        self.chk_flash.setToolTip("Show enemy Flash, HE Grenade, and Molotov/Incendiary hits.")
        self.chk_next_round = _DarkCheckBox("Next Round")
        self.chk_next_round.setToolTip("Show countdown banner before auto-skipping to the next round.")
        self.chk_nade_chat = _DarkCheckBox("Utility Chat")
        self.chk_nade_chat.setToolTip("Simulate CS2 team radio chat (Smoke, Flash, HE, Molotov, Decoy, Planting, Defusing).")
        a_grid = QGridLayout()
        a_grid.setContentsMargins(0, 0, 0, 0)
        a_grid.setHorizontalSpacing(10)
        a_grid.setVerticalSpacing(6)
        a_grid.addWidget(self.chk_flash, 0, 0)
        a_grid.addWidget(self.chk_next_round, 0, 1)
        a_grid.addWidget(self.chk_nade_chat, 1, 0)
        cha_l.addLayout(a_grid)
        ph_l.addWidget(card_h_alerts)
        ph_l.addStretch(1)
        self.left_stack.addWidget(page_hud)

        for chk, key in (
            (self.chk_keys, "keys_enabled"),
            (self.chk_strafe, "strafe_enabled"),
            (self.chk_flash, "flash_enabled"),
            (self.chk_next_round, "next_round_enabled"),
            (self.chk_nade_chat, "nade_chat_enabled"),
        ):
            chk.setChecked(bool(self.overlay.cfg[key]))
            chk.toggled.connect(lambda val, k=key: self._on_toggle(k, bool(val)))

        # --- Tab 2: Hotkeys ---
        page_keys = QWidget()
        pk_l = QVBoxLayout(page_keys)
        pk_l.setContentsMargins(0, 0, 0, 0)
        pk_l.setSpacing(8)

        card_hk, chk_l = make_card("Global Shortcuts")
        self.btn_key_enemies = _HotkeyButton(self, "key_enemies")
        self.btn_key_settings = _HotkeyButton(self, "key_settings")
        for title_txt, desc_txt, key_btn in (
            ("Toggle Enemies", "Show / hide unspotted enemies", self.btn_key_enemies),
            ("Settings / Save", "Open or save & lock overlays", self.btn_key_settings),
        ):
            k_row = QHBoxLayout()
            k_row.setSpacing(8)
            info_col = QVBoxLayout()
            info_col.setSpacing(1)
            lbl_t = QLabel(title_txt)
            lbl_t.setStyleSheet("font-weight: 600;")
            lbl_d = QLabel(desc_txt)
            lbl_d.setProperty("class", "hint")
            info_col.addWidget(lbl_t)
            info_col.addWidget(lbl_d)
            k_row.addLayout(info_col, 1)
            k_row.addWidget(key_btn)
            chk_l.addLayout(k_row)
        self.lbl_hotkey_status = QLabel("")
        self.lbl_hotkey_status.setProperty("class", "hint")
        self.lbl_hotkey_status.setWordWrap(True)
        chk_l.addWidget(self.lbl_hotkey_status)
        pk_l.addWidget(card_hk)

        card_cal, ccal_l = make_card("On-Screen Calibration")
        for action_txt, detail_txt in (
            ("Drag overlay", "Move position"),
            ("Corner grip / Wheel", "Resize scale"),
            ("Velocity side edges", "Adjust width"),
        ):
            c_row = QHBoxLayout()
            c_row.setSpacing(6)
            l_act = QLabel(action_txt)
            l_act.setStyleSheet("color: #c8d0dc;")
            l_det = QLabel(detail_txt)
            l_det.setProperty("class", "hint")
            l_det.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            c_row.addWidget(l_act)
            c_row.addStretch(1)
            c_row.addWidget(l_det)
            ccal_l.addLayout(c_row)
        pk_l.addWidget(card_cal)

        self._reset_armed: bool = False
        self._reset_arm_timer = QTimer(self)
        self._reset_arm_timer.setSingleShot(True)
        self._reset_arm_timer.timeout.connect(self._disarm_reset_layout)

        self.btn_reset_layout = QPushButton("Reset HUD Layout")
        self.btn_reset_layout.setCursor(Qt.PointingHandCursor)
        self.btn_reset_layout.setToolTip("Restore all overlay positions, scales, and widths to default.")
        self._disarm_reset_layout()
        self.btn_reset_layout.clicked.connect(self._on_reset_layout)
        pk_l.addWidget(self.btn_reset_layout)

        card_web_overlay, cweb_l = make_card("Browser Source")
        web_overlay_url = self.overlay.web_overlay_server.url if self.overlay.web_overlay_server is not None else WEB_OVERLAY_URL
        web_overlay_row = QHBoxLayout()
        web_overlay_row.setSpacing(6)
        self.lbl_web_overlay_url = QLabel(web_overlay_url)
        self.lbl_web_overlay_url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_web_overlay_url.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 11px; color: #b8d2ef;"
        )
        self.btn_copy_web_overlay_url = QPushButton("Copy URL")
        self.btn_copy_web_overlay_url.setCursor(Qt.PointingHandCursor)
        self.btn_copy_web_overlay_url.setFixedWidth(74)
        self.btn_copy_web_overlay_url.clicked.connect(self._on_copy_web_overlay_url)
        web_overlay_row.addWidget(self.lbl_web_overlay_url, 1)
        web_overlay_row.addWidget(self.btn_copy_web_overlay_url)
        cweb_l.addLayout(web_overlay_row)
        self.lbl_web_overlay_status = QLabel("")
        self.lbl_web_overlay_status.setProperty("class", "hint")
        cweb_l.addWidget(self.lbl_web_overlay_status)
        pk_l.addWidget(card_web_overlay)
        pk_l.addStretch(1)
        self.left_stack.addWidget(page_keys)

        self._copy_url_timer = QTimer(self)
        self._copy_url_timer.setSingleShot(True)
        self._copy_url_timer.setInterval(1500)
        self._copy_url_timer.timeout.connect(lambda: self.btn_copy_web_overlay_url.setText("Copy URL"))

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
        self.done_btn = QPushButton()
        self.done_btn.setProperty("class", "primary")
        self.done_btn.setCursor(Qt.PointingHandCursor)
        self.done_btn.clicked.connect(self.overlay._toggle_calib_mode)
        footer_l.addWidget(self.done_btn, 1)

        self.quit_btn = QPushButton("Quit Overlay")
        self.quit_btn.setMinimumWidth(92)
        self.quit_btn.setCursor(Qt.PointingHandCursor)
        self.quit_btn.setToolTip("Quit TruePOV overlay")
        self._disarm_quit_btn()
        self.quit_btn.clicked.connect(self._on_quit_clicked)
        footer_l.addWidget(self.quit_btn)
        outer.addWidget(footer_bar)

        self._set_left_tab(0)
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

    def refresh_labels(self):
        k_enemies = str(self.overlay.cfg.get("key_enemies", "F7"))
        k_settings = str(self.overlay.cfg.get("key_settings", "F8"))
        k_disp = k_enemies if len(k_enemies) <= 10 else f"{k_enemies[:9]}…"
        self.mode_btn.setToolTip(f"Toggle unspotted enemies on radar ({k_enemies}).")
        if self.overlay.pov_mode:
            self.mode_btn.setText(f"Enemies: OFF ({k_disp})")
            self.mode_btn.setStyleSheet(
                "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; font-weight: 500; padding: 3px 9px; font-size: 11.5px; }"
                "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
                "QPushButton:disabled { background: #16181c; color: #5b626e; border-color: #232730; }"
            )
        else:
            self.mode_btn.setText(f"Enemies: ON ({k_disp})")
            self.mode_btn.setStyleSheet(
                "QPushButton { background: #335d8a; border: 1px solid #487bb0; color: #f0f4f8; font-weight: 600; padding: 3px 9px; font-size: 11.5px; }"
                "QPushButton:hover { background: #3d6da1; }"
                "QPushButton:disabled { background: #16181c; color: #5b626e; border-color: #232730; }"
            )
        self.done_btn.setText(f"Done ({k_settings})")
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
            (self.chk_flash, "flash_enabled"),
            (self.chk_next_round, "next_round_enabled"),
            (self.chk_nade_chat, "nade_chat_enabled"),
        ):
            chk.blockSignals(True)
            chk.setChecked(bool(self.overlay.cfg.get(key, False)))
            chk.blockSignals(False)

        radar_on = bool(self.overlay.cfg.get("radar_enabled", True))
        for w in (
            self.mode_btn,
            self.chk_trueview_sync,
            self.lbl_trueview_val,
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

        ha_pct = max(10, min(100, int(round(float(self.overlay.cfg.get("hud_alpha", 0.60)) * 100))))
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
        self.lbl_strafe_time_val.setText(f"{st_ds / 10:.1f}s")

        so_val = max(
            SYNC_OFFSET_TICKS_MIN,
            min(SYNC_OFFSET_TICKS_MAX, int(round(float(self.overlay.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT))))),
        )
        self.sld_sync.blockSignals(True)
        self.sld_sync.setValue(so_val)
        self.sld_sync.blockSignals(False)
        self.lbl_sync_val.setText(f"+{so_val}t" if so_val > 0 else f"{so_val}t")
        self._refresh_trueview_label()

    def _refresh_trueview_label(self):
        if bool(self.overlay.cfg.get("trueview_sync", TRUEVIEW_SYNC_DEFAULT)):
            lead, ping, source = self.overlay._trueview_pov_lead_ticks()
            if self.overlay._is_preview:
                txt = "Auto"
            elif source == "live":
                txt = "0.0t (Live)" if lead <= 0.05 else f"+{lead:.1f}t (Live)"
            elif ping is not None:
                txt = f"~+{lead:.1f}t ({int(round(ping))}ms)"
            else:
                txt = f"~+{lead:.1f}t"
        else:
            txt = "Off"
        if txt != getattr(self, "_last_trueview_text", None):
            self._last_trueview_text = txt
            self.lbl_trueview_val.setText(txt)

    def set_hotkey_status(self, text: str, color: str = "#8c96a6"):
        if hasattr(self, "lbl_hotkey_status"):
            self.lbl_hotkey_status.setText(text)
            self.lbl_hotkey_status.setStyleSheet(f"font-size: 10.5px; color: {color};")

    def refresh_hotkey_status(self):
        reg_ok = getattr(self.overlay, "_hotkey_reg_ok", {})
        failed = []
        for cfg_key, label in (("key_enemies", "Toggle Enemies"), ("key_settings", "Settings / Save")):
            if reg_ok.get(cfg_key) is False:
                failed.append(f"{label} ({self.overlay.cfg.get(cfg_key, '')})")
        if failed:
            self.set_hotkey_status(f"Shortcut in use by another app: {', '.join(failed)}", "#e5a95c")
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
            self.overlay._resize_by_height(self.overlay.radar_size())
            self.overlay.update()
        elif key == "keys_enabled":
            self.overlay.keystroke_overlay.sync_calib_mode(self.overlay.calib_mode)
            self.refresh_labels()
        elif key == "strafe_enabled":
            self.overlay.strafe_overlay.sync_calib_mode(self.overlay.calib_mode)
            self.overlay.keystroke_overlay.update()
            self.refresh_labels()
        elif key == "flash_enabled":
            self.overlay.flash_overlay.sync_calib_mode(self.overlay.calib_mode)
        elif key == "next_round_enabled":
            self.overlay.next_round_overlay.sync_calib_mode(self.overlay.calib_mode)
        elif key == "nade_chat_enabled":
            self.overlay.nade_chat_overlay.sync_calib_mode(self.overlay.calib_mode)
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
            self.overlay.keystroke_overlay.apply_scale()
            self.overlay.keystroke_overlay.update()

    def _on_strafe_style_changed(self, style: str):
        if style in STRAFE_STYLES:
            self.overlay.cfg["strafe_style"] = str(style)
            self.overlay._save_cfg_debounced()
            self.overlay.strafe_overlay.apply_scale()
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
            self.overlay.keystroke_overlay.apply_scale()
            self.overlay.keystroke_overlay.update()
        elif key == "strafe_scale":
            self.overlay.strafe_overlay.apply_scale()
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
        self.overlay.strafe_overlay.apply_scale()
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
        self.btn_reset_layout.setText("Reset HUD Layout")
        self.btn_reset_layout.setStyleSheet(
            "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; font-weight: 500; padding: 5px 10px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
        )

    def _on_reset_layout(self):
        if not self._reset_armed:
            self._reset_armed = True
            self.btn_reset_layout.setText("Click again to reset")
            self.btn_reset_layout.setStyleSheet(
                "QPushButton { background: #4a2226; border: 1px solid #8a3a42; color: #ffd6da; font-weight: 600; padding: 5px 10px; }"
                "QPushButton:hover { background: #5c292e; border-color: #a6464f; color: #ffffff; }"
            )
            self._reset_arm_timer.start(3000)
            return
        self._disarm_reset_layout()
        self.overlay.reset_hud_layout()
        self.btn_reset_layout.setText("Layout reset")
        self._reset_arm_timer.start(1500)

    def _disarm_quit_btn(self):
        self._quit_arm_timer.stop()
        self._quit_armed = False
        self.quit_btn.setText("Quit Overlay")
        self.quit_btn.setStyleSheet(
            "QPushButton { background: #1f2329; border: 1px solid #303640; color: #dcdfe4; font-weight: 500; padding: 5px 10px; }"
            "QPushButton:hover { background: #3a2326; border-color: #64383d; color: #f4d8da; }"
        )

    def _on_quit_clicked(self):
        if not self._quit_armed:
            self._quit_armed = True
            self.quit_btn.setText("Click again to quit")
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
        self.btn_copy_web_overlay_url.setText("Copied")
        self._copy_url_timer.start()

    def _on_size_slider(self, px: int):
        self.overlay._resize_by_height(px)
        _, _, _, ch = self.overlay._ref_rect()
        self.overlay.cfg["rel_size"] = self.overlay.radar_size() / max(1, ch)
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
            txt = f"CS2 Connected · {map_name}" if map_name else "CS2 Connected"
            dot_col = "#4cc38a"
            txt_col = "#b8e6cf"
        elif is_preview:
            state = "preview"
            txt = "Preview"
            dot_col = "#6d7785"
            txt_col = "#8c96a6"
        else:
            state = "demo"
            txt = f"Demo · {map_name}" if map_name else "Demo Loaded"
            dot_col = "#5e9ad6"
            txt_col = "#b8d2ef"
        sig = (state, txt)
        if sig != self._last_conn_sig:
            self._last_conn_sig = sig
            self.status_dot.setStyleSheet(f"background: {dot_col}; border-radius: 4px;")
            self.status_lbl.setText(txt)
            self.status_lbl.setStyleSheet(f"font-size: 10.5px; font-weight: 600; color: {txt_col};")

        web_srv = self.overlay.web_overlay_server
        self.btn_copy_web_overlay_url.setEnabled(web_srv is not None)
        if web_srv is None:
            web_txt = "Port unavailable"
            web_col = "#e5a95c"
        else:
            cnt = web_srv.client_count()
            if cnt > 0:
                web_txt = f"Connected ({cnt} client{'s' if cnt != 1 else ''})"
                web_col = "#4cc38a"
            else:
                web_txt = "Idle · Add as Browser Source"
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
            self._drag_origin = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if not (self.btn_key_enemies._capturing or self.btn_key_settings._capturing):
                self.overlay._toggle_calib_mode()
                event.accept()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.overlay.calib_mode and not getattr(self.overlay, "_quitting", False):
            self.overlay._toggle_calib_mode()
            event.ignore()
            return
        super().closeEvent(event)

    def hideEvent(self, event):
        self._drag_origin = None
        if hasattr(self, "btn_key_enemies") and self.btn_key_enemies._capturing:
            self.btn_key_enemies._end_capture()
        if hasattr(self, "btn_key_settings") and self.btn_key_settings._capturing:
            self.btn_key_settings._end_capture()
        if getattr(self, "_reset_armed", False):
            self._disarm_reset_layout()
        if getattr(self, "_quit_armed", False):
            self._disarm_quit_btn()
        super().hideEvent(event)


class DemoRemotePanel(QWidget):
    def __init__(self, overlay: "TruePovOverlay", parent: QWidget | None = None):
        super().__init__(parent)
        self.overlay = overlay
        self._last_info_text: str | None = None
        self._last_info_kind: str | None = None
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
        self.setStyleSheet(
            """
            QWidget#remoteRoot QPushButton[class="navBtn"] {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                padding: 5px 8px; color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 11.5px; font-weight: 600;
            }
            QWidget#remoteRoot QPushButton[class="navBtn"]:hover { background: #232832; border-color: #487bb0; color: #f2f6fb; }
            QWidget#remoteRoot QPushButton[class="navBtn"]:disabled { background: #16181c; color: #525965; border-color: #22262e; }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(7)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        hdr = QLabel("DEMO REMOTE")
        hdr.setProperty("class", "paneHdr")
        hdr_row.addWidget(hdr)
        hdr_row.addStretch(1)
        self.info_lbl = QLabel("")
        self.info_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.info_lbl.setMinimumHeight(18)
        hdr_row.addWidget(self.info_lbl)
        root.addLayout(hdr_row)

        # Card 1: Quick Transport + Round Start
        card_nav, cnav_l = _make_settings_card("Quick Transport")
        nav_grid = QGridLayout()
        nav_grid.setContentsMargins(0, 0, 0, 0)
        nav_grid.setHorizontalSpacing(6)
        nav_grid.setVerticalSpacing(5)

        self.btn_prev_round = QPushButton("◀ Prev Round")
        self.btn_prev_round.setProperty("class", "navBtn")
        self.btn_prev_round.setCursor(Qt.PointingHandCursor)
        self.btn_prev_round.clicked.connect(lambda: self._on_remote_round(-1))

        self.btn_next_round = QPushButton("Next Round ▶")
        self.btn_next_round.setProperty("class", "navBtn")
        self.btn_next_round.setCursor(Qt.PointingHandCursor)
        self.btn_next_round.clicked.connect(lambda: self._on_remote_round(1))

        self.btn_prev_kill = QPushButton("◀ Prev Kill")
        self.btn_prev_kill.setProperty("class", "navBtn")
        self.btn_prev_kill.setCursor(Qt.PointingHandCursor)
        self.btn_prev_kill.setToolTip("Jump to previous kill of locked player")
        self.btn_prev_kill.clicked.connect(lambda: self._on_remote_kill(-1))

        self.btn_next_kill = QPushButton("Next Kill ▶")
        self.btn_next_kill.setProperty("class", "navBtn")
        self.btn_next_kill.setCursor(Qt.PointingHandCursor)
        self.btn_next_kill.setToolTip("Jump to next kill of locked player")
        self.btn_next_kill.clicked.connect(lambda: self._on_remote_kill(1))

        nav_grid.addWidget(self.btn_prev_round, 0, 0)
        nav_grid.addWidget(self.btn_next_round, 0, 1)
        nav_grid.addWidget(self.btn_prev_kill, 1, 0)
        nav_grid.addWidget(self.btn_next_kill, 1, 1)
        cnav_l.addLayout(nav_grid)

        sep_nav = QWidget()
        sep_nav.setFixedHeight(1)
        sep_nav.setStyleSheet("background-color: #252b34;")
        cnav_l.addWidget(sep_nav)

        rl_top = QHBoxLayout()
        rl_top.setSpacing(6)
        lbl_round_lead = QLabel("Round Start")
        lbl_round_lead.setStyleSheet("color: #c8d0dc; font-size: 11.5px; font-weight: 600;")
        self.btn_round_lead_auto = QPushButton("Auto")
        self.btn_round_lead_auto.setProperty("class", "segBtn")
        self.btn_round_lead_auto.setFixedWidth(48)
        self.btn_round_lead_auto.setCursor(Qt.PointingHandCursor)
        self.btn_round_lead_auto.setToolTip(PLAYER_LOCK_ROUND_LEAD_AUTO_TOOLTIP)
        self.btn_round_lead_auto.clicked.connect(self._toggle_round_lead_auto)

        self.lbl_round_lead_val = QLabel("")
        self.lbl_round_lead_val.setProperty("class", "valLbl")
        self.lbl_round_lead_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        rl_top.addWidget(lbl_round_lead)
        rl_top.addWidget(self.btn_round_lead_auto)
        rl_top.addStretch(1)
        rl_top.addWidget(self.lbl_round_lead_val)
        cnav_l.addLayout(rl_top)

        self.sld_round_lead = QSlider(Qt.Horizontal)
        self.sld_round_lead.setRange(PLAYER_LOCK_ROUND_LEAD_MIN, PLAYER_LOCK_ROUND_LEAD_MAX)
        self.sld_round_lead.setValue(self._last_manual_round_lead)
        self.sld_round_lead.setCursor(Qt.PointingHandCursor)
        self.sld_round_lead.setToolTip("Seconds before freeze end to jump into each round. Toggle Auto off to adjust manually.")
        _configure_slider_page_step(self.sld_round_lead)
        _install_unfocused_wheel_guard(self.sld_round_lead)
        self.sld_round_lead.valueChanged.connect(self._on_round_lead_slider)
        cnav_l.addWidget(self.sld_round_lead)

        self.lbl_round_lead_hint = QLabel("")
        self.lbl_round_lead_hint.setProperty("class", "hint")
        cnav_l.addWidget(self.lbl_round_lead_hint)

        self.chk_halftime_skip = _DarkCheckBox("Skip Halftime")
        self.chk_halftime_skip.setToolTip(
            "Skip halftime breaks to the next half. Press any key or click the banner to cancel."
        )
        self.chk_halftime_skip.setChecked(bool(self.overlay.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT)))
        self.chk_halftime_skip.toggled.connect(self._on_player_lock_changed)
        cnav_l.addWidget(self.chk_halftime_skip)
        root.addWidget(card_nav)

        # Card 2: Player Lock & Auto-Skip Rules
        card_lock, clk_l = _make_settings_card("Player Lock")
        self.chk_player_lock = _ToggleSwitch("Enable Player Lock")
        self.chk_player_lock.setToolTip("Lock to selected player and skip to next round after death.")
        self.chk_player_lock.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_player_lock)

        lock_hint = QLabel("Lock camera to player & skip downtime")
        lock_hint.setProperty("class", "hint")
        clk_l.addWidget(lock_hint)

        self.cmb_lock_player = _StyledComboBox()
        self.cmb_lock_player.currentIndexChanged.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.cmb_lock_player)

        sep_rules = QWidget()
        sep_rules.setFixedHeight(1)
        sep_rules.setStyleSheet("background-color: #252b34;")
        clk_l.addWidget(sep_rules)

        death_delay_row = QHBoxLayout()
        death_delay_row.setSpacing(6)
        self.lbl_lock_delay = QLabel("Death Wait")
        self.lbl_lock_delay.setFixedWidth(68)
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
        self.sld_lock_delay.setToolTip("Seconds to wait after the locked player dies before skipping to the next round.")
        self.sld_lock_delay.valueChanged.connect(self._on_player_lock_changed)
        self.lbl_lock_delay_val = QLabel("")
        self.lbl_lock_delay_val.setProperty("class", "valLbl")
        self.lbl_lock_delay_val.setFixedWidth(44)
        self.lbl_lock_delay_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        death_delay_row.addWidget(self.lbl_lock_delay)
        death_delay_row.addWidget(self.sld_lock_delay, 1)
        death_delay_row.addWidget(self.lbl_lock_delay_val)
        clk_l.addLayout(death_delay_row)

        self.lbl_lock_delay_hint = QLabel("")
        self.lbl_lock_delay_hint.setProperty("class", "hint")
        clk_l.addWidget(self.lbl_lock_delay_hint)

        self.chk_save_skip = _DarkCheckBox("Skip Own Save Round")
        self.chk_save_skip.setToolTip(
            "Skip to the next round when the locked player is saving. Press any key or click the banner to cancel."
        )
        self.chk_save_skip.setChecked(bool(self.overlay.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT)))
        self.chk_save_skip.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_save_skip)

        self.chk_enemy_save_skip = _DarkCheckBox("Skip Enemy Save Round")
        self.chk_enemy_save_skip.setToolTip(
            "Skip to the next round when the enemy team is saving. Press any key or click the banner to cancel."
        )
        self.chk_enemy_save_skip.setChecked(
            bool(self.overlay.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT))
        )
        self.chk_enemy_save_skip.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_enemy_save_skip)
        root.addWidget(card_lock)
        root.addStretch(1)

        self.setFixedWidth(286)
        self._refresh_round_lead_ui()
        self._refresh_death_delay_label()
        self.populate_players(self.overlay.players)

    def _current_round_lead_value(self) -> str | int:
        return PLAYER_LOCK_ROUND_LEAD_AUTO if self._round_lead_auto else int(self.sld_round_lead.value())

    def _refresh_round_lead_ui(self):
        active_val = "true" if self._round_lead_auto else "false"
        if self.btn_round_lead_auto.property("active") != active_val:
            self.btn_round_lead_auto.setProperty("active", active_val)
            self.btn_round_lead_auto.style().unpolish(self.btn_round_lead_auto)
            self.btn_round_lead_auto.style().polish(self.btn_round_lead_auto)
        self.sld_round_lead.setEnabled(not self._round_lead_auto)

        if self._round_lead_auto:
            self.lbl_round_lead_val.setText("Auto")
            self.lbl_round_lead_hint.setText("1s before first voice comm (3s fallback)")
        else:
            sec = int(self.sld_round_lead.value())
            if sec == 0:
                self.lbl_round_lead_val.setText("0s (Instant)")
                self.lbl_round_lead_hint.setText("Skip entire freezetime")
            elif sec == PLAYER_LOCK_ROUND_LEAD_MAX:
                self.lbl_round_lead_val.setText(f"{sec}s (No skip)")
                self.lbl_round_lead_hint.setText("Keep full freezetime")
            else:
                self.lbl_round_lead_val.setText(f"{sec}s")
                self.lbl_round_lead_hint.setText(f"Start with {sec}s of freezetime left")

    def _refresh_death_delay_label(self):
        sec = int(self.sld_lock_delay.value())
        if sec == 0:
            self.lbl_lock_delay_val.setText("Instant")
            self.lbl_lock_delay_hint.setText("Skip to next round immediately on death")
        else:
            self.lbl_lock_delay_val.setText(f"{sec}s")
            self.lbl_lock_delay_hint.setText(f"Wait {sec}s after death before skipping")

    def _toggle_round_lead_auto(self):
        self._round_lead_auto = not self._round_lead_auto
        if not self._round_lead_auto:
            self.sld_round_lead.blockSignals(True)
            self.sld_round_lead.setValue(self._last_manual_round_lead)
            self.sld_round_lead.blockSignals(False)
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
                "Load a demo to select player"
                if getattr(self.overlay, "_is_preview", False)
                else "No players found"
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
        )
        self._refresh_round_lead_ui()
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
        self.btn_prev_round.setToolTip("Jump to previous round" if rounds_ok else ("Connect to CS2 to jump" if has_rounds else "No rounds loaded"))
        self.btn_next_round.setToolTip("Jump to next round" if rounds_ok else ("Connect to CS2 to jump" if has_rounds else "No rounds loaded"))
        lock_active = bool(self.chk_player_lock.isChecked() and self.cmb_lock_player.currentData())
        has_kills = lock_active and self.overlay.locked_kill_count() > 0
        kills_ok = has_kills and netcon_ok
        self.btn_prev_kill.setEnabled(kills_ok)
        self.btn_next_kill.setEnabled(kills_ok)
        if not lock_active:
            k_tip_prev = k_tip_next = "Enable Player Lock to jump between kills"
        elif not has_kills:
            k_tip_prev = k_tip_next = "No kills recorded for this player"
        elif not netcon_ok:
            k_tip_prev = k_tip_next = "Connect to CS2 to jump"
        else:
            k_tip_prev = "Jump to previous kill of locked player"
            k_tip_next = "Jump to next kill of locked player"
        self.btn_prev_kill.setToolTip(k_tip_prev)
        self.btn_next_kill.setToolTip(k_tip_next)
        for w in (
            self.lbl_lock_delay,
            self.sld_lock_delay,
            self.lbl_lock_delay_val,
            self.lbl_lock_delay_hint,
            self.chk_save_skip,
            self.chk_enemy_save_skip,
        ):
            w.setEnabled(lock_active)

    def _set_feedback(self, text: str, duration: float = 1.8):
        self._feedback_text = text
        self._feedback_until = time.monotonic() + duration
        self.refresh_info()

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
            self._feedback_text = ""
            self._feedback_until = 0.0
            parts: list[str] = []
            round_info = self.overlay.current_round_info()
            if round_info is not None:
                parts.append(f"Round {round_info[0]} / {round_info[1]}")
            kill_info = self.overlay.current_locked_kill_info()
            if kill_info is not None:
                parts.append(f"Kill {kill_info[0]} / {kill_info[1]}")
            if parts:
                text = "  ·  ".join(parts)
                kind = "live"
            elif getattr(self.overlay, "_is_preview", False):
                text = "Preview Mode"
                kind = "idle"
            else:
                text = "Ready"
                kind = "idle"
        if text != self._last_info_text or kind != self._last_info_kind:
            self._last_info_text = text
            self._last_info_kind = kind
            self.info_lbl.setText(text)
            if kind == "feedback":
                self.info_lbl.setStyleSheet(
                    "background: #2b2217; border: 1px solid #6b4d25; border-radius: 4px; "
                    "padding: 1px 7px; color: #f0b36a; font-size: 10.5px; font-weight: 600;"
                )
            elif kind == "live":
                self.info_lbl.setStyleSheet(
                    "background: #1a2634; border: 1px solid #2d4663; border-radius: 4px; "
                    "padding: 1px 7px; color: #b8d2ef; font-size: 10.5px; font-weight: 600;"
                )
            else:
                self.info_lbl.setStyleSheet(
                    "background: #181b21; border: 1px solid #272d37; border-radius: 4px; "
                    "padding: 1px 7px; color: #8c96a6; font-size: 10.5px; font-weight: 500;"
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
            self._feedback_text = ""
            self._feedback_until = 0.0
            self.refresh_info()
        else:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                self._set_feedback("CS2 not connected")
            elif st == "at_first":
                self._set_feedback("Already at first round")
            elif st == "at_last":
                self._set_feedback("Already at last round")
            else:
                self._set_feedback("No rounds loaded")

    def _on_remote_kill(self, delta: int):
        res = self.overlay.jump_locked_kill(delta)
        if res is not None:
            self._feedback_text = ""
            self._feedback_until = 0.0
            self.refresh_info()
        else:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                self._set_feedback("CS2 not connected")
            else:
                self._set_feedback("No next kill" if delta > 0 else "No previous kill")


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
            QScrollBar:vertical {
                background: #15171a;
                width: 6px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #303640;
                border-radius: 3px;
                min-height: 18px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(7)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        hdr = QLabel("VOICE")
        hdr.setProperty("class", "paneHdr")
        hdr_row.addWidget(hdr)
        self.voice_status_lbl = QLabel("")
        self.voice_status_lbl.setStyleSheet("color: #8c96a6; font-size: 10.5px;")
        self.voice_status_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hdr_row.addWidget(self.voice_status_lbl, 1)
        self.btn_voice_reset = QPushButton("Reset")
        self.btn_voice_reset.setToolTip("Clear all Mute / Solo overrides")
        self.btn_voice_reset.setCursor(Qt.PointingHandCursor)
        self.btn_voice_reset.setStyleSheet(
            "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; padding: 1px 8px; font-size: 10.5px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
            "QPushButton:disabled { background: #16181c; color: #4c535e; border-color: #22262e; }"
        )
        self.btn_voice_reset.clicked.connect(self.overlay.clear_voice_mixer)
        hdr_row.addWidget(self.btn_voice_reset)
        root.addLayout(hdr_row)

        card_comms, ccm_l = _make_settings_card("Comms")
        voice_row = QHBoxLayout()
        voice_row.setSpacing(4)
        self._voice_mode_btns: dict[str, QPushButton] = {}
        for v_mode, v_label, v_tip in (
            ("off", "Off", "Disable demo voice chat"),
            ("team", "Team", "Listen to current POV player and teammates only"),
            ("all", "All", "Listen to all players on both teams"),
        ):
            btn = QPushButton(v_label)
            btn.setProperty("class", "segBtn")
            btn.setToolTip(v_tip)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, m=v_mode: self.overlay.set_voice_mode(m))
            self._voice_mode_btns[v_mode] = btn
            voice_row.addWidget(btn, 1)
        ccm_l.addLayout(voice_row)

        self.chk_voice_hud = _DarkCheckBox("Speaker HUD")
        self.chk_voice_hud.setToolTip("Show on-screen speaker indicator for active voice chat.")
        self.chk_voice_hud.setChecked(bool(self.overlay.cfg.get("voice_hud_enabled", True)))
        self.chk_voice_hud.toggled.connect(lambda val: self.overlay.set_voice_hud_enabled(bool(val)))
        ccm_l.addWidget(self.chk_voice_hud)

        reaction_row = QHBoxLayout()
        reaction_row.setSpacing(4)
        self.chk_voice_reaction = _DarkCheckBox("Kill Reaction")
        self.chk_voice_reaction.setToolTip(
            "Briefly unmute enemies you kill in Team mode to hear their reaction. Disabled while Solo is active."
        )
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
        self.btn_reaction_minus.setStyleSheet(step_css)
        self.btn_reaction_minus.clicked.connect(lambda: self._step_reaction_sec(-1))

        self.spn_voice_reaction_sec = QSpinBox()
        self.spn_voice_reaction_sec.setRange(VOICE_REACTION_SEC_MIN, VOICE_REACTION_SEC_MAX)
        self.spn_voice_reaction_sec.setSuffix("s")
        self.spn_voice_reaction_sec.setButtonSymbols(QSpinBox.NoButtons)
        self.spn_voice_reaction_sec.setAlignment(Qt.AlignCenter)
        self.spn_voice_reaction_sec.setFixedSize(44, 24)
        self.spn_voice_reaction_sec.setKeyboardTracking(False)
        self.spn_voice_reaction_sec.setToolTip("Duration to unmute a killed enemy.")
        self.spn_voice_reaction_sec.setValue(
            int(self.overlay.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT))
        )
        _install_unfocused_wheel_guard(self.spn_voice_reaction_sec)
        self.spn_voice_reaction_sec.valueChanged.connect(self._on_voice_reaction_sec_changed)

        self.btn_reaction_plus = QPushButton("+")
        self.btn_reaction_plus.setFixedSize(24, 24)
        self.btn_reaction_plus.setAutoRepeat(True)
        self.btn_reaction_plus.setCursor(Qt.PointingHandCursor)
        self.btn_reaction_plus.setStyleSheet(step_css)
        self.btn_reaction_plus.clicked.connect(lambda: self._step_reaction_sec(1))

        reaction_row.addWidget(self.btn_reaction_minus)
        reaction_row.addWidget(self.spn_voice_reaction_sec)
        reaction_row.addWidget(self.btn_reaction_plus)
        ccm_l.addLayout(reaction_row)
        root.addWidget(card_comms)

        card_mixer, cmx_l = _make_settings_card("Player Mixer")
        cmx_l.setSpacing(4)
        self._col_hdr_w = QWidget()
        col_hdr_row = QHBoxLayout(self._col_hdr_w)
        col_hdr_row.setContentsMargins(2, 0, 4, 0)
        col_hdr_row.setSpacing(5)
        lbl_pl_col = QLabel("Player")
        lbl_pl_col.setStyleSheet("color: #6b7380; font-size: 10px; font-weight: 600;")
        col_hdr_row.addWidget(lbl_pl_col, 1)
        for ch_txt, ch_tip in (("M", "Mute"), ("S", "Solo")):
            ch_lbl = QLabel(ch_txt)
            ch_lbl.setFixedWidth(22)
            ch_lbl.setAlignment(Qt.AlignCenter)
            ch_lbl.setToolTip(ch_tip)
            ch_lbl.setStyleSheet("color: #6b7380; font-size: 10px; font-weight: 700;")
            col_hdr_row.addWidget(ch_lbl)
        cmx_l.addWidget(self._col_hdr_w)

        self.voice_scroll = QScrollArea()
        self.voice_scroll.setObjectName("voiceMixerScroll")
        self.voice_scroll.setWidgetResizable(True)
        self.voice_scroll.setFrameShape(QFrame.NoFrame)
        self.voice_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.voice_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.voice_scroll.setFixedHeight(276)
        self._mixer_body = QWidget()
        self._mixer_body.setObjectName("voiceMixerBody")
        self._mixer_layout = QVBoxLayout(self._mixer_body)
        self._mixer_layout.setContentsMargins(0, 1, 2, 1)
        self._mixer_layout.setSpacing(2)
        self.voice_scroll.setWidget(self._mixer_body)
        cmx_l.addWidget(self.voice_scroll)
        root.addWidget(card_mixer, 1)

        self.setFixedWidth(276)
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
                "Load a demo to use Voice Mixer"
                if getattr(self.overlay, "_is_preview", False)
                else "No players found"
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
            ("COUNTER-TERRORISTS", "#7ab3ea", ct_list),
            ("TERRORISTS", "#e3b859", t_list),
            ("OTHER", "#8c96a6", other_list),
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
                name_font = QFont("Segoe UI")
                name_font.setPixelSize(11)
                name_font.setWeight(QFont.DemiBold)
                name_lbl.setFont(name_font)
                elided_name = QFontMetrics(name_font).elidedText(raw_name, Qt.ElideRight, 168)
                name_lbl.setText(elided_name)
                if elided_name != raw_name:
                    name_lbl.setToolTip(raw_name)
                row_l.addWidget(name_lbl, 1)

                btn_m = QPushButton("M")
                btn_m.setFixedSize(22, 18)
                btn_m.setCursor(Qt.PointingHandCursor)
                btn_m.setToolTip("Mute player")
                btn_m.clicked.connect(lambda _=False, pid=p_idx: self.overlay.toggle_voice_mute(pid))
                row_l.addWidget(btn_m)

                btn_s = QPushButton("S")
                btn_s.setFixedSize(22, 18)
                btn_s.setCursor(Qt.PointingHandCursor)
                btn_s.setToolTip("Solo player (hear soloed players only)")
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
            "Show on-screen speaker indicator for active voice chat."
            if voice_on
            else "Enable Team or All voice mode to use Speaker HUD."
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
            status_parts.append(f"Solo: {len(solo)}")
        if muted:
            status_parts.append(f"Muted: {len(muted)}")
        if reaction_map:
            status_parts.append(f"Reaction: {len(reaction_map)}")
        self.voice_status_lbl.setText(" · ".join(status_parts))

        m_off_css = (
            "QPushButton { background: #1f2329; border: 1px solid #303640; border-radius: 3px; "
            "color: #7c8594; font-size: 10px; font-weight: 600; padding: 0px; }"
            "QPushButton:hover { background: #282d35; border-color: #487bb0; color: #dcdfe4; }"
        )
        m_on_css = (
            "QPushButton { background: #9e343b; border: 1px solid #d45b63; border-radius: 3px; "
            "color: #ffffff; font-size: 10px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #b43c44; }"
        )
        s_off_css = m_off_css
        s_on_css = (
            "QPushButton { background: #a87b22; border: 1px solid #e0b048; border-radius: 3px; "
            "color: #ffffff; font-size: 10px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #bf8d28; }"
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
            btn_m.setStyleSheet(m_on_css if p_idx in muted else m_off_css)
            btn_s.setStyleSheet(s_on_css if p_idx in solo else s_off_css)
            _sync_interactive_cursor(btn_m)
            _sync_interactive_cursor(btn_s)
