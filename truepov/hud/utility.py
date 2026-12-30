from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from truepov.config import UTILITY_CHAT_MAX_ROWS, VK_TAB, VOICE_PLAYER_RGB
from truepov.hud.base import _DraggableHudOverlay, draw_mini_kill_skull
from truepov.i18n import hud_font_families, t
from truepov.models import UtilityChatMessage, UtilityHitCard
from truepov.settings_controls import HUD_TEAM_COLORS, UTILITY_CHAT_STYLES, VOICE_PLAYER_COLORS
from truepov.win32 import user32

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

class UtilityHitOverlay(_DraggableHudOverlay):
    BASE_W = 192
    BASE_H = 138
    REL_X_KEY = "utility_hit_rel_x"
    REL_Y_KEY = "utility_hit_rel_y"
    SCALE_KEY = "utility_hit_scale"
    ENABLED_KEY = "utility_hit_enabled"
    HUD_TITLE = "Utility Hit"
    HUD_TITLE_KEY = "hud.title.utility_hit"

    def __init__(self, overlay: "TruePovOverlay"):
        super().__init__(overlay)
        self.active_hits: list[UtilityHitCard] = []

    def _draw_flash_icon(self, painter: QPainter, cx: float, cy: float, alpha: int):
        star = QPolygonF(
            [
                QPointF(cx, cy - 5.4),
                QPointF(cx + 1.5, cy - 1.5),
                QPointF(cx + 5.4, cy),
                QPointF(cx + 1.5, cy + 1.5),
                QPointF(cx, cy + 5.4),
                QPointF(cx - 1.5, cy + 1.5),
                QPointF(cx - 5.4, cy),
                QPointF(cx - 1.5, cy - 1.5),
            ]
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(229, 201, 122, alpha))
        painter.drawPolygon(star)
        painter.setBrush(QColor(255, 244, 198, alpha))
        painter.drawEllipse(QPointF(cx, cy), 1.4, 1.4)

    def _draw_he_icon(self, painter: QPainter, cx: float, cy: float, alpha: int):
        pts: list[QPointF] = []
        for i in range(16):
            ang = -math.pi * 0.5 + i * (math.pi / 8.0)
            r = 5.4 if (i % 2 == 0) else 2.5
            pts.append(QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang)))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(235, 92, 86, alpha))
        painter.drawPolygon(QPolygonF(pts))
        painter.setBrush(QColor(255, 204, 174, alpha))
        painter.drawEllipse(QPointF(cx, cy), 1.6, 1.6)

    def _draw_fire_icon(self, painter: QPainter, cx: float, cy: float, alpha: int):
        outer = QPainterPath()
        outer.moveTo(cx + 0.3, cy - 6.0)
        outer.cubicTo(cx + 4.8, cy - 1.8, cx + 5.4, cy + 2.6, cx + 3.2, cy + 4.7)
        outer.cubicTo(cx + 1.6, cy + 6.0, cx - 1.6, cy + 6.0, cx - 3.2, cy + 4.7)
        outer.cubicTo(cx - 5.3, cy + 2.5, cx - 4.3, cy - 1.4, cx - 1.2, cy - 3.6)
        outer.cubicTo(cx - 0.8, cy - 2.0, cx - 0.3, cy - 1.5, cx + 0.2, cy - 2.6)
        outer.cubicTo(cx + 0.4, cy - 3.8, cx + 0.2, cy - 5.0, cx + 0.3, cy - 6.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(240, 152, 62, alpha))
        painter.drawPath(outer)

        inner = QPainterPath()
        inner.moveTo(cx + 0.1, cy - 1.4)
        inner.cubicTo(cx + 2.2, cy + 0.6, cx + 2.4, cy + 3.2, cx + 1.1, cy + 4.3)
        inner.cubicTo(cx + 0.4, cy + 4.9, cx - 0.4, cy + 4.9, cx - 1.1, cy + 4.3)
        inner.cubicTo(cx - 2.4, cy + 3.2, cx - 2.1, cy + 0.6, cx + 0.1, cy - 1.4)
        painter.setBrush(QColor(255, 224, 130, alpha))
        painter.drawPath(inner)

    def _draw_mini_skull(self, painter: QPainter, cx: float, cy: float, alpha: int):
        draw_mini_kill_skull(painter, cx, cy, alpha=alpha, cranium_w=6.4, cranium_h=4.9, jaw_w=3.4, pen_w=1.3)

    def _draw_utility_card(
        self,
        painter: QPainter,
        s: float,
        cy: float,
        card_h: float,
        card_data: UtilityHitCard,
    ):
        kind = card_data.kind
        count = card_data.count
        primary_val = card_data.primary_val
        bar_frac = card_data.bar_frac
        fade_alpha = card_data.fade_alpha
        kills = card_data.kills
        is_burning = card_data.is_burning
        if fade_alpha <= 0.01:
            return

        hud_alpha = float(self.overlay.cfg.get("hud_alpha", 0.60))
        bg_alpha = max(15, min(240, int(round(255 * hud_alpha * fade_alpha))))
        bd_alpha = max(15, min(230, int(round((bg_alpha + 45) * fade_alpha))))
        fg_a = max(20, min(255, int(round(255 * fade_alpha))))

        card = QRectF(1.0, cy, self.BASE_W - 2.0, card_h)
        painter.setBrush(QColor(21, 23, 26, bg_alpha))
        if kind == "fire" and is_burning:
            bd_col = QColor(186, 108, 44, bd_alpha)
        else:
            bd_col = QColor(54, 60, 71, bd_alpha)
        painter.setPen(QPen(bd_col, 1.0))
        painter.drawRoundedRect(card, 4.0, 4.0)

        icon_cx, icon_cy = 14.0, cy + 15.0
        if kind == "flash":
            self._draw_flash_icon(painter, icon_cx, icon_cy, fg_a)
            title = t("hud.utility_hit.flash")
            val_str = f"{primary_val:.1f}{t('unit.sec_suffix')}"
        elif kind == "he":
            self._draw_he_icon(painter, icon_cx, icon_cy, fg_a)
            title = t("hud.utility_hit.he")
            val_str = f"-{int(round(primary_val))}"
        else:
            self._draw_fire_icon(painter, icon_cx, icon_cy, fg_a)
            title = t("hud.utility_hit.fire")
            val_str = f"-{int(round(primary_val))}"

        tf_u = QFont()
        tf_u.setFamilies(hud_font_families())
        tf_u.setWeight(QFont.DemiBold)
        tf_u.setPixelSize(max(7, int(round(11.0 * s))))
        raw_title_w = QFontMetricsF(tf_u).horizontalAdvance(title) / max(0.01, s)
        title_max_w = 72.0 if kills == 0 else 62.0
        title_w = min(raw_title_w, title_max_w)
        self._draw_hud_text(
            painter,
            QRectF(24.0, cy + 5.5, title_max_w, 18.0),
            Qt.AlignLeft | Qt.AlignVCenter,
            title,
            11.0,
            QFont.DemiBold,
            QColor(240, 244, 248, fg_a),
            s,
            fit_width=True,
        )
        cnt_x = max(82.0, 24.0 + title_w + 4.0)
        self._draw_hud_text(
            painter,
            QRectF(cnt_x, cy + 6.5, 28.0, 16.0),
            Qt.AlignLeft | Qt.AlignVCenter,
            f"×{count}",
            10.0,
            QFont.DemiBold,
            QColor(184, 198, 216, fg_a),
            s,
        )

        val_right = self.BASE_W - 9.0
        self._draw_hud_text(painter, QRectF(110.0, cy + 5.5, val_right - 110.0, 18.0), Qt.AlignRight | Qt.AlignVCenter, val_str, 11.0, QFont.DemiBold, QColor(244, 247, 250, fg_a), s)

        if kills > 0:
            vf = QFont()
            vf.setFamilies(hud_font_families())
            vf.setWeight(QFont.DemiBold)
            vf.setPixelSize(max(7, int(round(11.0 * s))))
            val_w = QFontMetricsF(vf).horizontalAdvance(val_str) / max(0.01, s)
            kill_anchor_x = val_right - val_w - 5.0
            if kills > 1:
                kf = QFont()
                kf.setFamilies(hud_font_families())
                kf.setWeight(QFont.DemiBold)
                kf.setPixelSize(max(7, int(round(9.5 * s))))
                k_txt = f"×{kills}"
                kw = QFontMetricsF(kf).horizontalAdvance(k_txt) / max(0.01, s)
                self._draw_hud_text(
                    painter,
                    QRectF(kill_anchor_x - kw - 2.0, cy + 6.5, kw + 2.0, 16.0),
                    Qt.AlignRight | Qt.AlignVCenter,
                    k_txt,
                    9.5,
                    QFont.DemiBold,
                    QColor(238, 108, 112, fg_a),
                    s,
                )
                kill_anchor_x -= kw + 3.0
            self._draw_mini_skull(painter, kill_anchor_x - 3.5, cy + 14.5, fg_a)

        bar_x, bar_y, bar_w, bar_h = 9.0, cy + 28.5, self.BASE_W - 18.0, 3.5
        painter.setBrush(QColor(42, 46, 53, max(15, int(round(200 * fade_alpha)))))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 1.5, 1.5)

        frac = max(0.0, min(1.0, bar_frac))
        if frac > 0.005:
            fill_w = max(2.0, bar_w * frac)
            if kind == "flash":
                painter.setBrush(QColor(224, 197, 120, max(20, int(round(230 * fade_alpha)))))
            elif kind == "he":
                painter.setBrush(QColor(232, 88, 82, max(20, int(round(230 * fade_alpha)))))
            elif is_burning:
                pulse = (
                    0.84 + 0.16 * abs(math.sin(time.monotonic() * 7.5))
                    if (self.overlay._is_playing and not self.overlay.edit_mode)
                    else 1.0
                )
                bar_a = max(20, min(255, int(round(240 * fade_alpha * pulse))))
                grad = QLinearGradient(bar_x, 0.0, bar_x + fill_w, 0.0)
                grad.setColorAt(0.0, QColor(232, 108, 46, bar_a))
                grad.setColorAt(1.0, QColor(250, 196, 78, bar_a))
                painter.setBrush(grad)
            else:
                painter.setBrush(QColor(236, 146, 58, max(20, int(round(230 * fade_alpha)))))
            painter.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), 1.5, 1.5)

    def paintEvent(self, event):
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.edit_mode:
            return

        cards = self.active_hits
        if not cards:
            if not self.overlay.edit_mode:
                return
            cards = [
                UtilityHitCard("flash", 0, 2, 3.4, 0.68, 1.0, 0, False),
                UtilityHitCard("he", 1, 2, 118.0, 0.78, 1.0, 1, False),
                UtilityHitCard("fire", 2, 2, 64.0, 1.0, 1.0, 0, True),
            ]

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        s = max(0.01, self.width() / float(self.BASE_W))
        painter.scale(s, s)

        card_h = 38.0
        card_gap = 4.0
        bottom_y = float(self.BASE_H) - 2.0
        for idx, card_info in enumerate(reversed(cards[-3:])):
            cy = bottom_y - card_h - idx * (card_h + card_gap)
            self._draw_utility_card(painter, s, cy, card_h, card_info)

        self._draw_edit_chrome(
            painter,
            s,
            title_rect=QRectF(4.0, 1.5, 56.0, 11.5),
            title_align=Qt.AlignCenter,
            title_pill=True,
        )


class UtilityChatOverlay(_DraggableHudOverlay):
    BASE_W = 360
    BASE_H = 148
    REL_X_KEY = "utility_chat_rel_x"
    REL_Y_KEY = "utility_chat_rel_y"
    SCALE_KEY = "utility_chat_scale"
    ENABLED_KEY = "utility_chat_enabled"
    HUD_TITLE = "Utility Chat"
    HUD_TITLE_KEY = "hud.title.utility_chat"

    def __init__(self, overlay: "TruePovOverlay"):
        self.active_messages: list[UtilityChatMessage] = []
        super().__init__(overlay)

    def paintEvent(self, event):
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.edit_mode:
            return

        msgs = self.active_messages
        if not msgs:
            if not self.overlay.edit_mode:
                return
            msgs = [
                UtilityChatMessage(3, VOICE_PLAYER_RGB["blue"], t("hud.utility_chat.sample_player"), "inc", 1.0, "Long A"),
                UtilityChatMessage(3, VOICE_PLAYER_RGB["yellow"], t("hud.utility_chat.sample_teammate"), "flash", 1.0, "Under A"),
                UtilityChatMessage(3, VOICE_PLAYER_RGB["green"], t("hud.utility_chat.sample_teammate"), "he", 1.0, "Bombsite B"),
            ]

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        s = max(0.01, self.width() / float(self.BASE_W))
        painter.scale(s, s)

        painter.save()
        painter.scale(1.0 / s, 1.0 / s)

        font = QFont()
        font.setFamilies(hud_font_families())
        font.setWeight(QFont.Bold)
        font.setPixelSize(max(5, int(round(12.5 * s))))
        font.setStyleStrategy(QFont.PreferAntialias)
        fm = QFontMetricsF(font)
        painter.setFont(font)

        row_h = 17.5 * s
        base_y = (self.BASE_H - 4.0) * s
        sh_off = float(max(1, int(s)))
        max_right = (self.BASE_W - 4.0) * s
        dot_pad = 4.0 * s
        dot_r = 2.9 * s
        dot_d = 5.8 * s
        colon_txt = ": "
        colon_w = fm.horizontalAdvance(colon_txt)

        def _draw_txt(tx: float, ty: float, txt: str, col: QColor, shadow_col: QColor):
            ix = float(int(round(tx)))
            r = QRectF(ix, ty, fm.horizontalAdvance(txt) + 4.0 * s, row_h)
            painter.setPen(shadow_col)
            painter.drawText(r.translated(sh_off, sh_off), Qt.AlignLeft | Qt.AlignVCenter, txt)
            painter.setPen(col)
            painter.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, txt)

        n_msgs = min(UTILITY_CHAT_MAX_ROWS, len(msgs))
        shown = msgs[-n_msgs:]
        for idx, msg in enumerate(reversed(shown)):
            team_num = msg.team_num
            dot_r_c, dot_g_c, dot_b_c = msg.dot_rgb
            name = msg.name
            nade_code = msg.nade_code
            raw_alpha = msg.alpha
            place = msg.place
            alpha = max(0.0, min(1.0, float(raw_alpha)))
            if alpha <= 0.01:
                continue
            ry = base_y - (idx + 1) * row_h
            a255 = max(5, min(255, int(round(252 * alpha))))
            sh_col = QColor(0, 0, 0, max(5, int(round(215 * alpha))))
            team_tag = "[CT]" if team_num == 3 else "[T]"
            team_col = QColor(154, 194, 236, a255) if team_num == 3 else QColor(232, 196, 118, a255)
            _, nade_base = UTILITY_CHAT_STYLES.get(nade_code, ("Grenade!", QColor(220, 224, 230)))
            nade_txt = t(f"hud.utility_chat.{nade_code}") if nade_code in UTILITY_CHAT_STYLES else t("hud.utility_chat.fallback")
            nade_col = QColor(nade_base.red(), nade_base.green(), nade_base.blue(), a255)
            place_txt = f" @{place}" if place else ""
            place_col = QColor(118, 224, 104, a255)
            colon_col = QColor(238, 242, 246, a255)

            tag_w = fm.horizontalAdvance(team_tag)
            nade_w = fm.horizontalAdvance(nade_txt)
            x = 4.0 * s
            max_suffix_w = max(24.0 * s, max_right - (x + tag_w + dot_pad + dot_d + dot_pad + colon_w + nade_w))
            if place_txt:
                raw_place_w = fm.horizontalAdvance(place_txt)
                if raw_place_w > max_suffix_w * 0.45:
                    place_txt = fm.elidedText(place_txt, Qt.ElideRight, max(20.0 * s, max_suffix_w * 0.45))
                place_w = fm.horizontalAdvance(place_txt)
            else:
                place_w = 0.0
            avail_name_w = max(16.0 * s, max_suffix_w - place_w)
            elided_name = fm.elidedText(name, Qt.ElideRight, avail_name_w)
            name_w = fm.horizontalAdvance(elided_name)

            _draw_txt(x, ry, team_tag, team_col, sh_col)
            x += tag_w + dot_pad

            dot_cx = x + dot_r
            dot_cy = ry + row_h * 0.50
            painter.setPen(Qt.NoPen)
            painter.setBrush(sh_col)
            painter.drawEllipse(QPointF(dot_cx + sh_off, dot_cy + sh_off), dot_r, dot_r)
            painter.setPen(QPen(QColor(0, 0, 0, max(5, int(round(135 * alpha)))), max(0.6, 0.8 * s)))
            painter.setBrush(QColor(dot_r_c, dot_g_c, dot_b_c, a255))
            painter.drawEllipse(QPointF(dot_cx, dot_cy), dot_r, dot_r)
            x += dot_d + dot_pad

            _draw_txt(x, ry, elided_name, team_col, sh_col)
            x += name_w
            if place_txt:
                _draw_txt(x, ry, place_txt, place_col, sh_col)
                x += place_w
            _draw_txt(x, ry, colon_txt, colon_col, sh_col)
            x += colon_w
            _draw_txt(x, ry, nade_txt, nade_col, sh_col)

        painter.restore()

        self._draw_edit_chrome(
            painter,
            s,
            title_rect=QRectF(4.0, 3.0, 62.0, 13.0),
            title_align=Qt.AlignCenter,
            title_pill=True,
        )
