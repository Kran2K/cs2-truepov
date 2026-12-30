from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from truepov.config import ACCURATE_SPEED_RATIO, KEY_A, KEY_D, STRAFE_WIDTH_MAX, STRAFE_WIDTH_MIN, VK_TAB
from truepov.hud.base import _DraggableHudOverlay, draw_mini_kill_skull
from truepov.i18n import hud_font_families, t
from truepov.models import lerp
from truepov.win32 import user32

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

class StrafeOverlay(_DraggableHudOverlay):
    BASE_W = 248
    BASE_H = 68
    GRAPH_BASE_H = 104
    REL_X_KEY = "strafe_rel_x"
    REL_Y_KEY = "strafe_rel_y"
    SCALE_KEY = "strafe_scale"
    ENABLED_KEY = "strafe_enabled"
    HUD_TITLE = "Velocity / Strafe"
    HUD_TITLE_KEY = "hud.title.strafe"

    def __init__(self, overlay: "TruePovOverlay"):
        self.display_speed = 0.0
        self.weapon_max_speed = 250
        self.is_airborne = False
        self.spans: list[tuple[float, float, int]] = []
        self.recent_shots: list[tuple[float, int, int, int, int, int]] = []
        self.recent_hits: list[float] = []
        self.recent_deaths: list[tuple[float, float]] = []
        self.vel_samples: list[tuple[float, float, int, bool, bool]] = []
        self._resize_start_w_log: float = float(self.BASE_W)
        self._resize_start_right: int = 0
        super().__init__(overlay)

    def _is_graph_style(self) -> bool:
        return str(self.overlay.cfg.get("strafe_style", "gauge")) == "graph"

    def _logical_width(self) -> float:
        try:
            raw = int(self.overlay.cfg.get("strafe_width", self.BASE_W))
        except (ValueError, TypeError):
            raw = self.BASE_W
        return float(max(STRAFE_WIDTH_MIN, min(STRAFE_WIDTH_MAX, raw)))

    def _logical_height(self) -> float:
        return float(self.GRAPH_BASE_H if self._is_graph_style() else self.BASE_H)

    def _is_in_right_width_zone(self, pos: QPointF) -> bool:
        margin = max(12.0, 10.0 * self._scale())
        return pos.x() >= self.width() - margin and not self._is_in_resize_zone(pos)

    def _is_in_left_width_zone(self, pos: QPointF) -> bool:
        margin = max(12.0, 10.0 * self._scale())
        return pos.x() <= margin

    def _update_edit_cursor(self, pos: QPointF):
        if not self.overlay.edit_mode:
            return
        if self._is_in_resize_zone(pos):
            self.setCursor(Qt.SizeFDiagCursor)
        elif self._is_in_right_width_zone(pos) or self._is_in_left_width_zone(pos):
            self.setCursor(Qt.SizeHorCursor)
        else:
            self.setCursor(Qt.SizeAllCursor)

    def mousePressEvent(self, event):
        if self.overlay.edit_mode and event.button() == Qt.LeftButton:
            pos = event.position()
            self._drag_ref_rect = self._ref_rect()
            if self._is_in_resize_zone(pos):
                super().mousePressEvent(event)
            elif self._is_in_right_width_zone(pos):
                self._drag_mode = "resize_w_right"
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_w_log = self._logical_width()
            elif self._is_in_left_width_zone(pos):
                self._drag_mode = "resize_w_left"
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_w_log = self._logical_width()
                self._resize_start_right = self.x() + self.width()
            else:
                super().mousePressEvent(event)

    def _set_strafe_width(self, raw_width: float):
        self.overlay.cfg["strafe_width"] = max(STRAFE_WIDTH_MIN, min(STRAFE_WIDTH_MAX, int(round(raw_width))))
        self.apply_scale()

    def mouseMoveEvent(self, event):
        if not self.overlay.edit_mode:
            self._clear_drag_state()
            return
        if self._drag_mode is not None and not (event.buttons() & Qt.LeftButton):
            self._clear_drag_state()
            self._update_edit_cursor(event.position())
            return
        if self._drag_mode == "resize_w_right" and self._resize_start_pos is not None:
            dx = event.globalPosition().toPoint().x() - self._resize_start_pos.x()
            eff_s = max(0.01, self._effective_scale())
            cx, _, cw, _ = self._drag_ref_rect or self._ref_rect()
            max_log_w = max(float(STRAFE_WIDTH_MIN), (cx + cw - self.x()) / eff_s)
            desired_w = min(max_log_w, self._resize_start_w_log + dx / eff_s)
            self._set_strafe_width(desired_w)
            self.overlay.settings_win.refresh_labels()
            self.update()
        elif self._drag_mode == "resize_w_left" and self._resize_start_pos is not None:
            dx = event.globalPosition().toPoint().x() - self._resize_start_pos.x()
            eff_s = max(0.01, self._effective_scale())
            cx, _, cw, _ = self._drag_ref_rect or self._ref_rect()
            max_px_w = max(1, self._resize_start_right - cx)
            max_log_w = max(float(STRAFE_WIDTH_MIN), max_px_w / eff_s)
            desired_w = min(max_log_w, self._resize_start_w_log - dx / eff_s)
            self._set_strafe_width(desired_w)
            new_x = max(cx, min(self._resize_start_right - self.width(), cx + max(0, cw - self.width())))
            self.move(new_x, self.y())
            self.overlay.cfg[self.REL_X_KEY] = (new_x - cx) / max(1, cw)
            self.overlay.settings_win.refresh_labels()
            self.update()
        elif self._drag_mode is None:
            self._update_edit_cursor(event.position())
        else:
            super().mouseMoveEvent(event)

    def _draw_kill_skull(self, painter: QPainter, cx: float, cy: float):
        draw_mini_kill_skull(painter, cx, cy, alpha=255, cranium_w=6.2, cranium_h=4.8, jaw_w=3.3, pen_w=1.4)

    def _draw_death_badge(self, painter: QPainter, cx: float, cy: float, radius: float = 6.2):
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(8, 10, 14, 185))
        painter.drawEllipse(QPointF(cx, cy), radius + 1.4, radius + 1.4)

        painter.setBrush(QColor(30, 16, 20, 245))
        painter.setPen(QPen(QColor(242, 76, 84, 252), 1.35))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        sc = radius / 6.2
        painter.translate(cx, cy)
        painter.scale(sc, sc)
        cranium = QPainterPath()
        cranium.addEllipse(QRectF(-3.4, -3.7, 6.8, 5.1))
        jaw = QPainterPath()
        jaw.addRoundedRect(QRectF(-1.85, 0.4, 3.7, 2.7), 0.9, 0.9)
        skull = cranium.united(jaw)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(248, 250, 252, 255))
        painter.drawPath(skull)

        eye_pen = QPen(QColor(24, 14, 18, 250), 0.95, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(eye_pen)
        for ex in (-1.3, 1.3):
            ey = -1.1
            painter.drawLine(QPointF(ex - 0.65, ey - 0.65), QPointF(ex + 0.65, ey + 0.65))
            painter.drawLine(QPointF(ex + 0.65, ey - 0.65), QPointF(ex - 0.65, ey + 0.65))
        painter.restore()

    def _draw_tagged_triangle(self, painter: QPainter, hx: float, top_y: float, min_x: float, max_x: float):
        hx_c = max(min_x, min(max_x, hx))
        tri = QPolygonF(
            [
                QPointF(hx_c - 3.3, top_y),
                QPointF(hx_c + 3.3, top_y),
                QPointF(hx_c, top_y + 5.2),
            ]
        )
        painter.setPen(QPen(QColor(15, 17, 20, 220), 0.85))
        painter.setBrush(QColor(204, 114, 252, 245))
        painter.drawPolygon(tri)

    def _draw_shot_outcome_icon(
        self,
        painter: QPainter,
        sx: float,
        hit_y: float,
        kill_y: float,
        s_outcome: int,
        min_x: float,
        max_x: float,
    ):
        if s_outcome == 1:
            kx = max(min_x + 3.0, min(max_x - 3.0, sx))
            dr = 2.3
            diamond = QPolygonF(
                [
                    QPointF(kx, hit_y - dr),
                    QPointF(kx + dr, hit_y),
                    QPointF(kx, hit_y + dr),
                    QPointF(kx - dr, hit_y),
                ]
            )
            painter.setPen(QPen(QColor(15, 17, 20, 225), 0.95))
            painter.setBrush(QColor(242, 246, 252, 255))
            painter.drawPolygon(diamond)
        elif s_outcome >= 2:
            kx = max(min_x + 3.6, min(max_x - 3.6, sx))
            self._draw_kill_skull(painter, kx, kill_y)

    @staticmethod
    def _vel_seg_color(spd: float, max_spd: int, is_air: bool) -> QColor:
        if is_air:
            return QColor(224, 96, 98, 245)
        if spd <= max_spd * ACCURATE_SPEED_RATIO:
            return QColor(102, 212, 158, 245)
        if spd >= max_spd * 0.85:
            return QColor(232, 122, 96, 245)
        return QColor(235, 186, 86, 245)

    def _paint_gauge_body(self, painter: QPainter, w_log: float, thresh_spd: float):
        inner_w = max(80.0, w_log - 16.0)
        bar_x, bar_y, bar_w, bar_h = 8.0, 26.0, inner_w, 4.0
        painter.setBrush(QColor(42, 46, 53, 200))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 2.0, 2.0)

        frac = min(1.0, max(0.0, self.display_speed / 250.0))
        if frac > 0.005:
            if self.is_airborne:
                bar_col = QColor(194, 82, 84, 215)
            elif self.display_speed <= thresh_spd:
                bar_col = QColor(95, 179, 139, 230)
            else:
                bar_col = QColor(72, 123, 176, 235)
            painter.setBrush(bar_col)
            painter.drawRoundedRect(QRectF(bar_x, bar_y, max(2.0, bar_w * frac), bar_h), 2.0, 2.0)

        if self.weapon_max_speed < 250:
            ceil_x = bar_x + bar_w * min(1.0, self.weapon_max_speed / 250.0)
            painter.setPen(QPen(QColor(154, 164, 178, 120), 1.0))
            painter.drawLine(QPointF(ceil_x, bar_y), QPointF(ceil_x, bar_y + bar_h))

        thresh_x = bar_x + bar_w * min(1.0, thresh_spd / 250.0)
        painter.setPen(QPen(QColor(224, 230, 238, 210), 1.2))
        painter.drawLine(QPointF(thresh_x, bar_y - 1.5), QPointF(thresh_x, bar_y + bar_h + 1.5))

        tl_x, tl_y, tl_w, tl_h = 8.0, 42.0, inner_w, 14.0
        tl_rect = QRectF(tl_x, tl_y, tl_w, tl_h)
        painter.setBrush(QColor(26, 29, 34, 210))
        painter.setPen(QPen(QColor(46, 51, 60, 180), 1.0))
        painter.drawRoundedRect(tl_rect, 2.0, 2.0)

        if self.spans:
            painter.save()
            clip_tl = QPainterPath()
            clip_tl.addRoundedRect(tl_rect, 2.0, 2.0)
            painter.setClipPath(clip_tl)
            for u0, u1, lat in self.spans:
                if lat == 0:
                    continue
                if lat == KEY_A:
                    col = QColor(72, 123, 176, 230)
                elif lat == KEY_D:
                    col = QColor(196, 158, 92, 225)
                else:
                    col = QColor(194, 82, 84, 235)
                sx = tl_x + u0 * tl_w
                sw = max(1.0, (u1 - u0) * tl_w)
                painter.fillRect(QRectF(sx, tl_y, sw, tl_h), col)
            painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        for frac_g in (0.25, 0.50, 0.75):
            gx = tl_x + tl_w * frac_g
            painter.drawLine(QPointF(gx, tl_y), QPointF(gx, tl_y + tl_h))

        for u_h in self.recent_hits:
            hx = tl_x + max(0.0, min(1.0, u_h)) * tl_w
            painter.setPen(QPen(QColor(15, 17, 20, 150), 2.0))
            painter.drawLine(QPointF(hx, tl_y + 0.5), QPointF(hx, tl_y + tl_h - 0.5))
            hit_pen = QPen(QColor(214, 132, 255, 235), 1.2)
            hit_pen.setDashPattern([2.0, 2.0])
            painter.setPen(hit_pen)
            painter.drawLine(QPointF(hx, tl_y + 0.5), QPointF(hx, tl_y + tl_h - 0.5))
            self._draw_tagged_triangle(painter, hx, tl_y + tl_h + 2.0, tl_x + 3.5, tl_x + tl_w - 3.5)

        for u_s, _, _, s_acc, s_air, s_outcome in sorted(self.recent_shots, key=lambda sh: sh[5]):
            sx = tl_x + max(0.0, min(1.0, u_s)) * tl_w
            s_col = QColor(110, 200, 156, 245) if (not s_air and s_acc >= 100) else QColor(220, 102, 104, 245)
            painter.setPen(QPen(s_col, 1.8))
            painter.drawLine(QPointF(sx, tl_y - 1.5), QPointF(sx, tl_y + tl_h + 1.5))
            if s_outcome > 0:
                self._draw_shot_outcome_icon(painter, sx, tl_y - 5.2, tl_y - 5.6, s_outcome, tl_x, tl_x + tl_w)

        for u_d, _ in self.recent_deaths:
            dx = tl_x + max(0.0, min(1.0, u_d)) * tl_w
            painter.setPen(QPen(QColor(12, 14, 18, 175), 2.4))
            painter.drawLine(QPointF(dx, tl_y - 1.5), QPointF(dx, tl_y + tl_h + 1.5))
            painter.setPen(QPen(QColor(242, 76, 84, 230), 1.4))
            painter.drawLine(QPointF(dx, tl_y - 1.5), QPointF(dx, tl_y + tl_h + 1.5))
            bx = max(tl_x + 6.0, min(tl_x + tl_w - 6.0, dx))
            self._draw_death_badge(painter, bx, tl_y + tl_h * 0.5, radius=5.4)

    def _paint_graph_body(self, painter: QPainter, s: float, w_log: float, thresh_spd: float):
        g_x, g_y, g_w, g_h = 8.0, 34.0, max(80.0, w_log - 16.0), 58.0
        g_rect = QRectF(g_x, g_y, g_w, g_h)
        ad_h = 4.0
        ad_y = g_y + g_h - ad_h
        plot_top = g_y + 3.0
        plot_bot = ad_y - 1.5
        plot_h = plot_bot - plot_top

        def spd_to_y(v: float) -> float:
            return plot_bot - (min(250.0, max(0.0, v)) / 250.0) * plot_h

        painter.setBrush(QColor(17, 19, 23, 225))
        painter.setPen(QPen(QColor(46, 51, 60, 190), 1.0))
        painter.drawRoundedRect(g_rect, 2.5, 2.5)

        painter.save()
        clip_g = QPainterPath()
        clip_g.addRoundedRect(g_rect, 2.5, 2.5)
        painter.setClipPath(clip_g)

        if self.spans:
            for u0, u1, lat in self.spans:
                if lat == 0:
                    continue
                sx = g_x + u0 * g_w
                sw = max(1.0, (u1 - u0) * g_w)
                if lat == KEY_A:
                    tint_col = QColor(72, 123, 176, 36)
                    rib_col = QColor(72, 123, 176, 220)
                elif lat == KEY_D:
                    tint_col = QColor(196, 158, 92, 34)
                    rib_col = QColor(196, 158, 92, 215)
                else:
                    tint_col = QColor(194, 82, 84, 52)
                    rib_col = QColor(194, 82, 84, 230)
                painter.fillRect(QRectF(sx, g_y, sw, ad_y - g_y), tint_col)
                painter.fillRect(QRectF(sx, ad_y, sw, ad_h), rib_col)

        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        painter.drawLine(QPointF(g_x, ad_y), QPointF(g_x + g_w, ad_y))

        alive_samples = [smp for smp in self.vel_samples if smp[4]]
        th_pts: list[QPointF] = []
        if alive_samples:
            first_y = spd_to_y(alive_samples[0][2] * ACCURATE_SPEED_RATIO)
            last_x = g_x
            last_y = first_y
            th_pts.append(QPointF(g_x, first_y))
            for u_v, _, m_v, _, _ in alive_samples:
                px = g_x + max(0.0, min(1.0, u_v)) * g_w
                py = spd_to_y(m_v * ACCURATE_SPEED_RATIO)
                if abs(py - last_y) > 1e-3:
                    if px > last_x + 1e-4:
                        th_pts.append(QPointF(last_x, last_y))
                    th_pts.append(QPointF(px, py))
                    last_y = py
                last_x = px
            end_x = g_x + g_w if alive_samples[-1][0] < 1.0 else last_x
            if end_x > th_pts[-1].x() + 1e-4 or abs(last_y - th_pts[-1].y()) > 1e-3:
                th_pts.append(QPointF(end_x, last_y))
        else:
            flat_y = spd_to_y(thresh_spd)
            th_pts = [QPointF(g_x, flat_y), QPointF(g_x + g_w, flat_y)]

        zone_poly = QPolygonF(th_pts + [QPointF(g_x + g_w, plot_bot), QPointF(g_x, plot_bot)])
        min_th_y = min(pt.y() for pt in th_pts)
        zone_grad = QLinearGradient(0.0, min_th_y, 0.0, plot_bot)
        zone_grad.setColorAt(0.0, QColor(95, 179, 139, 58))
        zone_grad.setColorAt(1.0, QColor(95, 179, 139, 16))
        painter.setPen(Qt.NoPen)
        painter.setBrush(zone_grad)
        painter.drawPolygon(zone_poly)

        th_pen = QPen(QColor(156, 224, 188, 180), 1.0)
        th_pen.setDashPattern([3.0, 3.0])
        painter.setPen(th_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(QPolygonF(th_pts))

        if self.weapon_max_speed < 250:
            ceil_y = spd_to_y(float(self.weapon_max_speed))
            painter.setPen(QPen(QColor(154, 164, 178, 38), 0.8))
            painter.drawLine(QPointF(g_x, ceil_y), QPointF(g_x + g_w, ceil_y))

        painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        for frac_g in (0.25, 0.50, 0.75):
            gx = g_x + g_w * frac_g
            painter.drawLine(QPointF(gx, g_y), QPointF(gx, ad_y))

        if not self.overlay.edit_mode:
            th_right_y = th_pts[-1].y()
            self._draw_hud_text(
                painter,
                QRectF(g_x + g_w - 30.0, max(g_y + 1.0, th_right_y - 10.5), 27.0, 10.0),
                Qt.AlignRight | Qt.AlignBottom,
                f"{int(round(thresh_spd))}",
                7.5,
                QFont.Normal,
                QColor(148, 216, 180, 175),
                s,
            )

        for u_h in self.recent_hits:
            hx = g_x + max(0.0, min(1.0, u_h)) * g_w
            painter.setPen(QPen(QColor(15, 17, 20, 145), 2.0))
            painter.drawLine(QPointF(hx, g_y + 0.5), QPointF(hx, g_y + g_h - 0.5))
            hit_pen = QPen(QColor(214, 132, 255, 215), 1.2)
            hit_pen.setDashPattern([2.0, 2.0])
            painter.setPen(hit_pen)
            painter.drawLine(QPointF(hx, g_y + 0.5), QPointF(hx, g_y + g_h - 0.5))

        segs: list[tuple[QPointF, QPointF, QColor]] = []
        n_vel = len(self.vel_samples)
        for i in range(n_vel - 1):
            u0, s0, m0, air0, al0 = self.vel_samples[i]
            u1, s1, m1, air1, al1 = self.vel_samples[i + 1]
            if not al0 or not al1:
                continue
            du = u1 - u0
            if du <= 0.0 or du > 0.15:
                continue
            p0 = QPointF(g_x + max(0.0, min(1.0, u0)) * g_w, spd_to_y(s0))
            p1 = QPointF(g_x + max(0.0, min(1.0, u1)) * g_w, spd_to_y(s1))
            th0 = m0 * ACCURATE_SPEED_RATIO
            th1 = m1 * ACCURATE_SPEED_RATIO
            if not air0 and not air1 and (s0 <= th0) != (s1 <= th1):
                denom = (s1 - s0) - (th1 - th0)
                if abs(denom) > 1e-6:
                    t_c = max(0.0, min(1.0, (th0 - s0) / denom))
                    if 0.0 < t_c < 1.0:
                        sc = s0 + t_c * (s1 - s0)
                        pm = QPointF(p0.x() + t_c * (p1.x() - p0.x()), spd_to_y(sc))
                        c_a = self._vel_seg_color(s0, m0, False)
                        c_b = self._vel_seg_color(s1, m1, False)
                        segs.append((p0, pm, c_a))
                        segs.append((pm, p1, c_b))
                        continue
            segs.append((p0, p1, self._vel_seg_color(0.5 * (s0 + s1), m1, air0 or air1)))

        if self.recent_deaths and alive_samples:
            for u_d, d_spd in self.recent_deaths:
                prev_alive = [smp for smp in alive_samples if smp[0] <= u_d]
                if prev_alive:
                    lu, ls, lm, lair, _ = prev_alive[-1]
                    if 0.0 < (u_d - lu) <= 0.08:
                        p0 = QPointF(g_x + max(0.0, min(1.0, lu)) * g_w, spd_to_y(ls))
                        p1 = QPointF(g_x + max(0.0, min(1.0, u_d)) * g_w, spd_to_y(d_spd))
                        segs.append((p0, p1, self._vel_seg_color(0.5 * (ls + d_spd), lm, lair)))

        if segs:
            runs: list[tuple[int, QColor, list[QPointF]]] = []
            for p0, p1, seg_col in segs:
                rgba_key = seg_col.rgba()
                if (
                    runs
                    and runs[-1][0] == rgba_key
                    and abs(p0.x() - runs[-1][2][-1].x()) <= 1e-4
                    and abs(p0.y() - runs[-1][2][-1].y()) <= 1e-4
                ):
                    runs[-1][2].append(p1)
                else:
                    runs.append((rgba_key, seg_col, [p0, p1]))

            back_path = QPainterPath()
            prev_back_pt: QPointF | None = None
            color_paths: dict[int, tuple[QColor, QPainterPath, QPointF]] = {}
            for rgba_key, col_obj, pts in runs:
                if (
                    prev_back_pt is None
                    or abs(pts[0].x() - prev_back_pt.x()) > 1e-4
                    or abs(pts[0].y() - prev_back_pt.y()) > 1e-4
                ):
                    back_path.moveTo(pts[0])
                for pt in pts[1:]:
                    back_path.lineTo(pt)
                prev_back_pt = pts[-1]

                entry = color_paths.get(rgba_key)
                if entry is None:
                    cp = QPainterPath()
                    cp.moveTo(pts[0])
                    for pt in pts[1:]:
                        cp.lineTo(pt)
                    color_paths[rgba_key] = (col_obj, cp, pts[-1])
                else:
                    ec_col, cp, prev_cp_pt = entry
                    if abs(pts[0].x() - prev_cp_pt.x()) > 1e-4 or abs(pts[0].y() - prev_cp_pt.y()) > 1e-4:
                        cp.moveTo(pts[0])
                    for pt in pts[1:]:
                        cp.lineTo(pt)
                    color_paths[rgba_key] = (ec_col, cp, pts[-1])

            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(10, 12, 15, 165), 3.0, Qt.SolidLine, Qt.RoundCap, Qt.BevelJoin))
            painter.drawPath(back_path)
            for col_obj, cp, _ in color_paths.values():
                painter.setPen(QPen(col_obj, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.BevelJoin))
                painter.drawPath(cp)

        if self.vel_samples and self.vel_samples[-1][4] and self.vel_samples[-1][0] >= 0.95:
            lu, ls, lm, lair, _ = self.vel_samples[-1]
            lp = QPointF(g_x + max(0.0, min(1.0, lu)) * g_w, spd_to_y(ls))
            lcol = self._vel_seg_color(ls, lm, lair)
            painter.setPen(QPen(QColor(14, 16, 19, 230), 1.0))
            painter.setBrush(lcol)
            painter.drawEllipse(lp, 2.1, 2.1)

        for u_s, s_spd, _, s_acc, s_air, s_outcome in sorted(self.recent_shots, key=lambda sh: sh[5]):
            sx = g_x + max(0.0, min(1.0, u_s)) * g_w
            sy = spd_to_y(float(s_spd))
            is_acc = (not s_air) and s_acc >= 100
            s_col = QColor(110, 210, 160, 245) if is_acc else QColor(230, 96, 98, 245)
            line_alpha = 190 if s_outcome > 0 else 130
            line_w = 1.35 if s_outcome > 0 else 1.15
            painter.setPen(QPen(QColor(s_col.red(), s_col.green(), s_col.blue(), line_alpha), line_w))
            painter.drawLine(QPointF(sx, g_y), QPointF(sx, g_y + g_h))
            painter.setPen(QPen(QColor(14, 16, 19, 235), 1.1))
            painter.setBrush(s_col)
            painter.drawEllipse(QPointF(sx, sy), 2.6, 2.6)

        for u_d, _ in self.recent_deaths:
            dx = g_x + max(0.0, min(1.0, u_d)) * g_w
            painter.setPen(QPen(QColor(235, 64, 72, 38), 3.6))
            painter.drawLine(QPointF(dx, g_y), QPointF(dx, g_y + g_h))
            painter.setPen(QPen(QColor(12, 14, 18, 175), 2.2))
            painter.drawLine(QPointF(dx, g_y), QPointF(dx, g_y + g_h))
            painter.setPen(QPen(QColor(242, 76, 84, 225), 1.4))
            painter.drawLine(QPointF(dx, g_y), QPointF(dx, g_y + g_h))

        painter.restore()

        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(54, 60, 71, 200), 1.0))
        painter.drawRoundedRect(g_rect, 2.5, 2.5)

        for u_h in self.recent_hits:
            hx = g_x + max(0.0, min(1.0, u_h)) * g_w
            self._draw_tagged_triangle(painter, hx, g_y + g_h + 2.0, g_x + 3.5, g_x + g_w - 3.5)

        for u_s, _, _, _, _, s_outcome in sorted(self.recent_shots, key=lambda sh: sh[5]):
            if s_outcome > 0:
                sx = g_x + max(0.0, min(1.0, u_s)) * g_w
                self._draw_shot_outcome_icon(painter, sx, g_y - 4.8, g_y - 5.2, s_outcome, g_x, g_x + g_w)

        for u_d, d_spd in self.recent_deaths:
            dx = max(g_x + 7.5, min(g_x + g_w - 7.5, g_x + max(0.0, min(1.0, u_d)) * g_w))
            dy = max(plot_top + 7.5, min(plot_bot - 7.5, spd_to_y(d_spd)))
            self._draw_death_badge(painter, dx, dy, radius=6.2)

    def _draw_marker_legend(self, painter: QPainter, s: float, w_log: float) -> float | None:
        sep_x = w_log - 54.0
        right_x = sep_x - 6.0
        min_left = 132.0 if self.overlay.edit_mode else 90.0
        min_left_compact = 132.0 if self.overlay.edit_mode else 88.0

        hit_lbl = t("hud.strafe.hit")
        kill_lbl = t("hud.strafe.kill")
        tiers = [
            ([("hit", hit_lbl, 4.6), ("kill", kill_lbl, 5.6), ("tag", t("hud.strafe.tagged"), 5.8)], 8.5, 2.5, 6.5, min_left),
            ([("hit", hit_lbl, 4.6), ("kill", kill_lbl, 5.6), ("tag", t("hud.strafe.tag_short"), 5.8)], 8.0, 2.2, 5.0, min_left_compact),
        ]

        chosen = None
        for items, font_px, icon_gap, item_gap, tier_min_left in tiers:
            f = QFont()
            f.setFamilies(hud_font_families())
            f.setWeight(QFont.Normal)
            f.setPixelSize(max(7, int(round(font_px * s))))
            fm = QFontMetricsF(f)
            measured = []
            total_w = 0.0
            for idx, (kind, label, icon_w) in enumerate(items):
                tw = fm.horizontalAdvance(label) / max(0.01, s)
                measured.append((kind, label, icon_w, tw))
                total_w += icon_w + icon_gap + tw
                if idx + 1 < len(items):
                    total_w += item_gap
            left_x = right_x - total_w
            if left_x >= tier_min_left:
                chosen = (measured, font_px, icon_gap, item_gap, left_x)
                break

        if chosen is None:
            return None

        measured, font_px, icon_gap, item_gap, left_x = chosen

        painter.setPen(QPen(QColor(154, 164, 178, 55), 0.9))
        painter.drawLine(QPointF(sep_x, 11.5), QPointF(sep_x, 18.5))

        x = left_x
        cy = 15.0
        for kind, label, icon_w, tw in measured:
            icx = x + icon_w * 0.5
            if kind == "hit":
                dr = 2.2
                diamond = QPolygonF(
                    [
                        QPointF(icx, cy - dr),
                        QPointF(icx + dr, cy),
                        QPointF(icx, cy + dr),
                        QPointF(icx - dr, cy),
                    ]
                )
                painter.setPen(QPen(QColor(15, 17, 20, 225), 0.95))
                painter.setBrush(QColor(242, 246, 252, 255))
                painter.drawPolygon(diamond)
            elif kind == "kill":
                painter.save()
                painter.translate(icx, cy)
                painter.scale(0.85, 0.85)
                self._draw_kill_skull(painter, 0.0, 0.2)
                painter.restore()
            else:
                half_w = 2.8
                top_y = 12.7
                bot_y = 17.3
                tri = QPolygonF(
                    [
                        QPointF(icx - half_w, top_y),
                        QPointF(icx + half_w, top_y),
                        QPointF(icx, bot_y),
                    ]
                )
                painter.setPen(QPen(QColor(15, 17, 20, 220), 0.85))
                painter.setBrush(QColor(204, 114, 252, 245))
                painter.drawPolygon(tri)

            self._draw_hud_text(
                painter,
                QRectF(x + icon_w + icon_gap, 7.0, tw + 3.0, 15.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                label,
                font_px,
                QFont.Normal,
                QColor("#9aa4b2"),
                s,
            )
            x += icon_w + icon_gap + tw + item_gap

        return left_x

    def paintEvent(self, event):
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.edit_mode:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        w_log = self._logical_width()
        s = self.width() / max(1.0, w_log)
        painter.scale(s, s)

        hud_alpha = float(self.overlay.cfg.get("hud_alpha", 0.60))
        bg_alpha = max(30, min(240, int(round(255 * hud_alpha))))

        card_h = self._logical_height()
        card = QRectF(1.0, 1.0, w_log - 2.0, card_h - 2.0)
        painter.setBrush(QColor(21, 23, 26, bg_alpha))
        painter.setPen(QPen(QColor(54, 60, 71, min(230, bg_alpha + 45)), 1.0))
        painter.drawRoundedRect(card, 4.0, 4.0)

        thresh_spd = self.weapon_max_speed * ACCURATE_SPEED_RATIO

        speed_int = max(0, int(round(self.display_speed)))
        spd_col = QColor("#f0f4f8") if speed_int > 0 else QColor("#7c8490")

        self._draw_hud_text(painter, QRectF(6.0, 5.0, 34.0, 19.0), Qt.AlignLeft | Qt.AlignVCenter, str(speed_int), 14.5, QFont.DemiBold, spd_col, s)
        self._draw_hud_text(painter, QRectF(41.0, 7.0, 24.0, 16.0), Qt.AlignLeft | Qt.AlignVCenter, "u/s", 9.5, QFont.Normal, QColor("#9aa4b2"), s)

        if not self.overlay.edit_mode:
            self._draw_hud_text(
                painter,
                QRectF(68.0, 7.0, 52.0, 16.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                f"≤{int(round(thresh_spd))}",
                10.0,
                QFont.Normal,
                QColor("#7c8490"),
                s,
            )

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#487bb0"))
        painter.drawRoundedRect(QRectF(w_log - 48.0, 12.0, 6.0, 6.0), 1.5, 1.5)
        painter.setBrush(QColor(196, 158, 92, 225))
        painter.drawRoundedRect(QRectF(w_log - 26.0, 12.0, 6.0, 6.0), 1.5, 1.5)

        self._draw_hud_text(painter, QRectF(w_log - 40.0, 7.0, 12.0, 15.0), Qt.AlignLeft | Qt.AlignVCenter, "A", 9.5, QFont.Normal, QColor("#9aa4b2"), s)
        self._draw_hud_text(painter, QRectF(w_log - 18.0, 7.0, 12.0, 15.0), Qt.AlignLeft | Qt.AlignVCenter, "D", 9.5, QFont.Normal, QColor("#9aa4b2"), s)

        legend_left = self._draw_marker_legend(painter, s, w_log)

        if self._is_graph_style():
            self._paint_graph_body(painter, s, w_log, thresh_spd)
        else:
            self._paint_gauge_body(painter, w_log, thresh_spd)

        if self.overlay.edit_mode:
            pill_y = (card_h - 18.0) * 0.36
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(138, 178, 224, 190))
            painter.drawRoundedRect(QRectF(1.8, pill_y, 2.4, 16.0), 1.2, 1.2)
            painter.drawRoundedRect(QRectF(w_log - 4.2, pill_y, 2.4, 16.0), 1.2, 1.2)

        title_rect = QRectF(68.0, 2.0, max(60.0, w_log - 122.0), 12.0)
        if self.overlay.edit_mode and legend_left is not None and (title_rect.right() + 4.0) > legend_left:
            title_rect = QRectF(64.0, 2.0, max(54.0, (legend_left - 4.0) - 64.0), 12.0)

        self._draw_edit_chrome(
            painter,
            s,
            title_rect=title_rect,
            title_align=Qt.AlignHCenter | Qt.AlignTop,
        )
