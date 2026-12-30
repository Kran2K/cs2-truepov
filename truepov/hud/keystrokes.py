from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen

from truepov.config import (
    KEY_A,
    KEY_CTRL,
    KEY_D,
    KEY_LMB,
    KEY_RMB,
    KEY_S,
    KEY_SHIFT,
    KEY_SPACE,
    KEY_W,
    KEYSTROKE_STYLE_DEFAULT,
    VK_TAB,
)
from truepov.hud.base import _DraggableHudOverlay
from truepov.i18n import hud_font_families, t
from truepov.win32 import user32

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

class KeystrokeOverlay(_DraggableHudOverlay):
    BASE_W = 248
    BASE_H = 108
    STYLE_DIMS: dict[str, tuple[int, int]] = {
        "classic": (248, 108),
        "mouse": (252, 108),
        "wide": (276, 72),
        "compact": (130, 100),
        "stacked": (136, 132),
        "minimal": (136, 104),
    }
    _WASD_BASE: tuple[tuple[QRectF, str, int, float], ...] = (
        (QRectF(90.0, 4.0, 34.0, 34.0), "W", KEY_W, 13.0),
        (QRectF(4.0, 42.0, 44.0, 34.0), "SHIFT", KEY_SHIFT, 9.5),
        (QRectF(52.0, 42.0, 34.0, 34.0), "A", KEY_A, 13.0),
        (QRectF(90.0, 42.0, 34.0, 34.0), "S", KEY_S, 13.0),
        (QRectF(128.0, 42.0, 34.0, 34.0), "D", KEY_D, 13.0),
        (QRectF(4.0, 80.0, 44.0, 24.0), "CTRL", KEY_CTRL, 9.5),
        (QRectF(52.0, 80.0, 110.0, 24.0), "SPACE", KEY_SPACE, 9.5),
    )
    _STYLE_KEYS: dict[str, tuple[tuple[QRectF, str, int, float], ...]] = {
        "classic": _WASD_BASE + (
            (QRectF(168.0, 62.0, 36.0, 42.0), "LMB", KEY_LMB, 9.5),
            (QRectF(208.0, 62.0, 36.0, 42.0), "RMB", KEY_RMB, 9.5),
        ),
        "mouse": _WASD_BASE,
        "wide": (
            (QRectF(4.0, 4.0, 44.0, 30.0), "SHIFT", KEY_SHIFT, 9.0),
            (QRectF(4.0, 38.0, 44.0, 30.0), "CTRL", KEY_CTRL, 9.0),
            (QRectF(88.0, 4.0, 32.0, 30.0), "W", KEY_W, 12.5),
            (QRectF(52.0, 38.0, 32.0, 30.0), "A", KEY_A, 12.5),
            (QRectF(88.0, 38.0, 32.0, 30.0), "S", KEY_S, 12.5),
            (QRectF(124.0, 38.0, 32.0, 30.0), "D", KEY_D, 12.5),
            (QRectF(164.0, 4.0, 52.0, 30.0), "LMB", KEY_LMB, 9.5),
            (QRectF(220.0, 4.0, 52.0, 30.0), "RMB", KEY_RMB, 9.5),
            (QRectF(164.0, 38.0, 108.0, 30.0), "SPACE", KEY_SPACE, 9.5),
        ),
        "compact": (
            (QRectF(4.0, 4.0, 38.0, 30.0), "LMB", KEY_LMB, 9.0),
            (QRectF(46.0, 4.0, 38.0, 30.0), "W", KEY_W, 12.5),
            (QRectF(88.0, 4.0, 38.0, 30.0), "RMB", KEY_RMB, 9.0),
            (QRectF(4.0, 38.0, 38.0, 30.0), "A", KEY_A, 12.5),
            (QRectF(46.0, 38.0, 38.0, 30.0), "S", KEY_S, 12.5),
            (QRectF(88.0, 38.0, 38.0, 30.0), "D", KEY_D, 12.5),
            (QRectF(4.0, 72.0, 38.0, 24.0), "SHIFT", KEY_SHIFT, 8.0),
            (QRectF(46.0, 72.0, 38.0, 24.0), "SPACE", KEY_SPACE, 8.0),
            (QRectF(88.0, 72.0, 38.0, 24.0), "CTRL", KEY_CTRL, 8.0),
        ),
        "stacked": (
            (QRectF(48.0, 4.0, 40.0, 34.0), "W", KEY_W, 13.0),
            (QRectF(4.0, 42.0, 40.0, 34.0), "A", KEY_A, 13.0),
            (QRectF(48.0, 42.0, 40.0, 34.0), "S", KEY_S, 13.0),
            (QRectF(92.0, 42.0, 40.0, 34.0), "D", KEY_D, 13.0),
            (QRectF(4.0, 80.0, 62.0, 24.0), "LMB", KEY_LMB, 9.5),
            (QRectF(70.0, 80.0, 62.0, 24.0), "RMB", KEY_RMB, 9.5),
            (QRectF(4.0, 108.0, 128.0, 20.0), "SPACE", KEY_SPACE, 9.0),
        ),
        "minimal": (
            (QRectF(48.0, 4.0, 40.0, 34.0), "W", KEY_W, 13.0),
            (QRectF(4.0, 42.0, 40.0, 34.0), "A", KEY_A, 13.0),
            (QRectF(48.0, 42.0, 40.0, 34.0), "S", KEY_S, 13.0),
            (QRectF(92.0, 42.0, 40.0, 34.0), "D", KEY_D, 13.0),
            (QRectF(4.0, 80.0, 34.0, 20.0), "SHIFT", KEY_SHIFT, 8.0),
            (QRectF(42.0, 80.0, 52.0, 20.0), "SPACE", KEY_SPACE, 8.5),
            (QRectF(98.0, 80.0, 34.0, 20.0), "CTRL", KEY_CTRL, 8.0),
        ),
    }
    REL_X_KEY = "keys_rel_x"
    REL_Y_KEY = "keys_rel_y"
    SCALE_KEY = "keys_scale"
    ENABLED_KEY = "keys_enabled"
    HUD_TITLE = "Keystrokes"
    HUD_TITLE_KEY = "hud.title.keystrokes"

    def __init__(self, overlay: "TruePovOverlay"):
        self.display_mask = 0
        super().__init__(overlay)

    def _style(self) -> str:
        st = str(self.overlay.cfg.get("keys_style", KEYSTROKE_STYLE_DEFAULT))
        return st if st in self.STYLE_DIMS else KEYSTROKE_STYLE_DEFAULT

    def _logical_width(self) -> float:
        return float(self.STYLE_DIMS[self._style()][0])

    def _logical_height(self) -> float:
        return float(self.STYLE_DIMS[self._style()][1])

    def _draw_keycap(
        self,
        painter: QPainter,
        rect: QRectF,
        label: str,
        active: bool,
        overlap_alert: bool,
        bg_alpha: int,
        font_px: float = 13.0,
        s: float = 1.0,
    ):
        if overlap_alert:
            fill = QColor(178, 72, 74, 235)
            border = QColor(216, 112, 112, 240)
            text_col = QColor("#f4f7fb")
        elif active:
            fill = QColor(55, 102, 152, 238)
            border = QColor(92, 146, 204, 240)
            text_col = QColor("#f4f7fb")
        else:
            fill = QColor(21, 23, 26, bg_alpha)
            border = QColor(54, 60, 71, min(230, bg_alpha + 45))
            text_col = QColor("#b8c2d0")

        painter.setBrush(fill)
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 4.0, 4.0)

        if not active and not overlap_alert:
            painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
            painter.drawLine(
                QPointF(rect.left() + 3.0, rect.top() + 1.5),
                QPointF(rect.right() - 3.0, rect.top() + 1.5),
            )

        self._draw_hud_text(painter, rect, Qt.AlignCenter, label, font_px, QFont.DemiBold, text_col, s, tight_vcenter=True)

    def _draw_mouse_graphic(
        self,
        painter: QPainter,
        rect: QRectF,
        lmb_active: bool,
        rmb_active: bool,
        bg_alpha: int,
        s: float,
    ):
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        cx = x + w * 0.5
        split_y = y + h * 0.44

        mouse_path = QPainterPath()
        mouse_path.moveTo(cx, y)
        mouse_path.cubicTo(x + w * 0.86, y, x + w, y + h * 0.14, x + w, y + h * 0.36)
        mouse_path.lineTo(x + w, y + h * 0.64)
        mouse_path.cubicTo(x + w, y + h * 0.90, x + w * 0.80, y + h, cx, y + h)
        mouse_path.cubicTo(x + w * 0.20, y + h, x, y + h * 0.90, x, y + h * 0.64)
        mouse_path.lineTo(x, y + h * 0.36)
        mouse_path.cubicTo(x, y + h * 0.14, x + w * 0.14, y, cx, y)
        mouse_path.closeSubpath()

        base_fill = QColor(21, 23, 26, bg_alpha)
        base_border = QColor(54, 60, 71, min(230, bg_alpha + 45))
        active_fill = QColor(55, 102, 152, 238)
        active_border = QColor(92, 146, 204, 240)

        painter.save()
        painter.setClipPath(mouse_path)
        painter.fillRect(rect, base_fill)
        painter.fillRect(QRectF(x, y, w * 0.5, split_y - y), active_fill if lmb_active else base_fill)
        painter.fillRect(QRectF(cx, y, w * 0.5, split_y - y), active_fill if rmb_active else base_fill)

        painter.setPen(QPen(base_border, 1.0))
        painter.drawLine(QPointF(x, split_y), QPointF(x + w, split_y))
        painter.drawLine(QPointF(cx, y), QPointF(cx, split_y))
        painter.restore()

        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(active_border if (lmb_active or rmb_active) else base_border, 1.15))
        painter.drawPath(mouse_path)

        wheel_rect = QRectF(cx - 3.2, y + h * 0.13, 6.4, 14.0)
        painter.setBrush(QColor(28, 32, 38, 240))
        painter.setPen(QPen(QColor(72, 80, 94, 210), 0.9))
        painter.drawRoundedRect(wheel_rect, 3.0, 3.0)

        l_col = QColor("#f4f7fb") if lmb_active else QColor("#b8c2d0")
        r_col = QColor("#f4f7fb") if rmb_active else QColor("#b8c2d0")
        self._draw_hud_text(
            painter,
            QRectF(x + 2.0, y + h * 0.13, w * 0.5 - 6.0, split_y - (y + h * 0.13)),
            Qt.AlignCenter,
            "L",
            10.0,
            QFont.DemiBold,
            l_col,
            s,
            tight_vcenter=True,
        )
        self._draw_hud_text(
            painter,
            QRectF(cx + 4.0, y + h * 0.13, w * 0.5 - 6.0, split_y - (y + h * 0.13)),
            Qt.AlignCenter,
            "R",
            10.0,
            QFont.DemiBold,
            r_col,
            s,
            tight_vcenter=True,
        )

    def paintEvent(self, event):
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.edit_mode:
            return

        style = self._style()
        w_log = self._logical_width()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        s = self.width() / max(1.0, w_log)
        painter.scale(s, s)

        mask = self.display_mask
        hud_alpha = float(self.overlay.cfg.get("hud_alpha", 0.60))
        bg_alpha = max(30, min(240, int(round(255 * hud_alpha))))
        ad_overlap = bool(self.overlay.cfg.get("strafe_enabled", True)) and (
            (mask & (KEY_A | KEY_D)) == (KEY_A | KEY_D)
        )

        for rect, label, bit, font_px in self._STYLE_KEYS[style]:
            is_ad = bit in (KEY_A, KEY_D)
            self._draw_keycap(
                painter,
                rect,
                label,
                bool(mask & bit),
                ad_overlap if is_ad else False,
                bg_alpha,
                font_px,
                s,
            )

        if style == "mouse":
            self._draw_mouse_graphic(
                painter,
                QRectF(176.0, 26.0, 70.0, 78.0),
                bool(mask & KEY_LMB),
                bool(mask & KEY_RMB),
                bg_alpha,
                s,
            )

        if self.overlay.edit_mode and not self.overlay.has_keystrokes and not self.overlay._is_preview:
            nd_txt = t("hud.keystrokes.no_data")
            nf = QFont()
            nf.setFamilies(hud_font_families())
            nf.setPixelSize(max(6, int(round(7.5 * s))))
            nd_w = min(max(58.0, QFontMetricsF(nf).horizontalAdvance(nd_txt) / max(0.01, s) + 10.0), max(58.0, w_log - 24.0))
            pill = QRectF(4.0, self._logical_height() - 14.0, nd_w, 12.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(18, 20, 24, 215))
            painter.drawRoundedRect(pill, 3.0, 3.0)
            self._draw_hud_text(painter, pill, Qt.AlignCenter, nd_txt, 7.5, QFont.Normal, QColor("#e5a95c"), s, fit_width=True)

        self._draw_edit_chrome(
            painter,
            s,
            title_rect=QRectF(w_log - 62.0, 3.0, 58.0, 12.5),
            title_align=Qt.AlignCenter,
            title_pill=True,
        )
