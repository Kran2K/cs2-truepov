from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from truepov.config import VOICE_MAX_ROWS, VOICE_PLAYER_RGB
from truepov.hud.base import _DraggableHudOverlay, measure_hud_text
from truepov.i18n import hud_font_families, t
from truepov.models import VoiceSpeaker, lerp
from truepov.settings_controls import HUD_TEAM_COLORS

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

class VoiceOverlay(_DraggableHudOverlay):
    BASE_W = 340
    BASE_H = 132
    REL_X_KEY = "voice_rel_x"
    REL_Y_KEY = "voice_rel_y"
    SCALE_KEY = "voice_scale"
    ENABLED_KEY = "voice_hud_enabled"
    HUD_TITLE = "Voice HUD"
    HUD_TITLE_KEY = "hud.title.voice"

    def __init__(self, overlay: "TruePovOverlay"):
        self.active_speakers: list[VoiceSpeaker] = []
        super().__init__(overlay)

    def is_enabled(self) -> bool:
        return bool(self.overlay.cfg.get("voice_hud_enabled", True)) and str(self.overlay.cfg.get("voice_mode", "team")) != "off"

    def _logical_height(self) -> float:
        if self.overlay.edit_mode:
            return float(self.BASE_H)
        rows = min(VOICE_MAX_ROWS, len(self.active_speakers))
        return max(float(self.BASE_H), rows * 24.0 + 12.0)

    def update_placement(self, cs_rect: tuple[int, int, int, int, bool] | None = None):
        cx, cy, cw, ch = cs_rect[:4] if cs_rect else self._ref_rect()
        s = self._scale()
        base_h = max(40, int(round(self.BASE_H * s)))
        self.apply_scale()
        px = int(round(cx + cw * float(self.overlay.cfg[self.REL_X_KEY])))
        base_py = int(round(cy + ch * float(self.overlay.cfg[self.REL_Y_KEY])))
        py = base_py - max(0, self.height() - base_h)
        px = max(cx, min(px, cx + max(0, cw - self.width())))
        py = max(cy, min(py, cy + max(0, ch - self.height())))
        if self.x() != px or self.y() != py:
            self.move(px, py)

    def _draw_speaker_icon(
        self,
        painter: QPainter,
        x: float,
        y: float,
        size: float,
        color: QColor,
        alpha: float,
        wave_pulse: float = 1.0,
    ):
        u = size / 16.0
        cone = QPolygonF(
            [
                QPointF(x + 1.0 * u, y + 5.4 * u),
                QPointF(x + 4.6 * u, y + 5.4 * u),
                QPointF(x + 8.8 * u, y + 2.0 * u),
                QPointF(x + 8.8 * u, y + 14.0 * u),
                QPointF(x + 4.6 * u, y + 10.6 * u),
                QPointF(x + 1.0 * u, y + 10.6 * u),
            ]
        )
        inner_rect = QRectF(x + 7.2 * u, y + 4.4 * u, 5.2 * u, 7.2 * u)
        outer_rect = QRectF(x + 8.6 * u, y + 2.0 * u, 7.4 * u, 12.0 * u)

        sh_col = QColor(0, 0, 0, max(10, int(195 * alpha)))
        painter.save()
        painter.translate(1.1, 1.1)
        painter.setBrush(sh_col)
        painter.setPen(Qt.NoPen)
        painter.drawPolygon(cone)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(sh_col, 1.5 * u, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(inner_rect, -46 * 16, 92 * 16)
        painter.drawArc(outer_rect, -48 * 16, 96 * 16)
        painter.restore()

        fg_col = QColor(color.red(), color.green(), color.blue(), max(15, int(248 * alpha)))
        outer_col = QColor(color.red(), color.green(), color.blue(), max(15, int(248 * alpha * wave_pulse)))
        painter.setBrush(fg_col)
        painter.setPen(Qt.NoPen)
        painter.drawPolygon(cone)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(fg_col, 1.5 * u, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(inner_rect, -46 * 16, 92 * 16)
        painter.setPen(QPen(outer_col, 1.5 * u, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(outer_rect, -48 * 16, 96 * 16)

    def _draw_alive_avatar(
        self,
        painter: QPainter,
        x: float,
        y: float,
        size: float,
        alpha: float,
        highlighted: bool = False,
    ):
        box = QRectF(x, y, size, size)
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, max(10, int(170 * alpha))))
        painter.drawRect(box.translated(1.0, 1.0))

        painter.setBrush(QColor(38, 45, 54, max(20, int(235 * alpha))) if highlighted else QColor(34, 40, 48, max(20, int(225 * alpha))))
        border_pen = (
            QPen(QColor(240, 245, 252, max(25, int(235 * alpha))), 1.1)
            if highlighted
            else QPen(QColor(82, 92, 106, max(20, int(190 * alpha))), 0.9)
        )
        painter.setPen(border_pen)
        painter.drawRect(box)

        clip = QPainterPath()
        clip.addRect(QRectF(x + 0.5, y + 0.5, size - 1.0, size - 1.0))
        painter.setClipPath(clip)
        sil_col = (
            QColor(214, 222, 232, max(20, int(245 * alpha)))
            if highlighted
            else QColor(186, 196, 208, max(20, int(235 * alpha)))
        )
        painter.setBrush(sil_col)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(x + size * 0.50, y + size * 0.35), size * 0.19, size * 0.19)
        painter.drawEllipse(QPointF(x + size * 0.50, y + size * 0.95), size * 0.36, size * 0.34)
        painter.restore()

    def _draw_dead_skull(self, painter: QPainter, x: float, y: float, size: float, alpha: float):
        cx = x + size * 0.50
        cranium_cy = y + size * 0.42
        jaw_rect = QRectF(x + size * 0.30, y + size * 0.60, size * 0.40, size * 0.24)
        jaw_r = size * 0.07

        sh_col = QColor(0, 0, 0, max(10, int(195 * alpha)))
        painter.save()
        painter.translate(1.0, 1.0)
        painter.setBrush(sh_col)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(cx, cranium_cy), size * 0.35, size * 0.30)
        painter.drawRoundedRect(jaw_rect, jaw_r, jaw_r)
        painter.restore()

        fg_col = QColor(250, 250, 252, max(20, int(248 * alpha)))
        painter.setBrush(fg_col)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(cx, cranium_cy), size * 0.35, size * 0.30)
        painter.drawRoundedRect(jaw_rect, jaw_r, jaw_r)

        feat_col = QColor(24, 26, 30, max(20, int(240 * alpha)))
        painter.setBrush(feat_col)
        eye_r = size * 0.085
        eye_y = y + size * 0.44
        painter.drawEllipse(QPointF(cx - size * 0.14, eye_y), eye_r, eye_r)
        painter.drawEllipse(QPointF(cx + size * 0.14, eye_y), eye_r, eye_r)

        nose = QPolygonF(
            [
                QPointF(cx, y + size * 0.52),
                QPointF(cx - size * 0.055, y + size * 0.61),
                QPointF(cx + size * 0.055, y + size * 0.61),
            ]
        )
        painter.drawPolygon(nose)

        painter.setPen(QPen(feat_col, max(0.8, size * 0.055), Qt.SolidLine, Qt.FlatCap))
        for tx in (cx - size * 0.09, cx + size * 0.09):
            painter.drawLine(QPointF(tx, y + size * 0.72), QPointF(tx, y + size * 0.83))

    def paintEvent(self, event):
        if self._is_tab_hidden():
            return

        speakers = self.active_speakers
        if not speakers:
            if not self.overlay.edit_mode:
                return
            speakers = [
                VoiceSpeaker(0, t("hud.voice.sample_you"), 3, VOICE_PLAYER_RGB["blue"], True, True, 1.0, False, 0.0, "Long A"),
                VoiceSpeaker(1, t("hud.voice.sample_teammate"), 3, VOICE_PLAYER_RGB["purple"], False, False, 1.0, False, 0.0, ""),
            ]
            if (
                bool(self.overlay.cfg.get("voice_enemy_reaction", False))
                and str(self.overlay.cfg.get("voice_mode", "team")) == "team"
            ):
                speakers.append(
                    VoiceSpeaker(2, t("hud.voice.sample_enemy"), 2, VOICE_PLAYER_RGB["yellow"], False, False, 1.0, True, 0.68, "")
                )

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        s = max(0.01, self.width() / float(self.BASE_W))
        painter.scale(s, s)

        row_h = 24.0
        base_y = max(float(self.BASE_H), self.height() / s) - 6.0
        now = time.monotonic()
        hud_alpha = max(0.15, min(0.95, float(self.overlay.cfg.get("hud_alpha", 0.60))))
        card_bg_scale = hud_alpha / 0.60

        font = QFont()
        font.setFamilies(hud_font_families())
        font.setWeight(QFont.Bold)
        font.setPixelSize(max(7, int(round(14.0 * s))))
        font.setStyleStrategy(QFont.PreferAntialias)
        fm = QFontMetricsF(font)
        max_text_w_px = (self.BASE_W - 67.0) * s

        badge_font = QFont()
        badge_font.setFamilies(hud_font_families())
        badge_font.setWeight(QFont.Bold)
        badge_font.setPixelSize(max(6, int(round(8.5 * s))))
        badge_font.setStyleStrategy(QFont.PreferAntialias)
        badge_fm = QFontMetricsF(badge_font)

        max_rows = 5 if self.overlay.edit_mode else VOICE_MAX_ROWS
        for idx, spk in enumerate(speakers[:max_rows]):
            p_idx = spk.player_idx
            name = spk.name
            team_num = spk.team_num
            dot_r, dot_g, dot_b = spk.dot_rgb
            is_alive = spk.is_alive
            is_pov = spk.is_pov
            alpha = spk.alpha
            is_reaction = spk.is_reaction
            reaction_frac = spk.reaction_frac
            place = spk.place
            ry = base_y - (idx + 1) * row_h
            team_col = HUD_TEAM_COLORS.get(team_num, QColor(232, 232, 232))
            place_txt = f"@{place}" if (not is_reaction and is_alive and place) else ""
            place_gap = 5.0 if place_txt else 0.0
            elided_place = ""
            place_w = 0.0
            if place_txt:
                max_place_cap = (self.BASE_W - 67.0) * 0.45
                elided_place = fm.elidedText(place_txt, Qt.ElideRight, max_place_cap * s)
                place_w = fm.horizontalAdvance(elided_place) / s
            if is_reaction:
                badge_text = t("hud.voice.enemy_badge")
                badge_w = badge_fm.horizontalAdvance(badge_text) / s + 9.0
                max_name_w_px = max(24.0, self.BASE_W - 61.0 - badge_w - 14.0) * s
                elided = fm.elidedText(name, Qt.ElideRight, max_name_w_px)
                text_w = fm.horizontalAdvance(elided) / s
                badge_x = 61.0 + text_w + 6.0
                box_w = min(self.BASE_W - 4.0, max(124.0, badge_x + badge_w + 4.0))
                box_rect = QRectF(2.0, ry + 0.5, box_w, row_h - 1.0)
                react_bg_a = max(20, min(240, int(round(180 * card_bg_scale * alpha))))
                painter.setBrush(QColor(21, 23, 26, react_bg_a))
                painter.setPen(QPen(QColor(215, 68, 68, max(18, int(215 * alpha))), 1.1))
                painter.drawRoundedRect(box_rect, 2.0, 2.0)

                bar_track_w = max(0.0, box_rect.right() - 6.0)
                if bar_track_w > 2.0:
                    bar_y = ry + row_h - 2.3
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor(255, 255, 255, max(8, int(24 * alpha))))
                    painter.drawRoundedRect(QRectF(4.0, bar_y, bar_track_w, 1.4), 0.7, 0.7)
                    fill_w = bar_track_w * max(0.0, min(1.0, reaction_frac))
                    if fill_w > 0.5:
                        painter.setBrush(QColor(215, 68, 68, max(20, int(225 * alpha))))
                        painter.drawRoundedRect(QRectF(4.0, bar_y, fill_w, 1.4), 0.7, 0.7)
            else:
                if elided_place:
                    max_name_w_px = max(36.0, self.BASE_W - 67.0 - place_gap - place_w) * s
                else:
                    max_name_w_px = max_text_w_px
                elided = fm.elidedText(name, Qt.ElideRight, max_name_w_px)
                text_w = fm.horizontalAdvance(elided) / s
                if is_pov:
                    suffix_w = (place_gap + place_w) if elided_place else 0.0
                    pill_w = min(self.BASE_W - 4.0, max(110.0, 61.0 + text_w + suffix_w + 10.0))
                    pill_rect = QRectF(2.0, ry + 0.5, pill_w, row_h - 1.0)
                    grad = QLinearGradient(pill_rect.left(), 0.0, pill_rect.right(), 0.0)
                    grad.setColorAt(0.0, QColor(18, 22, 28, max(15, min(235, int(round(155 * card_bg_scale * alpha))))))
                    grad.setColorAt(1.0, QColor(18, 22, 28, max(8, min(160, int(round(40 * card_bg_scale * alpha))))))
                    painter.setBrush(grad)
                    painter.setPen(QPen(QColor(team_col.red(), team_col.green(), team_col.blue(), max(10, int(90 * alpha))), 0.8))
                    painter.drawRoundedRect(pill_rect, 3.5, 3.5)

                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor(team_col.red(), team_col.green(), team_col.blue(), max(20, int(240 * alpha))))
                    painter.drawRoundedRect(QRectF(2.0, ry + 2.5, 2.5, row_h - 5.0), 1.2, 1.2)

            wave_pulse = (
                0.70 + 0.30 * abs(math.sin(now * 6.5 + p_idx * 1.3))
                if (self.overlay._is_playing and not self.overlay.edit_mode)
                else 1.0
            )
            spk_col = QColor(225, 86, 86) if is_reaction else QColor(255, 255, 255)
            self._draw_speaker_icon(painter, 6.0, ry + 4.0, 16.0, spk_col, alpha, wave_pulse)

            if is_alive:
                self._draw_alive_avatar(painter, 26.0, ry + 3.0, 18.0, alpha, highlighted=is_pov)
            else:
                self._draw_dead_skull(painter, 26.0, ry + 3.0, 18.0, alpha)

            dot_c = QPointF(53.0, ry + 12.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, max(10, int(175 * alpha))))
            painter.drawEllipse(QPointF(dot_c.x() + 0.9, dot_c.y() + 0.9), 3.6, 3.6)
            painter.setBrush(QColor(dot_r, dot_g, dot_b, max(20, int(250 * alpha))))
            painter.setPen(QPen(QColor(0, 0, 0, max(15, int(150 * alpha))), 0.8))
            painter.drawEllipse(dot_c, 3.6, 3.6)

            if is_pov:
                name_col = QColor(
                    min(255, int(round(lerp(team_col.red(), 255, 0.25)))),
                    min(255, int(round(lerp(team_col.green(), 255, 0.25)))),
                    min(255, int(round(lerp(team_col.blue(), 255, 0.25)))),
                    max(20, int(255 * alpha)),
                )
            else:
                name_col = QColor(team_col.red(), team_col.green(), team_col.blue(), max(20, int(252 * alpha)))

            name_rect = QRectF(61.0, ry + (1.0 if is_reaction else 1.5), self.BASE_W - 67.0, 20.0 if is_reaction else 21.0)
            self._draw_hud_text(
                painter,
                name_rect.translated(1.2, 1.2),
                Qt.AlignLeft | Qt.AlignVCenter,
                elided,
                14.0,
                QFont.Bold,
                QColor(0, 0, 0, max(15, int(210 * alpha))),
                s,
            )
            self._draw_hud_text(
                painter,
                name_rect,
                Qt.AlignLeft | Qt.AlignVCenter,
                elided,
                14.0,
                QFont.Bold,
                name_col,
                s,
            )

            if elided_place:
                max_place_w = max(18.0, self.BASE_W - (61.0 + text_w + place_gap) - 6.0)
                place_draw = fm.elidedText(elided_place, Qt.ElideRight, max_place_w * s)
                place_rect = QRectF(61.0 + text_w + place_gap, ry + 1.5, max_place_w + 4.0, 21.0)
                place_col = QColor(118, 224, 104, max(20, int(252 * alpha)))
                self._draw_hud_text(
                    painter,
                    place_rect.translated(1.2, 1.2),
                    Qt.AlignLeft | Qt.AlignVCenter,
                    place_draw,
                    14.0,
                    QFont.Bold,
                    QColor(0, 0, 0, max(15, int(210 * alpha))),
                    s,
                )
                self._draw_hud_text(
                    painter,
                    place_rect,
                    Qt.AlignLeft | Qt.AlignVCenter,
                    place_draw,
                    14.0,
                    QFont.Bold,
                    place_col,
                    s,
                )

            if is_reaction:
                badge_rect = QRectF(badge_x, ry + 5.0, badge_w, 12.5)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(185, 48, 48, max(20, int(220 * alpha))))
                painter.drawRoundedRect(badge_rect, 2.0, 2.0)
                self._draw_hud_text(
                    painter,
                    badge_rect,
                    Qt.AlignCenter,
                    badge_text,
                    8.5,
                    QFont.Bold,
                    QColor(255, 255, 255, max(20, int(248 * alpha))),
                    s,
                    tight_vcenter=True,
                )

        if self.overlay.edit_mode and not self.overlay.has_voice and not self.overlay._is_preview:
            nd_txt = t("hud.voice.no_data")
            nd_w = min(
                max(64.0, measure_hud_text(nd_txt, 8.5, QFont.Normal, s) + 10.0),
                max(64.0, self.BASE_W - 76.0),
            )
            pill = QRectF(self.BASE_W - nd_w - 4.0, 3.0, nd_w, 13.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(18, 20, 24, 215))
            painter.drawRoundedRect(pill, 3.0, 3.0)
            self._draw_hud_text(
                painter,
                pill,
                Qt.AlignCenter,
                nd_txt,
                8.5,
                QFont.Normal,
                QColor("#e5a95c"),
                s,
                fit_width=True,
            )

        self._draw_edit_chrome(
            painter,
            s,
            title_rect=QRectF(4.0, 3.0, 58.0, 13.0),
            title_align=Qt.AlignCenter,
            title_pill=True,
        )
