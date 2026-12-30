from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from truepov.config import VK_TAB
from truepov.i18n import hud_font_families, t, ui_font_families
from truepov.win32 import (
    _apply_win32_overlay_styles,
    _configure_overlay_window,
    _reference_rect,
    find_cs2_client_rect,
    user32,
)

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay


def measure_hud_text(text: str, pt_size: float, weight: QFont.Weight, scale: float) -> float:
    f = QFont()
    f.setFamilies(hud_font_families())
    f.setWeight(weight)
    f.setPixelSize(max(6, int(round(pt_size * scale))))
    return QFontMetricsF(f).horizontalAdvance(text) / max(0.01, scale)


def draw_mini_kill_skull(
    painter: QPainter,
    cx: float,
    cy: float,
    *,
    alpha: int = 255,
    cranium_w: float = 6.2,
    cranium_h: float = 4.8,
    jaw_w: float = 3.3,
    pen_w: float = 1.4,
) -> None:
    cranium = QPainterPath()
    cranium.addEllipse(QRectF(cx - cranium_w * 0.5, cy - cranium_h * 0.5 - 1.0, cranium_w, cranium_h))
    jaw = QPainterPath()
    jaw.addRoundedRect(QRectF(cx - jaw_w * 0.5, cy + 0.5, jaw_w, 2.5), 0.8, 0.8)
    skull = cranium.united(jaw)
    painter.setPen(
        QPen(
            QColor(14, 16, 19, max(20, int(round(alpha * 0.92)))),
            pen_w,
            Qt.SolidLine,
            Qt.RoundCap,
            Qt.RoundJoin,
        )
    )
    painter.setBrush(QColor(238, 78, 84, alpha))
    painter.drawPath(skull)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(18, 20, 24, max(20, int(round(alpha * 0.96)))))
    painter.drawEllipse(QPointF(cx - 1.15, cy - 0.95), 0.85, 0.85)
    painter.drawEllipse(QPointF(cx + 1.15, cy - 0.95), 0.85, 0.85)


class _DraggableHudOverlay(QWidget):
    BASE_W = 240
    BASE_H = 120
    REL_X_KEY = ""
    REL_Y_KEY = ""
    SCALE_KEY = ""
    ENABLED_KEY = ""
    HUD_TITLE = ""
    HUD_TITLE_KEY = ""

    def _hud_title(self) -> str:
        return t(self.HUD_TITLE_KEY) if self.HUD_TITLE_KEY else self.HUD_TITLE

    def __init__(self, overlay: "TruePovOverlay"):
        super().__init__()
        self.overlay = overlay
        self._drag_mode: str | None = None
        self._drag_origin = None
        self._drag_ref_rect: tuple[int, int, int, int] | None = None
        self._resize_start_pos = None
        self._resize_start_w = self.BASE_W
        self._resize_start_scale = 1.0
        self._wheel_accum: float = 0.0

        _configure_overlay_window(self)
        self.apply_scale()

    def _clear_drag_state(self):
        self._drag_mode = None
        self._drag_origin = None
        self._drag_ref_rect = None
        self._resize_start_pos = None

    def _is_tab_hidden(self) -> bool:
        return bool(
            not self.overlay.edit_mode
            and self.overlay._cs2_foreground
            and (user32.GetAsyncKeyState(VK_TAB) & 0x8000)
        )

    def is_enabled(self) -> bool:
        return bool(self.overlay.cfg.get(self.ENABLED_KEY, True))

    def _logical_width(self) -> float:
        return float(self.BASE_W)

    def _logical_height(self) -> float:
        return float(self.BASE_H)

    def _scale(self) -> float:
        return max(0.50, min(1.80, float(self.overlay.cfg.get(self.SCALE_KEY, 1.0))))

    def _effective_scale(self) -> float:
        lw = max(1.0, self._logical_width())
        lh = max(1.0, self._logical_height())
        return max(self._scale(), 80.0 / lw, 40.0 / lh)

    def apply_scale(self):
        lw = max(1.0, self._logical_width())
        lh = max(1.0, self._logical_height())
        eff_s = self._effective_scale()
        w = int(round(lw * eff_s))
        h = int(round(lh * eff_s))
        if self.width() != w or self.height() != h:
            self.resize(w, h)

    def _ref_rect(self) -> tuple[int, int, int, int]:
        return _reference_rect()

    def update_placement(self, cs_rect: tuple[int, int, int, int, bool] | None = None):
        cx, cy, cw, ch = cs_rect[:4] if cs_rect else self._ref_rect()
        self.apply_scale()
        px = int(round(cx + cw * float(self.overlay.cfg[self.REL_X_KEY])))
        py = int(round(cy + ch * float(self.overlay.cfg[self.REL_Y_KEY])))
        px = max(cx, min(px, cx + max(0, cw - self.width())))
        py = max(cy, min(py, cy + max(0, ch - self.height())))
        if self.x() != px or self.y() != py:
            self.move(px, py)

    def sync_edit_mode(self, edit: bool):
        was_visible = self.isVisible()
        if not edit:
            self._clear_drag_state()
        self.setWindowFlag(Qt.WindowTransparentForInput, not edit)
        if edit:
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.unsetCursor()
        if not self.is_enabled():
            self.hide()
            return
        if edit:
            self.update_placement(find_cs2_client_rect())
            self.show()
            _apply_win32_overlay_styles(int(self.winId()), click_through=False)
            self.update()
        elif was_visible and not self.overlay._is_preview and self.overlay._cs2_foreground:
            self.show()
            _apply_win32_overlay_styles(int(self.winId()), click_through=True)
            self.update()
        else:
            self.hide()

    def _is_in_resize_zone(self, pos: QPointF) -> bool:
        margin = max(20.0, 20.0 * self._scale())
        return pos.x() >= self.width() - margin and pos.y() >= self.height() - margin

    def _update_edit_cursor(self, pos: QPointF):
        if not self.overlay.edit_mode:
            return
        self.setCursor(Qt.SizeFDiagCursor if self._is_in_resize_zone(pos) else Qt.SizeAllCursor)

    def enterEvent(self, event):
        if self.overlay.edit_mode:
            self._update_edit_cursor(event.position())
        super().enterEvent(event)

    def mousePressEvent(self, event):
        if self.overlay.edit_mode and event.button() == Qt.LeftButton:
            self._drag_ref_rect = self._ref_rect()
            if self._is_in_resize_zone(event.position()):
                self._drag_mode = "resize"
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_w = self.width()
                self._resize_start_scale = self._scale()
            else:
                self._drag_mode = "move"
                self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if not self.overlay.edit_mode:
            self._clear_drag_state()
            return
        if self._drag_mode is not None and not (event.buttons() & Qt.LeftButton):
            self._clear_drag_state()
            self._update_edit_cursor(event.position())
            return
        if self._drag_mode == "move" and self._drag_origin is not None:
            cx, cy, cw, ch = self._drag_ref_rect or self._ref_rect()
            raw_pos = event.globalPosition().toPoint() - self._drag_origin
            nx = max(cx, min(raw_pos.x(), cx + max(0, cw - self.width())))
            ny = max(cy, min(raw_pos.y(), cy + max(0, ch - self.height())))
            self.move(nx, ny)
            self.overlay.cfg[self.REL_X_KEY] = (nx - cx) / max(1, cw)
            self.overlay.cfg[self.REL_Y_KEY] = (ny - cy) / max(1, ch)
        elif self._drag_mode == "resize" and self._resize_start_pos is not None:
            gp = event.globalPosition().toPoint()
            dx_s = (gp.x() - self._resize_start_pos.x()) / max(1.0, self._logical_width())
            dy_s = (gp.y() - self._resize_start_pos.y()) / max(1.0, self._logical_height())
            ds = dx_s if abs(dx_s) >= abs(dy_s) else dy_s
            self._set_scale(self._resize_start_scale + ds)
        else:
            self._update_edit_cursor(event.position())

    def _set_scale(self, raw_scale: float):
        self.overlay.cfg[self.SCALE_KEY] = max(0.50, min(1.80, round(raw_scale, 2)))
        self.update_placement()
        self.overlay.settings_win.refresh_labels()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            had_drag = self._drag_mode is not None
            self._clear_drag_state()
            if had_drag:
                self.overlay._save_cfg_debounced()
        if self.overlay.edit_mode:
            self._update_edit_cursor(event.position())

    def focusOutEvent(self, event):
        self._clear_drag_state()
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._clear_drag_state()
        super().hideEvent(event)

    def wheelEvent(self, event):
        if not self.overlay.edit_mode:
            return
        dy = event.angleDelta().y()
        if dy == 0:
            return
        self._wheel_accum += dy / 120.0
        step = self._wheel_accum * 0.08
        if abs(step) < 0.01:
            return
        self._wheel_accum = 0.0
        self._set_scale(self._scale() + step)
        self.overlay._save_cfg_debounced()

    def _draw_hud_text(
        self,
        painter: QPainter,
        rect: QRectF,
        align: Qt.AlignmentFlag,
        text: str,
        px: float,
        weight: QFont.Weight,
        color: QColor,
        s: float,
        tight_vcenter: bool = False,
        fit_width: bool = False,
    ):
        s = max(0.01, s)
        painter.save()
        painter.scale(1.0 / s, 1.0 / s)
        f = QFont()
        f.setFamilies(hud_font_families())
        f.setWeight(weight)
        px_eff = max(5, int(round(px * s)))
        f.setPixelSize(px_eff)
        f.setStyleStrategy(QFont.PreferAntialias)
        s_rect = QRectF(rect.x() * s, rect.y() * s, rect.width() * s, rect.height() * s)
        draw_text = text
        if fit_width and s_rect.width() > 4.0:
            fm_fit = QFontMetricsF(f)
            adv = fm_fit.horizontalAdvance(draw_text)
            if adv > s_rect.width():
                min_px = max(5, int(round(px * 0.78 * s)))
                scaled_px = max(min_px, int(math.floor(px_eff * (s_rect.width() / max(1.0, adv)))))
                f.setPixelSize(scaled_px)
                fm_fit = QFontMetricsF(f)
                if fm_fit.horizontalAdvance(draw_text) > s_rect.width():
                    draw_text = fm_fit.elidedText(draw_text, Qt.ElideRight, s_rect.width())
        if tight_vcenter:
            fm = QFontMetricsF(f)
            tb = fm.tightBoundingRect(draw_text)
            v_off = -tb.center().y() - (fm.ascent() - fm.descent()) / 2.0
            s_rect = s_rect.translated(0.0, v_off)
        painter.setFont(f)
        painter.setPen(color)
        painter.drawText(s_rect, align, draw_text)
        painter.restore()

    def _draw_edit_chrome(
        self,
        painter: QPainter,
        s: float,
        title_rect: QRectF | None = None,
        title_align: Qt.AlignmentFlag = Qt.AlignHCenter | Qt.AlignTop,
        title_pill: bool = False,
    ):
        if not self.overlay.edit_mode:
            return
        w = self._logical_width()
        h = self._logical_height()
        frame_rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode_DestinationOver)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(15, 18, 24, 24))
        painter.drawRoundedRect(frame_rect, 4.0, 4.0)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.setPen(QPen(QColor(72, 123, 176, 200), 1.2 / s))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(frame_rect, 4.0, 4.0)

        hud_title = self._hud_title()
        if hud_title:
            t_rect = QRectF(title_rect) if title_rect is not None else QRectF(0.0, 2.0, float(w), 12.0)
            if title_pill:
                tf = QFont()
                tf.setFamilies(hud_font_families())
                tf.setWeight(QFont.DemiBold)
                tf.setPixelSize(max(6, int(round(9.0 * s))))
                tw = QFontMetricsF(tf).horizontalAdvance(hud_title) / max(0.01, s)
                need_w = min(max(t_rect.width(), tw + 10.0), max(24.0, w - 8.0))
                if t_rect.x() > w * 0.5:
                    right_edge = min(w - 4.0, t_rect.right())
                    t_rect = QRectF(max(4.0, right_edge - need_w), t_rect.y(), need_w, t_rect.height())
                else:
                    t_rect = QRectF(t_rect.x(), t_rect.y(), min(need_w, max(24.0, w - t_rect.x() - 4.0)), t_rect.height())
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(18, 20, 24, 215))
                painter.drawRoundedRect(t_rect, 3.0, 3.0)
            self._draw_hud_text(
                painter,
                t_rect,
                title_align,
                hud_title,
                9.0,
                QFont.DemiBold,
                QColor("#b8c6d8"),
                s,
                fit_width=True,
            )

        grip = QRectF(w - 18.0, h - 18.0, 16.0, 16.0)
        painter.setBrush(QColor(31, 35, 41, 230))
        painter.setPen(QPen(QColor(72, 123, 176, 200), 1.0 / s))
        painter.drawRoundedRect(grip, 4.0, 4.0)
        gf = QFont()
        gf.setFamilies(ui_font_families())
        gf.setWeight(QFont.Bold)
        gf.setPixelSize(10)
        painter.setFont(gf)
        painter.setPen(QColor("#dcdfe4"))
        painter.drawText(grip, Qt.AlignCenter, "↘")
        painter.restore()
