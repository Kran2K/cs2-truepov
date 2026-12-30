from __future__ import annotations

from typing import TYPE_CHECKING, assert_never

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF

from truepov.config import MA_NOACTIVATE, WM_MOUSEACTIVATE
from truepov.hud.base import _DraggableHudOverlay
from truepov.i18n import t
from truepov.models import DeathSkip, FinalRoundPause, HalftimeSkip, SaveSkip, SkipBanner
from truepov.win32 import (
    _apply_win32_overlay_styles,
    _extract_win32_msg,
    find_cs2_client_rect,
)

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

class SkipBannerOverlay(_DraggableHudOverlay):
    BASE_W = 200
    BASE_H = 54
    REL_X_KEY = "skip_banner_rel_x"
    REL_Y_KEY = "skip_banner_rel_y"
    SCALE_KEY = "skip_banner_scale"
    ENABLED_KEY = "skip_banner_enabled"
    HUD_TITLE = "Skip Banner"
    HUD_TITLE_KEY = "settings.hud.skip_banner"

    def __init__(self, overlay: "TruePovOverlay"):
        self.active_skip: SkipBanner | None = None
        self._hovered: bool = False
        super().__init__(overlay)
        self.setWindowFlag(Qt.WindowTransparentForInput, False)
        self.setCursor(Qt.PointingHandCursor)

    def sync_edit_mode(self, edit_mode: bool):
        if not edit_mode:
            self._clear_drag_state()
        self._hovered = False
        self.setWindowFlag(Qt.WindowTransparentForInput, False)
        self.setCursor(Qt.SizeAllCursor if edit_mode else Qt.PointingHandCursor)
        if not self.is_enabled():
            self.hide()
            return
        if edit_mode:
            self.update_placement(find_cs2_client_rect())
            self.show()
            _apply_win32_overlay_styles(int(self.winId()), click_through=False, no_activate=False)
            self.update()
        elif self.active_skip is not None and not self.overlay._is_preview and self.overlay._cs2_foreground:
            self.show()
            _apply_win32_overlay_styles(int(self.winId()), click_through=False, no_activate=True)
            self.update()
        else:
            self.hide()

    def hideEvent(self, event):
        self._hovered = False
        super().hideEvent(event)

    def enterEvent(self, event):
        self._hovered = True
        if not self.overlay.edit_mode:
            self.setCursor(Qt.PointingHandCursor)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if self.overlay.edit_mode:
            super().mousePressEvent(event)
        elif event.button() == Qt.LeftButton:
            self.overlay.cancel_active_skip()

    def mouseMoveEvent(self, event):
        if self.overlay.edit_mode:
            super().mouseMoveEvent(event)
        else:
            self.setCursor(Qt.PointingHandCursor)

    def nativeEvent(self, eventType, message):
        if not self.overlay.edit_mode:
            msg = _extract_win32_msg(eventType, message)
            if msg is not None and msg.message == WM_MOUSEACTIVATE:
                return (True, MA_NOACTIVATE)
        return super().nativeEvent(eventType, message)

    def paintEvent(self, event):
        if self._is_tab_hidden():
            return

        info = self.active_skip
        if info is None:
            if not self.overlay.edit_mode:
                return
            info = DeathSkip(1, 0, 0.38, 1.9, 3.0, "Next Round", (0, 0), 1.0)

        progress = info.progress
        rem_sec = info.remaining_sec
        label = info.label
        draw_alpha = 1.0 if self.overlay.edit_mode else max(0.0, min(1.0, float(info.fade_alpha)))
        if draw_alpha <= 0.01:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        s = max(0.01, self.width() / float(self.BASE_W))
        painter.scale(s, s)

        painter.save()
        if draw_alpha < 0.999:
            painter.setOpacity(draw_alpha)

        hud_alpha = float(self.overlay.cfg.get("hud_alpha", 0.60))
        bg_alpha = max(30, min(240, int(round(255 * hud_alpha))))
        bd_alpha = min(230, bg_alpha + 45)
        hovered = self._hovered and not self.overlay.edit_mode

        card = QRectF(1.0, 1.0, self.BASE_W - 2.0, self.BASE_H - 2.0)

        painter.save()
        clip_card = QPainterPath()
        clip_card.addRoundedRect(card, 4.0, 4.0)
        painter.setClipPath(clip_card)

        unfilled_col = (
            QColor(30, 34, 41, min(245, bg_alpha + 24))
            if hovered
            else QColor(21, 23, 26, bg_alpha)
        )
        painter.fillRect(card, unfilled_col)

        fill_w = card.width() * max(0.0, min(1.0, progress))
        if fill_w > 0.5:
            fill_col = (
                QColor(68, 114, 164, min(240, bg_alpha + 62))
                if hovered
                else QColor(54, 96, 142, min(230, bg_alpha + 52))
            )
            painter.fillRect(
                QRectF(card.x(), card.y(), fill_w, card.height()),
                fill_col,
            )
            if 1.0 < fill_w < card.width() - 1.0:
                ex = card.x() + fill_w
                painter.setPen(QPen(QColor(138, 184, 232, 185), 1.2))
                painter.drawLine(QPointF(ex, card.y()), QPointF(ex, card.y() + card.height()))
        painter.restore()

        painter.setBrush(Qt.NoBrush)
        painter.setPen(
            QPen(QColor(72, 123, 176, 225) if hovered else QColor(54, 60, 71, bd_alpha), 1.0)
        )
        painter.drawRoundedRect(card, 4.0, 4.0)

        _SKIP_LABEL_KEYS = {
            "Next Round": "hud.skip.next_round",
            "Skip to Next Round": "hud.skip.skip_to_next_round",
            "Halftime": "hud.skip.halftime",
            "Skip to Halftime": "hud.skip.skip_to_halftime",
            "Pausing Demo": "hud.skip.pausing_demo",
        }
        loc_label = t(_SKIP_LABEL_KEYS[label]) if label in _SKIP_LABEL_KEYS else label

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(240, 244, 248, 245))
        eyebrow: str | None = None
        match info:
            case SaveSkip(mode=save_mode):
                painter.drawPolygon(QPolygonF([QPointF(10.0, 21.6), QPointF(16.5, 26.0), QPointF(10.0, 30.4)]))
                painter.drawPolygon(QPolygonF([QPointF(16.5, 21.6), QPointF(23.0, 26.0), QPointF(16.5, 30.4)]))
                eyebrow = t("hud.skip.enemy_save_round" if save_mode == "enemy_save_skip" else "hud.skip.save_round")
                disp_label = t("hud.skip.cancel_skip") if hovered else loc_label
            case HalftimeSkip():
                painter.drawPolygon(QPolygonF([QPointF(10.0, 21.6), QPointF(16.5, 26.0), QPointF(10.0, 30.4)]))
                painter.drawPolygon(QPolygonF([QPointF(16.5, 21.6), QPointF(23.0, 26.0), QPointF(16.5, 30.4)]))
                eyebrow = t("hud.skip.halftime")
                disp_label = t("hud.skip.cancel_skip") if hovered else loc_label
            case FinalRoundPause():
                painter.drawRoundedRect(QRectF(12.0, 21.0, 3.2, 10.0), 1.0, 1.0)
                painter.drawRoundedRect(QRectF(17.6, 21.0, 3.2, 10.0), 1.0, 1.0)
                eyebrow = t("hud.skip.match_ended")
                disp_label = t("hud.skip.cancel_pause") if hovered else loc_label
            case DeathSkip():
                painter.drawPolygon(QPolygonF([QPointF(12.0, 21.2), QPointF(20.5, 26.0), QPointF(12.0, 30.8)]))
                disp_label = t("hud.skip.cancel_skip") if hovered else loc_label
            case _:
                assert_never(info)

        sub_max_w = (self.BASE_W - 50.0) if self.overlay.edit_mode else (self.BASE_W - 36.0)
        if eyebrow is not None:
            self._draw_hud_text(
                painter,
                QRectF(28.0, 4.0, self.BASE_W - 78.0, 12.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                eyebrow,
                8.5,
                QFont.DemiBold,
                QColor(172, 202, 234, 230),
                s,
                fit_width=True,
            )
            label_rect = QRectF(28.0, 16.0, self.BASE_W - 78.0, 18.0)
            sub_rect = QRectF(28.0, 35.0, sub_max_w, 13.0)
            timer_rect = QRectF(self.BASE_W - 50.0, 6.0, 40.0, 28.0)
        else:
            label_rect = QRectF(28.0, 9.0, self.BASE_W - 78.0, 20.0)
            sub_rect = QRectF(28.0, 32.0, sub_max_w, 14.0)
            timer_rect = QRectF(self.BASE_W - 50.0, 9.0, 40.0, 20.0)

        self._draw_hud_text(
            painter,
            label_rect,
            Qt.AlignLeft | Qt.AlignVCenter,
            disp_label,
            11.5,
            QFont.DemiBold,
            QColor(240, 244, 248, 248),
            s,
            fit_width=True,
        )
        self._draw_hud_text(
            painter,
            sub_rect,
            Qt.AlignLeft | Qt.AlignVCenter,
            t("hud.skip.cancel_hint"),
            8.5,
            QFont.Normal,
            QColor(176, 192, 212, 210),
            s,
            fit_width=True,
        )
        self._draw_hud_text(
            painter,
            timer_rect,
            Qt.AlignRight | Qt.AlignVCenter,
            f"{max(0.0, rem_sec):.1f}{t('unit.sec_suffix')}",
            11.0,
            QFont.DemiBold,
            QColor(184, 198, 216, 240),
            s,
        )
        painter.restore()

        self._draw_edit_chrome(
            painter,
            s,
            title_rect=QRectF(4.0, 2.0, 60.0, 11.5),
            title_align=Qt.AlignCenter,
            title_pill=True,
        )
