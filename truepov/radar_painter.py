from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)

from truepov.config import (
    C4_DECAY_SEC,
    DEATH_X_DECAY_SEC,
    DEATH_X_DYING_FADE_SEC,
    ELEV_ARROW_THRESHOLD,
    HUD_FONT_FAMILIES,
    POV_CONE_FOV_DEG,
    Q_DECAY_SEC,
    RADAR_FLOOR_FADE_SEC,
)
from truepov.hud_widgets import CS_COLORS
from truepov.i18n import t, ui_font_families

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay

_RADAR_MIP_SIZES = (1024, 724, 512, 362, 256, 181)


def _build_radar_mipmaps(pixmap: QPixmap | None) -> list[tuple[int, QPixmap]]:
    if pixmap is None or pixmap.isNull():
        return []
    max_dim = max(pixmap.width(), pixmap.height())
    base_img = pixmap.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
    mips: list[tuple[int, QPixmap]] = []
    for sz in reversed(_RADAR_MIP_SIZES):
        if sz < max_dim:
            scaled = base_img.scaled(sz, sz, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            mips.append((sz, QPixmap.fromImage(scaled)))
    mips.append((max_dim, pixmap))
    return mips


def _pick_radar_mipmap(
    mipmaps: list[tuple[int, QPixmap]],
    fallback: QPixmap,
    target_px: float,
) -> QPixmap:
    if not mipmaps:
        return fallback
    threshold = target_px * 0.98
    for sz, pm in mipmaps:
        if sz >= threshold:
            return pm
    return mipmaps[-1][1]


def draw_chevron(painter: QPainter, x: float, y: float, yaw: float, dist: float, size: float, color: QColor) -> None:
    painter.save()
    painter.translate(x, y)
    painter.rotate(-yaw)
    poly = QPolygonF(
        [
            QPointF(dist + size * 1.14, 0.0),
            QPointF(dist - size * 0.28, -size * 0.78),
            QPointF(dist - size * 0.28, size * 0.78),
        ]
    )
    painter.setBrush(color)
    painter.setPen(QPen(QColor(15, 18, 22, 120), size * 0.08))
    painter.drawPolygon(poly)
    painter.restore()


def draw_voice_ring(painter: QPainter, mx: float, my: float, dot_r: float, alpha: float) -> None:
    a = max(0.0, min(1.0, float(alpha)))
    if a <= 0.02:
        return
    ring_r = dot_r * 1.60
    stroke_w = dot_r * 0.26
    painter.save()
    painter.setBrush(QColor(68, 208, 56, int(round(48 * a))))
    painter.setPen(QPen(QColor(84, 226, 66, int(round(225 * a))), stroke_w))
    painter.drawEllipse(QPointF(mx, my), ring_r, ring_r)
    painter.restore()


def draw_c4_pack(
    painter: QPainter,
    x: float,
    y: float,
    size: float,
    style: str,
    tick: float,
    tickrate: float,
    carrier_color: QColor | None = None,
    alpha: float = 1.0,
    show_pulse: bool = True,
) -> None:
    alpha = max(0.0, min(1.0, float(alpha)))
    if alpha <= 0.005:
        return
    painter.save()
    if alpha < 0.999:
        painter.setOpacity(painter.opacity() * alpha)
    painter.translate(x, y)

    period = max(1.0, 0.75 * tickrate)
    phase = (tick % period) / period
    flash = (1.0 - phase) ** 2.2
    if style == "planted":
        glow_r = size * (1.45 + 0.55 * flash)
        glow_grad = QRadialGradient(0.0, 0.0, glow_r)
        glow_grad.setColorAt(0.0, QColor(255, 36, 28, int(195 * (0.25 + 0.75 * flash))))
        glow_grad.setColorAt(0.55, QColor(255, 24, 20, int(95 * (0.20 + 0.80 * flash))))
        glow_grad.setColorAt(1.0, QColor(255, 20, 20, 0))
        painter.setBrush(glow_grad)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(0.0, 0.0), glow_r, glow_r)
        if show_pulse:
            for off in (0.0, 0.35):
                rp = (phase - off) % 1.0
                pulse_r = size * (0.90 + rp * 2.05)
                pulse_a = int(185 * ((1.0 - rp) ** 1.35))
                if pulse_a > 2:
                    painter.setBrush(Qt.NoBrush)
                    painter.setPen(QPen(QColor(255, 78, 68, pulse_a), size * 0.11))
                    painter.drawEllipse(QPointF(0, 0), pulse_r, pulse_r)
    elif show_pulse and style in ("dropped_t", "dropped_ct"):
        pulse_r = size * (0.85 + phase * 1.60)
        pulse_a = int(155 * (1.0 - phase))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(235, 95, 85, pulse_a), size * 0.11))
        painter.drawEllipse(QPointF(0, 0), pulse_r, pulse_r)

    if style == "dropped_t":
        fill = QColor(248, 248, 248)
        detail = QColor(120, 124, 130)
    elif style == "carried_t":
        fill = carrier_color if carrier_color is not None else QColor(236, 134, 38)
        detail = QColor(28, 28, 32, 200)
    elif style == "planted":
        fill = QColor(int(205 + 50 * flash), int(24 + 24 * flash), int(22 + 18 * flash))
        detail = QColor(int(78 + 52 * flash), int(12 + 10 * flash), int(12 + 10 * flash))
    else:
        fill = QColor(232, 52, 42)
        detail = QColor(78, 16, 14)

    w, h = size * 1.68, size * 1.12
    painter.setBrush(fill)
    painter.setPen(QPen(QColor(18, 20, 22, 210), size * 0.10))
    painter.drawRoundedRect(QRectF(-w / 2, -h / 2, w, h), size * 0.14, size * 0.14)
    if style == "planted" and flash > 0.05:
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(255, 85, 72, int(170 * flash)), size * 0.10))
        painter.drawRoundedRect(QRectF(-w / 2, -h / 2, w, h), size * 0.14, size * 0.14)

    painter.save()
    painter.scale(h / 24.0, h / 24.0)
    wn = w * (24.0 / h)
    f = QFont("Segoe UI", 10, QFont.Bold)
    f.setPixelSize(11)
    painter.setFont(f)
    painter.setPen(detail)
    painter.drawText(QRectF(-wn * 0.48, -11.0, wn * 0.50, 22.0), Qt.AlignCenter, "C4")
    painter.restore()

    painter.setBrush(detail)
    painter.setPen(Qt.NoPen)
    painter.drawRect(QRectF(w * 0.05, -h * 0.34, w * 0.34, h * 0.34))
    dot_s = w * 0.08
    for dx in (w * 0.07, w * 0.18, w * 0.29):
        painter.drawRect(QRectF(dx, h * 0.14, dot_s, dot_s))
    painter.restore()


def draw_elev_arrow(
    painter: QPainter,
    enabled: bool,
    mx: float,
    my: float,
    pz: float,
    pov_z: float,
    dot_r: float,
    rot_deg: float,
    ref_zoom: float,
) -> None:
    if not enabled:
        return
    dz = pz - pov_z
    if abs(dz) <= ELEV_ARROW_THRESHOLD:
        return
    painter.save()
    painter.translate(mx, my)
    painter.rotate(-rot_deg)
    off_y = -dot_r * 1.38 if dz > 0 else dot_r * 1.38
    tw = dot_r * 0.48
    th = dot_r * 0.42
    if dz > 0:
        tri = QPolygonF([QPointF(0.0, off_y - th), QPointF(tw, off_y + th * 0.6), QPointF(-tw, off_y + th * 0.6)])
    else:
        tri = QPolygonF([QPointF(0.0, off_y + th), QPointF(tw, off_y - th * 0.6), QPointF(-tw, off_y - th * 0.6)])
    painter.setBrush(QColor(255, 255, 255, 210))
    painter.setPen(QPen(QColor(15, 18, 22, 190), 0.9 / ref_zoom))
    painter.drawPolygon(tri)
    painter.restore()


def draw_site_label(
    painter: QPainter,
    path: QPainterPath,
    x: float,
    y: float,
    clamped: bool,
) -> None:
    opacity = 0.70 if clamped else 0.40
    shadow_alpha = int(round(190 * opacity))
    fill_alpha = int(round(255 * opacity))
    painter.save()
    painter.translate(x, y)
    painter.setPen(Qt.NoPen)
    painter.save()
    painter.translate(1.2, 1.2)
    painter.fillPath(path, QColor(17, 17, 17, shadow_alpha))
    painter.restore()
    painter.fillPath(path, QColor(255, 204, 0, fill_alpha))
    painter.restore()


def _paint_edit_chrome(overlay: TruePovOverlay, painter: QPainter, border_alpha: int) -> None:
    painter.save()
    painter.setPen(QPen(QColor(72, 123, 176, max(border_alpha, 200)), 1.2))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(QRectF(0.5, 0.5, float(overlay.width()) - 1.0, float(overlay.height()) - 1.0), 6, 6)

    title_txt = t("hud.title.radar")
    tf = QFont()
    tf.setFamilies(ui_font_families())
    tf.setWeight(QFont.DemiBold)
    tf.setPixelSize(10)
    pill_w = min(max(44.0, QFontMetricsF(tf).horizontalAdvance(title_txt) + 12.0), max(44.0, float(overlay.width()) - 10.0))
    title_pill = QRectF(5.0, 5.0, pill_w, 16.0)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(18, 20, 24, 215))
    painter.drawRoundedRect(title_pill, 3.0, 3.0)
    painter.setFont(tf)
    painter.setPen(QColor("#b8c6d8"))
    painter.drawText(title_pill, Qt.AlignCenter, title_txt)

    grip = QRectF(float(overlay.width()) - 24.0, float(overlay.height()) - 24.0, 20.0, 20.0)
    painter.setBrush(QColor(31, 35, 41, 230))
    painter.setPen(QPen(QColor(72, 123, 176, 200), 1.0))
    painter.drawRoundedRect(grip, 4.0, 4.0)
    gf = QFont()
    gf.setFamilies(ui_font_families())
    gf.setWeight(QFont.Bold)
    gf.setPixelSize(11)
    painter.setFont(gf)
    painter.setPen(QColor("#dcdfe4"))
    painter.drawText(grip, Qt.AlignCenter, "↘")
    painter.restore()


def _paint_radar_background(overlay: TruePovOverlay, painter: QPainter, w: float, h: float, radius: float) -> None:
    raw_alpha = int(255 * overlay.cfg["bg_alpha"])
    alpha_val = max(12, raw_alpha) if overlay.edit_mode else raw_alpha
    bg_key = (int(round(h)), bool(overlay.cfg["square"]), alpha_val)
    if bg_key != overlay._radar_bg_cache_key or overlay._radar_bg_clip is None or overlay._radar_bg_brush is None:
        clip = QPainterPath()
        if overlay.cfg["square"]:
            clip.addRoundedRect(QRectF(w * 0.06, h * 0.06, w * 0.88, h * 0.88), 8, 8)
        else:
            clip.addEllipse(QPointF(w / 2, h / 2), radius, radius)
        bg_grad = QRadialGradient(w / 2, h / 2, radius * 1.05)
        bg_grad.setColorAt(0.0, QColor(16, 19, 23, alpha_val))
        bg_grad.setColorAt(0.70, QColor(11, 14, 18, alpha_val))
        bg_grad.setColorAt(1.0, QColor(6, 8, 11, min(255, alpha_val + 25)))
        overlay._radar_bg_cache_key = bg_key
        overlay._radar_bg_clip = clip
        overlay._radar_bg_brush = bg_grad
    painter.setClipPath(overlay._radar_bg_clip)
    painter.fillRect(QRectF(0, 0, w, h), overlay._radar_bg_brush)


def _compute_camera(
    overlay: TruePovOverlay,
    w: float,
    h: float,
    radius: float,
    pov_mx: float,
    pov_my: float,
    pov_yaw: float,
) -> tuple[float, float, float, float]:
    if overlay.cfg["square"]:
        zoom = (min(w, h) * 0.88) / 1024.0
        return (zoom, 0.0, 512.0, 512.0)
    zoom = overlay.cfg["radar_scale"] * ((radius * 2.0) / 1024.0) * 2.15
    rot_deg = (pov_yaw - 90.0) if overlay.cfg["rotate"] else 0.0
    cam_mx, cam_my = pov_mx, pov_my
    if not overlay.cfg["always_centered"]:
        half_view = radius / max(0.01, zoom)
        if half_view >= 460:
            cam_mx, cam_my = 512.0, 512.0
        else:
            cam_mx = max(half_view, min(1024.0 - half_view, pov_mx))
            cam_my = max(half_view, min(1024.0 - half_view, pov_my))
    return (zoom, rot_deg, cam_mx, cam_my)


def _paint_map_layers(
    overlay: TruePovOverlay,
    painter: QPainter,
    w: float,
    h: float,
    cam_mx: float,
    cam_my: float,
    zoom: float,
    rot_deg: float,
    sx: float,
    pov_id: int,
    pov_z: float,
    tick: float,
) -> None:
    lower_max_z = overlay.overview.get("lower_max_z")
    has_lower = overlay.lower_pixmap is not None and lower_max_z is not None
    if has_lower:
        target_lower = 1.0 if pov_z < float(lower_max_z) else 0.0
        now_fade = time.perf_counter()
        snap = (
            not overlay._lower_floor_initialized
            or overlay._lower_floor_last_pov != pov_id
            or overlay._lower_floor_last_tick is None
            or abs(tick - overlay._lower_floor_last_tick) > overlay.tickrate * 2.0
            or (now_fade - overlay._lower_floor_last_ts) > 0.5
        )
        if snap:
            overlay._lower_floor_blend = target_lower
            overlay._lower_floor_initialized = True
        else:
            dt_fade = max(0.0, now_fade - overlay._lower_floor_last_ts)
            step = dt_fade / max(1e-3, RADAR_FLOOR_FADE_SEC)
            if target_lower > overlay._lower_floor_blend:
                overlay._lower_floor_blend = min(1.0, overlay._lower_floor_blend + step)
            elif target_lower < overlay._lower_floor_blend:
                overlay._lower_floor_blend = max(0.0, overlay._lower_floor_blend - step)
        overlay._lower_floor_last_ts = now_fade
        overlay._lower_floor_last_pov = pov_id
        overlay._lower_floor_last_tick = tick
    else:
        overlay._lower_floor_blend = 0.0
        overlay._lower_floor_initialized = False

    b = overlay._lower_floor_blend
    lower_alpha = b * b * (3.0 - 2.0 * b)
    dpr = max(1.0, float(overlay.devicePixelRatioF()))
    target_px = 1024.0 * zoom * dpr * min(1.0, sx)
    dst_rect = QRectF(0.0, 0.0, 1024.0, 1024.0)

    painter.save()
    painter.translate(w / 2, h / 2)
    painter.rotate(rot_deg)
    painter.scale(zoom, zoom)
    painter.translate(-cam_mx, -cam_my)
    if lower_alpha <= 0.001 or not has_lower:
        upper_pm = _pick_radar_mipmap(overlay._radar_mipmaps, overlay.radar_pixmap, target_px)
        painter.drawPixmap(dst_rect, upper_pm, QRectF(0.0, 0.0, float(upper_pm.width()), float(upper_pm.height())))
    elif lower_alpha >= 0.999:
        lower_pm = _pick_radar_mipmap(overlay._lower_mipmaps, overlay.lower_pixmap, target_px)
        painter.drawPixmap(dst_rect, lower_pm, QRectF(0.0, 0.0, float(lower_pm.width()), float(lower_pm.height())))
    else:
        upper_pm = _pick_radar_mipmap(overlay._radar_mipmaps, overlay.radar_pixmap, target_px)
        lower_pm = _pick_radar_mipmap(overlay._lower_mipmaps, overlay.lower_pixmap, target_px)
        painter.setOpacity(1.0 - lower_alpha)
        painter.drawPixmap(dst_rect, upper_pm, QRectF(0.0, 0.0, float(upper_pm.width()), float(upper_pm.height())))
        painter.setOpacity(lower_alpha)
        painter.drawPixmap(dst_rect, lower_pm, QRectF(0.0, 0.0, float(lower_pm.width()), float(lower_pm.height())))
    painter.restore()


def _paint_bomb_sites(
    overlay: TruePovOverlay,
    painter: QPainter,
    w: float,
    h: float,
    radius: float,
    cam_mx: float,
    cam_my: float,
    zoom: float,
    cos_r: float,
    sin_r: float,
) -> tuple[list[tuple[str, float, float]], int]:
    clamped_sites: list[tuple[str, float, float]] = []
    bombs = overlay.overview.get("bombs") or {}
    map_scale = max(0.1, float(overlay.overview.get("scale", 5.0)))
    zoom_ref = 368.0 * 0.45 * (0.88 / 1024.0) * 2.15
    world_px_scale = (zoom / max(1e-6, zoom_ref)) * (5.0 / map_scale)
    base_pt = max(7, min(max(12, int(round(h * 0.10))), int(round(16.0 * world_px_scale))))
    out_pt = max(10, int(round(16.0 * (h / 368.0) * 1.15 * max(0.75, min(1.10, 5.0 / map_scale)))))
    if bombs:
        for site_label, norm_xy in bombs.items():
            bx, by = norm_xy[0] * 1024.0, norm_xy[1] * 1024.0
            dx_m = (bx - cam_mx) * zoom
            dy_m = (by - cam_my) * zoom
            sx_b = dx_m * cos_r - dy_m * sin_r
            sy_b = dx_m * sin_r + dy_m * cos_r
            clamped = False
            if not overlay.cfg["square"]:
                dist_b = math.hypot(sx_b, sy_b)
                max_r = radius * 0.96
                if dist_b > max_r:
                    sx_b *= max_r / dist_b
                    sy_b *= max_r / dist_b
                    clamped = True
            else:
                sx_b = max(-w * 0.42, min(w * 0.42, sx_b))
                sy_b = max(-h * 0.42, min(h * 0.42, sy_b))
            if clamped:
                clamped_sites.append((site_label, w / 2 + sx_b, h / 2 + sy_b))
            else:
                overlay._draw_site_label(painter, w / 2 + sx_b, h / 2 + sy_b, site_label, base_pt, False)
    return (clamped_sites, out_pt)


def _paint_utility_overlays(
    overlay: TruePovOverlay,
    painter: QPainter,
    tick: float,
    pov_z: float,
    icon_ref_zoom: float,
) -> None:
    if not overlay.cfg.get("radar_utility", False):
        return
    cur_tick = int(round(tick))
    map_scale = max(0.1, float(overlay.overview.get("scale", 5.5)))
    for st_f, et_f, fx, fy, fz in overlay.fires:
        if st_f <= cur_tick <= et_f:
            rem = et_f - cur_tick
            a = min(1.0, rem / 50.0) if rem < 50 else 1.0
            if abs(fz - pov_z) > ELEV_ARROW_THRESHOLD:
                a *= 0.35
            ux, uy = overlay._world_to_map_px(fx, fy)
            r_u = 135.0 / map_scale
            painter.setBrush(QColor(232, 118, 46, int(115 * a)))
            painter.setPen(QPen(QColor(246, 152, 68, int(185 * a)), 1.2 / icon_ref_zoom))
            painter.drawEllipse(QPointF(ux, uy), r_u, r_u)
    for st_s, et_s, sx_w, sy_w, sz_w in overlay.smokes:
        if st_s <= cur_tick <= et_s:
            rem = et_s - cur_tick
            a = min(1.0, rem / 96.0) if rem < 96 else 1.0
            if abs(sz_w - pov_z) > ELEV_ARROW_THRESHOLD:
                a *= 0.35
            ux, uy = overlay._world_to_map_px(sx_w, sy_w)
            r_u = 144.0 / map_scale
            painter.setBrush(QColor(214, 222, 232, int(125 * a)))
            painter.setPen(QPen(QColor(238, 242, 248, int(185 * a)), 1.2 / icon_ref_zoom))
            painter.drawEllipse(QPointF(ux, uy), r_u, r_u)


def _paint_pov_effects(
    overlay: TruePovOverlay,
    painter: QPainter,
    pov_alive: bool,
    pov_mx: float,
    pov_my: float,
    pov_yaw: float,
    pov_outside: bool,
    hud_col: QColor,
    icon_ref_zoom: float,
) -> None:
    if pov_alive and overlay._noise_circle is not None:
        world_r, n_alpha = overlay._noise_circle
        r_map = world_r / max(0.1, float(overlay.overview.get("scale", 5.5)))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(hud_col.red(), hud_col.green(), hud_col.blue(), int(105 * n_alpha)), 1.2 / icon_ref_zoom))
        painter.drawEllipse(QPointF(pov_mx, pov_my), r_map, r_map)

    if pov_alive and not pov_outside:
        painter.save()
        painter.translate(pov_mx, pov_my)
        painter.rotate(-pov_yaw)
        cone_r = 48.0 / icon_ref_zoom
        grad = QRadialGradient(0, 0, cone_r)
        grad.setColorAt(0.0, QColor(255, 255, 255, 42))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(grad)
        painter.setPen(Qt.NoPen)
        cone = QPainterPath()
        cone.moveTo(0, 0)
        cone.arcTo(-cone_r, -cone_r, cone_r * 2, cone_r * 2, -POV_CONE_FOV_DEG / 2.0, POV_CONE_FOV_DEG)
        cone.closeSubpath()
        painter.drawPath(cone)
        painter.restore()


def _paint_radar_rim(
    overlay: TruePovOverlay,
    painter: QPainter,
    w: float,
    h: float,
    radius: float,
    zoom: float,
    rot_deg: float,
    dot_r: float,
    icon_ref_zoom: float,
    fade_tick: float,
    hud_col: QColor,
    is_white_hud: bool,
    clamped_sites: list[tuple[str, float, float]],
    out_pt: int,
    dead_clamps: list[tuple[float, float, QColor]],
    fading_clamps: list[tuple[float, float, QColor]],
    player_clamps: list[tuple[float, float, QColor]],
    c4_clamps: list[tuple[float, float, str, QColor | None, float, bool]],
) -> None:
    border_alpha = 95 if is_white_hud else 185
    painter.setPen(QPen(QColor(hud_col.red(), hud_col.green(), hud_col.blue(), border_alpha), 1.5))
    painter.setBrush(Qt.NoBrush)
    if overlay.cfg["square"]:
        painter.drawRoundedRect(QRectF(w * 0.06, h * 0.06, w * 0.88, h * 0.88), 8, 8)
    else:
        painter.drawEllipse(QPointF(w / 2, h / 2), radius, radius)

    for site_label, sx_pos, sy_pos in clamped_sites:
        overlay._draw_site_label(painter, sx_pos, sy_pos, site_label, out_pt, True)

    rim_x_s = max(4.0, dot_r * 0.88 * zoom)
    rim_x_pen = max(2.0, (2.6 / icon_ref_zoom) * zoom)
    for sx_c, sy_c, x_color in dead_clamps:
        ang = math.atan2(sy_c, sx_c)
        ex = w / 2 + math.cos(ang) * (radius * 0.98)
        ey = h / 2 + math.sin(ang) * (radius * 0.98)
        painter.save()
        painter.translate(ex, ey)
        painter.setPen(QPen(x_color, rim_x_pen, Qt.SolidLine, Qt.FlatCap))
        painter.drawLine(QPointF(-rim_x_s, -rim_x_s), QPointF(rim_x_s, rim_x_s))
        painter.drawLine(QPointF(rim_x_s, -rim_x_s), QPointF(-rim_x_s, rim_x_s))
        painter.restore()

    for sx_c, sy_c, c_color in fading_clamps + player_clamps:
        ang = math.atan2(sy_c, sx_c)
        ex = w / 2 + math.cos(ang) * (radius * 0.98)
        ey = h / 2 + math.sin(ang) * (radius * 0.98)
        painter.save()
        painter.translate(ex, ey)
        painter.rotate(math.degrees(ang))
        tri = QPolygonF([QPointF(7.0, 0), QPointF(-5.0, -5.0), QPointF(-5.0, 5.0)])
        painter.setBrush(c_color)
        painter.setPen(QPen(QColor(15, 18, 22, int(220 * c_color.alpha() / 255)), 1.1))
        painter.drawPolygon(tri)
        painter.restore()

    rim_c4_size = max(6.5, dot_r * 1.45 * zoom)
    for sx_c, sy_c, c4_style, c4_col, c4_a, c4_pulse in c4_clamps:
        ang = math.atan2(sy_c, sx_c)
        ex = w / 2 + math.cos(ang) * (radius * 0.96)
        ey = h / 2 + math.sin(ang) * (radius * 0.96)
        overlay._draw_c4_pack(
            painter,
            ex,
            ey,
            rim_c4_size,
            c4_style,
            fade_tick,
            carrier_color=c4_col,
            alpha=c4_a,
            show_pulse=c4_pulse,
        )

    if not overlay.cfg["square"]:
        north_rad = math.radians(rot_deg - 90.0)
        nx = w / 2 + math.cos(north_rad) * (radius + 10.5)
        ny = h / 2 + math.sin(north_rad) * (radius + 10.5)
        painter.save()
        painter.translate(nx, ny)
        painter.rotate(rot_deg - 90.0)
        n_tri = QPolygonF([QPointF(8.0, 0.0), QPointF(-5.5, -5.0), QPointF(-5.5, 5.0)])
        painter.setBrush(QColor(255, 255, 255, 240))
        painter.setPen(QPen(QColor(15, 18, 22, 220), 1.1))
        painter.drawPolygon(n_tri)
        painter.restore()


def _paint_place_label(
    overlay: TruePovOverlay,
    painter: QPainter,
    h: float,
    pov_id: int,
    pov_alive: bool,
    tick: float,
    hud_col: QColor,
) -> None:
    place_txt = overlay._get_place_at(pov_id, int(round(tick))) if pov_alive else ""
    if not place_txt and overlay.edit_mode:
        place_txt = "Middle"
    if not place_txt:
        return
    lbl_top = h * 0.995
    lbl_h = max(20.0, float(overlay.height()) - lbl_top - 1.0)
    lbl_max_w = max(10.0, float(overlay.width()) - (34.0 if overlay.edit_mode else 8.0))
    lbl_rect = QRectF(4.0, lbl_top, lbl_max_w, lbl_h)
    pf = QFont()
    pf.setFamilies(HUD_FONT_FAMILIES)
    pf.setWeight(QFont.Bold)
    pf.setPixelSize(max(14, int(round(h * 0.068))))
    pf.setStyleStrategy(QFont.PreferAntialias)
    painter.setFont(pf)
    elided_place = QFontMetricsF(pf).elidedText(place_txt, Qt.ElideRight, lbl_max_w)
    painter.setPen(QColor(0, 0, 0, 65))
    painter.drawText(lbl_rect.translated(1.2, 1.2), Qt.AlignHCenter | Qt.AlignVCenter, elided_place)
    painter.setPen(QColor(hud_col.red(), hud_col.green(), hud_col.blue(), 180))
    painter.drawText(lbl_rect, Qt.AlignHCenter | Qt.AlignVCenter, elided_place)


def _resolve_c4_visibility(
    overlay: TruePovOverlay,
    p_states: list,
    teammates: set[int],
    pov_team: int,
    tick: float,
    fade_round_start: int,
) -> tuple[tuple | None, str, int, tuple, bool, tuple[dict, float] | None]:
    cur_fi = (
        max(0, min(len(overlay.c4_per_frame) - 1, int(round(overlay._tick_to_frame(tick)))))
        if overlay.c4_per_frame
        else -1
    )
    demo_c4 = overlay.c4_per_frame[cur_fi] if cur_fi >= 0 else None
    c4_spot_idxs = demo_c4[5] if demo_c4 is not None else ()
    c4_info = demo_c4[:5] if demo_c4 is not None else None
    c4_state = c4_info[0] if c4_info is not None else "none"
    c4_carrier_id = c4_info[4] if c4_info is not None else -1

    ground_c4_visible_now = False
    enemy_carrier_spotted_now = False
    if c4_info is not None and overlay.pov_mode and pov_team == 3:
        if c4_state in ("dropped", "planted"):
            ground_c4_visible_now = any(s in teammates for s in c4_spot_idxs)
        elif c4_state == "carried" and c4_carrier_id >= 0:
            cp = next((p for p in p_states if p[0] == c4_carrier_id), None)
            if cp is not None and cp[6] == 1 and cp[5] != pov_team:
                enemy_carrier_spotted_now = any(s in teammates for s in cp[9]) or any(
                    s in teammates for s in c4_spot_idxs
                )

    fading_c4: tuple[dict, float] | None = None
    if (
        overlay.pov_mode
        and pov_team == 3
        and c4_info is not None
        and not ground_c4_visible_now
        and not enemy_carrier_spotted_now
        and overlay.last_seen_c4 is not None
        and overlay.last_seen_c4["tick"] >= fade_round_start
        and overlay.last_seen_c4["tick"] <= tick + 4.0
    ):
        age_c4 = max(0.0, (tick - overlay.last_seen_c4["tick"]) / overlay.tickrate)
        if age_c4 < C4_DECAY_SEC:
            c4_alpha = max(0.0, 1.0 - age_c4 / C4_DECAY_SEC)
            if c4_alpha > 0.01:
                fading_c4 = (overlay.last_seen_c4, c4_alpha)

    return (c4_info, c4_state, c4_carrier_id, c4_spot_idxs, ground_c4_visible_now, fading_c4)


def paint_radar(overlay: TruePovOverlay, painter: QPainter) -> None:
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

    sx = overlay._x_stretch()
    h = float(overlay.radar_size())
    w = h
    radius = h * 0.44

    painter.save()
    if sx != 1.0:
        painter.scale(sx, 1.0)

    _paint_radar_background(overlay, painter, w, h, radius)

    tick, p_states = overlay._get_interp_frame()
    if not p_states:
        painter.restore()
        if overlay.edit_mode:
            _paint_edit_chrome(overlay, painter, border_alpha=200)
        return

    pov_st = next((p for p in p_states if p[0] == overlay.pov_idx), p_states[0])
    pov_id, pov_x, pov_y, pov_z, pov_yaw, pov_team = pov_st[:6]
    pov_mx, pov_my = overlay._world_to_map_px(pov_x, pov_y)

    zoom, rot_deg, cam_mx, cam_my = _compute_camera(overlay, w, h, radius, pov_mx, pov_my, pov_yaw)
    _paint_map_layers(overlay, painter, w, h, cam_mx, cam_my, zoom, rot_deg, sx, pov_id, pov_z, tick)

    rot_rad = math.radians(rot_deg)
    cos_r, sin_r = math.cos(rot_rad), math.sin(rot_rad)
    clamped_sites, out_pt = _paint_bomb_sites(overlay, painter, w, h, radius, cam_mx, cam_my, zoom, cos_r, sin_r)

    painter.save()
    painter.translate(w / 2, h / 2)
    painter.rotate(rot_deg)
    painter.scale(zoom, zoom)
    painter.translate(-cam_mx, -cam_my)

    ui_scale = h / 372.0
    icon_ref_zoom = max(1e-6, zoom) / max(1e-6, ui_scale)
    icon_mul = overlay.cfg["icon_scale"]
    dot_r = (5.76 * icon_mul) / icon_ref_zoom

    teammates = {p[0] for p in p_states if p[5] == pov_team}
    dead_clamps: list[tuple[float, float, QColor]] = []
    fading_clamps: list[tuple[float, float, QColor]] = []
    player_clamps: list[tuple[float, float, QColor]] = []
    c4_clamps: list[tuple[float, float, str, QColor | None, float, bool]] = []

    def is_outside_circle(mx_v: float, my_v: float) -> tuple[bool, float, float]:
        if overlay.cfg["square"]:
            return False, 0.0, 0.0
        dx_m = (mx_v - cam_mx) * zoom
        dy_m = (my_v - cam_my) * zoom
        sx_c = dx_m * cos_r - dy_m * sin_r
        sy_c = dx_m * sin_r + dy_m * cos_r
        return math.hypot(sx_c, sy_c) > radius, sx_c, sy_c

    fade_tick = tick
    fade_round_start = overlay._current_round_start_tick(int(fade_tick))
    c4_info, c4_state, c4_carrier_id, c4_spot_idxs, ground_c4_visible_now, fading_c4 = _resolve_c4_visibility(
        overlay, p_states, teammates, pov_team, fade_tick, fade_round_start
    )

    dead_list: list[tuple[float, float, QColor, int]] = []
    unspotted_q_list: list[tuple[float, float, int]] = []
    teammate_list: list[tuple[int, float, float, float, float, QColor]] = []
    pov_draw: tuple[int, float, float, float, float, QColor] | None = None
    enemy_list: list[tuple[int, float, float, float, QColor]] = []
    carried_c4_player: tuple[bool, int, float, float, float, float, QColor] | None = None

    for p in p_states:
        p_id, px, py, pz, pyaw, p_team, p_alive, p_color, _has_c4, spot_idxs = p[:10]
        is_teammate = p_team == pov_team
        is_carrier = c4_state == "carried" and p_id == c4_carrier_id
        is_spotted = any(s in teammates for s in spot_idxs) or (
            is_carrier and any(s in teammates for s in c4_spot_idxs)
        )
        mx, my = overlay._world_to_map_px(px, py)
        color = CS_COLORS.get(p_color, CS_COLORS["gray"]) if is_teammate else QColor(242, 48, 48)

        if not p_alive:
            life_state = p[13] if len(p) > 13 else None
            if life_state is not None and life_state != 1:
                continue
            dtick = overlay.death_ticks.get(p_id)
            if dtick is None or dtick < fade_round_start:
                continue
            if not is_teammate and overlay.pov_mode and p_id not in overlay.was_spotted_before_death:
                continue
            age_s = max(0.0, (fade_tick - dtick) / overlay.tickrate)
            if life_state is not None:
                if age_s > max(Q_DECAY_SEC, DEATH_X_DECAY_SEC):
                    continue
                x_alpha = int(240 * max(0.35, 1.0 - age_s / DEATH_X_DYING_FADE_SEC))
            else:
                if age_s > DEATH_X_DECAY_SEC:
                    continue
                x_alpha = int(240 * max(0.0, 1.0 - age_s / DEATH_X_DECAY_SEC))
            if x_alpha <= 0:
                continue
            outside, sx_c, sy_c = is_outside_circle(mx, my)
            if outside:
                dead_clamps.append((sx_c, sy_c, QColor(color.red(), color.green(), color.blue(), x_alpha)))
            else:
                dead_list.append((mx, my, color, x_alpha))
            continue

        if not is_teammate and overlay.pov_mode and not is_spotted:
            info = overlay.last_seen.get(p_id)
            if info is not None and not info["active"] and info["tick"] >= fade_round_start:
                if (
                    fading_c4 is not None
                    and fading_c4[0].get("carrier_id") == p_id
                    and abs(fading_c4[0]["tick"] - info["tick"]) <= 4.0
                ):
                    continue
                age = max(0.0, (fade_tick - info["tick"]) / overlay.tickrate)
                if age < Q_DECAY_SEC:
                    alpha = int(255 * max(0.0, 1.0 - age / Q_DECAY_SEC))
                    if alpha > 0:
                        ex, ey = overlay._world_to_map_px(info["x"], info["y"])
                        outside, sx_c, sy_c = is_outside_circle(ex, ey)
                        if outside:
                            fading_clamps.append((sx_c, sy_c, QColor(242, 48, 48, alpha)))
                        else:
                            unspotted_q_list.append((ex, ey, alpha))
            continue

        outside, sx_c, sy_c = is_outside_circle(mx, my)
        if outside:
            if is_carrier:
                c4_style = "carried_t" if is_teammate else "carried_enemy"
                c4_clamps.append((sx_c, sy_c, c4_style, color if is_teammate else None, 1.0, False))
            else:
                player_clamps.append((sx_c, sy_c, color))
            continue

        if is_carrier:
            carried_c4_player = (is_teammate, p_id, mx, my, pyaw, pz, color)
        elif is_teammate:
            if p_id == pov_id:
                pov_draw = (p_id, mx, my, pyaw, pz, color)
            else:
                teammate_list.append((p_id, mx, my, pyaw, pz, color))
        else:
            enemy_list.append((p_id, mx, my, pz, color))

    _paint_utility_overlays(overlay, painter, tick, pov_z, icon_ref_zoom)
    hud_col, is_white_hud = overlay._resolve_hud_color(pov_team, pov_st[7])
    _paint_pov_effects(
        overlay,
        painter,
        pov_st[6] == 1,
        pov_mx,
        pov_my,
        pov_yaw,
        is_outside_circle(pov_mx, pov_my)[0],
        hud_col,
        icon_ref_zoom,
    )

    for mx, my, color, x_alpha in dead_list:
        if x_alpha <= 0:
            continue
        x_color = QColor(color.red(), color.green(), color.blue(), x_alpha)
        painter.save()
        painter.translate(mx, my)
        painter.rotate(-rot_deg)
        painter.setPen(QPen(x_color, 2.6 / icon_ref_zoom, Qt.SolidLine, Qt.FlatCap))
        s = dot_r * 0.88
        painter.drawLine(QPointF(-s, -s), QPointF(s, s))
        painter.drawLine(QPointF(s, -s), QPointF(-s, s))
        painter.restore()

    q_scale = (12.8 * icon_mul / 24.0) / icon_ref_zoom
    q_path = overlay._get_glyph_path("?", 24) if unspotted_q_list else None
    for ex, ey, alpha in unspotted_q_list:
        painter.save()
        painter.translate(ex, ey)
        painter.rotate(-rot_deg)
        painter.scale(q_scale, q_scale)
        painter.setPen(Qt.NoPen)
        painter.fillPath(q_path, QColor(255, 70, 70, alpha))
        painter.restore()

    speaking_alphas = overlay._get_radar_speaking_alphas(int(round(fade_tick)))

    for p_id, mx, my, pyaw, pz, color in teammate_list:
        spk_a = speaking_alphas.get(p_id, 0.0)
        if spk_a > 0.02:
            overlay._draw_voice_ring(painter, mx, my, dot_r, spk_a)
        overlay._draw_chevron(painter, mx, my, pyaw, dot_r, dot_r, QColor(255, 255, 255, 240))
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(mx, my), dot_r, dot_r)
        overlay._draw_elev_arrow(painter, mx, my, pz, pov_z, dot_r, rot_deg, icon_ref_zoom)

    if pov_draw is not None:
        _, mx, my, pyaw, _, color = pov_draw
        overlay._draw_chevron(painter, mx, my, pyaw, dot_r, dot_r, QColor(255, 255, 255, 255))
        painter.setBrush(color)
        painter.setPen(QPen(QColor(255, 255, 255, 200), 1.1 / icon_ref_zoom))
        painter.drawEllipse(QPointF(mx, my), dot_r, dot_r)

    for p_id, mx, my, pz, color in enemy_list:
        if not overlay.pov_mode:
            spk_a = speaking_alphas.get(p_id, 0.0)
            if spk_a > 0.02:
                overlay._draw_voice_ring(painter, mx, my, dot_r, spk_a)
        painter.save()
        painter.translate(mx, my)
        painter.rotate(-rot_deg)
        dr = dot_r * 1.18
        diamond = QPolygonF([QPointF(0, -dr), QPointF(dr, 0), QPointF(0, dr), QPointF(-dr, 0)])
        painter.setBrush(color)
        painter.setPen(QPen(QColor(15, 18, 22, 160), 1.0 / icon_ref_zoom))
        painter.drawPolygon(diamond)
        painter.restore()
        overlay._draw_elev_arrow(painter, mx, my, pz, pov_z, dot_r, rot_deg, icon_ref_zoom)

    if carried_c4_player is not None:
        is_teammate, p_id, mx, my, pyaw, pz, color = carried_c4_player
        if p_id != pov_id and (is_teammate or not overlay.pov_mode):
            spk_a = speaking_alphas.get(p_id, 0.0)
            if spk_a > 0.02:
                overlay._draw_voice_ring(painter, mx, my, dot_r, spk_a)
        if is_teammate:
            overlay._draw_chevron(
                painter, mx, my, pyaw, dot_r, dot_r, QColor(255, 255, 255, 255 if p_id == pov_id else 240)
            )
            painter.save()
            painter.translate(mx, my)
            painter.rotate(-rot_deg)
            overlay._draw_c4_pack(painter, 0.0, 0.0, dot_r * 1.45, "carried_t", tick, carrier_color=color)
            painter.restore()
        else:
            painter.save()
            painter.translate(mx, my)
            painter.rotate(-rot_deg)
            overlay._draw_c4_pack(painter, 0.0, 0.0, dot_r * 1.45, "carried_enemy", tick)
            painter.restore()
        if p_id != pov_id:
            overlay._draw_elev_arrow(painter, mx, my, pz, pov_z, dot_r, rot_deg, icon_ref_zoom)

    if c4_info is not None and c4_state in ("dropped", "planted"):
        _, c4_x, c4_y, _c4_z, _ = c4_info
        c4_visible = True
        if overlay.pov_mode and pov_team == 3 and c4_state in ("dropped", "planted"):
            c4_visible = ground_c4_visible_now
        if c4_visible:
            bx, by = overlay._world_to_map_px(c4_x, c4_y)
            outside, sx_c, sy_c = is_outside_circle(bx, by)
            c4_style = "planted" if c4_state == "planted" else ("dropped_ct" if pov_team == 3 else "dropped_t")
            if outside:
                c4_clamps.append((sx_c, sy_c, c4_style, None, 1.0, True))
            else:
                painter.save()
                painter.translate(bx, by)
                painter.rotate(-rot_deg)
                overlay._draw_c4_pack(painter, 0.0, 0.0, dot_r * 1.45, c4_style, fade_tick)
                painter.restore()

    if fading_c4 is not None:
        c4_rec, c4_alpha = fading_c4
        bx, by = overlay._world_to_map_px(c4_rec["x"], c4_rec["y"])
        outside, sx_c, sy_c = is_outside_circle(bx, by)
        if outside:
            c4_clamps.append((sx_c, sy_c, c4_rec["style"], None, c4_alpha, False))
        else:
            painter.save()
            painter.translate(bx, by)
            painter.rotate(-rot_deg)
            overlay._draw_c4_pack(
                painter,
                0.0,
                0.0,
                dot_r * 1.45,
                c4_rec["style"],
                fade_tick,
                alpha=c4_alpha,
                show_pulse=False,
            )
            painter.restore()

    painter.restore()
    painter.setClipping(False)

    _paint_radar_rim(
        overlay,
        painter,
        w,
        h,
        radius,
        zoom,
        rot_deg,
        dot_r,
        icon_ref_zoom,
        fade_tick,
        hud_col,
        is_white_hud,
        clamped_sites,
        out_pt,
        dead_clamps,
        fading_clamps,
        player_clamps,
        c4_clamps,
    )
    painter.restore()

    _paint_place_label(overlay, painter, h, pov_id, pov_st[6] == 1, tick, hud_col)
    if overlay.edit_mode:
        _paint_edit_chrome(overlay, painter, border_alpha=175)
