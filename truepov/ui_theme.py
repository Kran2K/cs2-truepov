from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QProxyStyle,
    QSlider,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from truepov.win32 import _sync_interactive_cursor

# Shared dark-surface palette tokens
BG_BASE = "#15171a"
BG_CHROME = "#1a1e24"
BG_CARD = "#1b1f25"
BG_INSET = "#14171c"
BG_INPUT = "#16191e"
BG_ELEVATED = "#1f2329"
BG_ELEVATED_HOVER = "#282d35"

BORDER_SUBTLE = "#262c35"
BORDER_CARD = "#272d37"
BORDER_CONTROL = "#303640"
BORDER_HOVER = "#487bb0"
BORDER_FOCUS = "#8cc4ff"

ACCENT = "#335d8a"
ACCENT_BORDER = "#487bb0"
ACCENT_HOVER = "#3d6da1"
ACCENT_PRESSED = "#284a6e"

TEXT_PRIMARY = "#dcdfe4"
TEXT_STRONG = "#eef2f7"
TEXT_SECONDARY = "#b8c2d0"
TEXT_MUTED = "#8c96a6"
TEXT_DIM = "#6d7785"
TEXT_DISABLED = "#58606d"

STATUS_OK = "#4cc38a"
STATUS_WARN = "#e5a95c"
STATUS_ERROR = "#d87070"

SCROLLBAR_CSS = """
QScrollBar:vertical {
    background: #15171a;
    width: 7px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background: #303640;
    border-radius: 3px;
    min-height: 20px;
}
QScrollBar::handle:vertical:hover {
    background: #444d5c;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0px;
}
QScrollBar:horizontal {
    background: #15171a;
    height: 7px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background: #303640;
    border-radius: 3px;
    min-width: 20px;
}
QScrollBar::handle:horizontal:hover {
    background: #444d5c;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
    width: 0px;
}
"""


class FastTooltipStyle(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.SH_ToolTip_WakeUpDelay:
            return 100
        return super().styleHint(hint, option, widget, returnData)


class DarkCheckBox(QCheckBox):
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
        w = 16 + (7 + tw if tw else 0) + 4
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
            fill = QColor(ACCENT_PRESSED) if pressed else (QColor("#3a699b") if hovered else QColor(ACCENT))
            border = QColor(BORDER_FOCUS) if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
        else:
            fill = QColor("#121519") if pressed else (QColor("#1b2027") if hovered else QColor(BG_INPUT))
            border = QColor(BORDER_FOCUS) if focused else (QColor("#6994c2") if hovered else QColor("#4a5363"))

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
            p.setPen(QColor(TEXT_PRIMARY) if enabled else QColor(TEXT_DISABLED))
            p.drawText(
                QRectF(bx + box_sz + 7.0, 0.0, max(0.0, self.width() - (bx + box_sz + 8.0)), float(self.height())),
                Qt.AlignLeft | Qt.AlignVCenter,
                txt,
            )


class ToggleSwitch(QCheckBox):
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
            t_fill = QColor(ACCENT_PRESSED) if pressed else (QColor("#3a699b") if hovered else QColor(ACCENT))
            t_border = QColor(BORDER_FOCUS) if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
            knob_col = QColor("#f4f7fb")
        else:
            t_fill = QColor("#121519") if pressed else (QColor("#1a1f26") if hovered else QColor(BG_INSET))
            t_border = QColor(BORDER_FOCUS) if focused else (QColor("#6994c2") if hovered else QColor("#454e5e"))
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
            p.setPen(
                QColor("#e6ebf2")
                if (enabled and checked)
                else (QColor(TEXT_PRIMARY) if enabled else QColor(TEXT_DISABLED))
            )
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


def install_unfocused_wheel_guard(widget: QWidget):
    global _unfocused_wheel_filter
    if _unfocused_wheel_filter is None:
        _unfocused_wheel_filter = _IgnoreUnfocusedWheelFilter(QApplication.instance())
    widget.setFocusPolicy(Qt.StrongFocus)
    widget.installEventFilter(_unfocused_wheel_filter)


def configure_slider_page_step(sld: QSlider):
    span = max(1, sld.maximum() - sld.minimum())
    sld.setPageStep(1 if span <= 25 else max(1, span // 10))


class StyledComboBox(QComboBox):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        install_unfocused_wheel_guard(self)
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


def make_settings_card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setProperty("class", "card")
    cl = QVBoxLayout(card)
    cl.setContentsMargins(10, 8, 10, 8)
    cl.setSpacing(6)
    card.title_label = None  # type: ignore[attr-defined]
    if title is not None:
        tl = QLabel(title)
        tl.setProperty("class", "cardTitle")
        cl.addWidget(tl)
        card.title_label = tl  # type: ignore[attr-defined]
    return card, cl
