from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING, assert_never

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QPushButton, QWidget

from truepov.config import (
    ACCURATE_SPEED_RATIO,
    CS_COLOR_RGB,
    HUD_COLOR_PRESET_SPECS,
    HUD_PLAYER_RGB,
    HUD_TEAM_RGB,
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
    MA_NOACTIVATE,
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    STRAFE_WIDTH_MAX,
    STRAFE_WIDTH_MIN,
    UTILITY_CHAT_MAX_ROWS,
    UTILITY_CHAT_STYLE_SPECS,
    VK_TAB,
    VOICE_MAX_ROWS,
    VOICE_PLAYER_RGB,
    WM_MOUSEACTIVATE,
    _is_safe_global_hotkey,
    format_hotkey,
)
from truepov.i18n import hud_font_families, t, ui_font_families
from truepov.models import (
    DeathSkip,
    FinalRoundPause,
    HalftimeSkip,
    SaveSkip,
    SkipBanner,
    UtilityChatMessage,
    UtilityHitCard,
    VoiceSpeaker,
    lerp,
)
from truepov.win32 import (
    _apply_win32_overlay_styles,
    _configure_overlay_window,
    _extract_win32_msg,
    _reference_rect,
    _sync_interactive_cursor,
    find_cs2_client_rect,
    user32,
)

if TYPE_CHECKING:
    from truepov.overlay import TruePovOverlay
    from truepov.settings_window import OverlaySettingsWindow

CS_COLORS: dict[str, QColor] = {k: QColor(*rgb) for k, rgb in CS_COLOR_RGB.items()}
VOICE_PLAYER_COLORS: dict[str, QColor] = {k: QColor(*rgb) for k, rgb in VOICE_PLAYER_RGB.items()}
UTILITY_CHAT_STYLES: dict[str, tuple[str, QColor]] = {
    k: (label, QColor(*rgb)) for k, (label, rgb) in UTILITY_CHAT_STYLE_SPECS.items()
}
HUD_COLOR_PRESETS: list[tuple[int, str, QColor | None]] = [
    (cid, label, QColor(*rgb) if rgb is not None else None) for cid, label, rgb in HUD_COLOR_PRESET_SPECS
]
HUD_COLOR_BY_ID: dict[int, QColor | None] = {cid: col for cid, _, col in HUD_COLOR_PRESETS}
HUD_TEAM_COLORS: dict[int, QColor] = {tid: QColor(*rgb) for tid, rgb in HUD_TEAM_RGB.items()}
HUD_PLAYER_COLORS: dict[str, QColor] = {k: QColor(*rgb) for k, rgb in HUD_PLAYER_RGB.items()}

_QT_KEY_TO_VK: dict[int, int] = {
    **{int(Qt.Key_F1) + i: 0x70 + i for i in range(24)},
    **{int(Qt.Key_A) + i: 0x41 + i for i in range(26)},
    **{int(Qt.Key_0) + i: 0x30 + i for i in range(10)},
    int(Qt.Key_Insert): 0x2D,
    int(Qt.Key_Delete): 0x2E,
    int(Qt.Key_Home): 0x24,
    int(Qt.Key_End): 0x23,
    int(Qt.Key_PageUp): 0x21,
    int(Qt.Key_PageDown): 0x22,
    int(Qt.Key_Pause): 0x13,
    int(Qt.Key_Space): 0x20,
    int(Qt.Key_Backspace): 0x08,
    int(Qt.Key_Return): 0x0D,
    int(Qt.Key_Enter): 0x0D,
    int(Qt.Key_Up): 0x26,
    int(Qt.Key_Down): 0x28,
    int(Qt.Key_Left): 0x25,
    int(Qt.Key_Right): 0x27,
    int(Qt.Key_CapsLock): 0x14,
    int(Qt.Key_ScrollLock): 0x91,
    int(Qt.Key_QuoteLeft): 0xC0,
    int(Qt.Key_Minus): 0xBD,
    int(Qt.Key_Equal): 0xBB,
    int(Qt.Key_BracketLeft): 0xDB,
    int(Qt.Key_BracketRight): 0xDD,
    int(Qt.Key_Backslash): 0xDC,
    int(Qt.Key_Semicolon): 0xBA,
    int(Qt.Key_Apostrophe): 0xDE,
    int(Qt.Key_Comma): 0xBC,
    int(Qt.Key_Period): 0xBE,
    int(Qt.Key_Slash): 0xBF,
}


def _make_hud_swatch_icon(color_id: int, color: QColor | None) -> QIcon:
    swatch_rect = QRectF(0.5, 0.5, 9.0, 9.0)
    border_pen = QPen(QColor(0, 0, 0, 90), 0.8)
    pm = QPixmap(10, 10)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    if color is not None:
        p.setBrush(color)
        p.setPen(border_pen)
        p.drawRoundedRect(swatch_rect, 2.0, 2.0)
    else:
        if color_id == 0:
            cells = (
                (QRectF(0.5, 0.5, 4.5, 9.0), HUD_TEAM_COLORS[3]),
                (QRectF(5.0, 0.5, 4.5, 9.0), HUD_TEAM_COLORS[2]),
            )
        else:
            cells = (
                (QRectF(0.5, 0.5, 4.5, 4.5), HUD_PLAYER_COLORS["yellow"]),
                (QRectF(5.0, 0.5, 4.5, 4.5), HUD_PLAYER_COLORS["purple"]),
                (QRectF(0.5, 5.0, 4.5, 4.5), HUD_PLAYER_COLORS["green"]),
                (QRectF(5.0, 5.0, 4.5, 4.5), HUD_PLAYER_COLORS["blue"]),
            )
        clip = QPainterPath()
        clip.addRoundedRect(swatch_rect, 2.0, 2.0)
        p.setClipPath(clip)
        for cell_rect, cell_color in cells:
            p.fillRect(cell_rect, cell_color)
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        p.setPen(border_pen)
        p.drawRoundedRect(swatch_rect, 2.0, 2.0)
    p.end()
    return QIcon(pm)


class _HotkeyButton(QPushButton):
    def __init__(self, settings_win: "OverlaySettingsWindow", cfg_key: str):
        super().__init__()
        self.settings_win = settings_win
        self.cfg_key = cfg_key
        self._capturing = False
        self.setProperty("class", "keybtn")
        self.setProperty("capturing", "false")
        self.setFocusPolicy(Qt.StrongFocus)
        _sync_interactive_cursor(self)
        self.clicked.connect(self._toggle_capture)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange:
            _sync_interactive_cursor(self)
        super().changeEvent(event)

    def _set_capturing_style(self, active: bool):
        self.setProperty("capturing", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def _toggle_capture(self):
        if self._capturing:
            self._end_capture()
            return
        self._capturing = True
        self._set_capturing_style(True)
        self.settings_win.overlay._unregister_hotkeys()
        self.setText(t("settings.shortcuts.press_key"))
        self.settings_win.set_hotkey_status(t("settings.shortcuts.press_hint"), "#9aa4b2")
        self.settings_win.activateWindow()
        self.setFocus(Qt.MouseFocusReason)

    def _end_capture(self, clear_status: bool = True):
        if not self._capturing:
            return
        self._capturing = False
        self._set_capturing_style(False)
        self.settings_win.overlay._register_hotkeys(refresh_status=clear_status)
        self.settings_win.refresh_labels()

    def event(self, ev):
        if self._capturing and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.settings_win.set_hotkey_status(t("settings.shortcuts.tab_blocked"), "#e5a95c")
            self._end_capture(clear_status=False)
            return True
        return super().event(ev)

    def keyPressEvent(self, event):
        if not self._capturing:
            super().keyPressEvent(event)
            return
        qt_key = event.key()
        if qt_key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
            return
        if qt_key == Qt.Key_Escape:
            self._end_capture()
            return
        qmods = event.modifiers()
        if qmods & Qt.MetaModifier:
            self.settings_win.set_hotkey_status(t("settings.shortcuts.win_blocked"), "#e5a95c")
            self._end_capture(clear_status=False)
            return
        vk = int(event.nativeVirtualKey()) or _QT_KEY_TO_VK.get(int(qt_key), 0)
        mods = 0
        if qmods & Qt.ControlModifier:
            mods |= MOD_CONTROL
        if qmods & Qt.AltModifier:
            mods |= MOD_ALT
        if qmods & Qt.ShiftModifier:
            mods |= MOD_SHIFT
        spec = format_hotkey(mods, vk)
        if spec is None:
            self.settings_win.set_hotkey_status(t("settings.shortcuts.unsupported"), "#e5a95c")
            self._end_capture(clear_status=False)
            return
        if not _is_safe_global_hotkey(mods, vk):
            self.settings_win.set_hotkey_status(t("settings.shortcuts.need_modifier"), "#e5a95c")
            self._end_capture(clear_status=False)
            return
        self._capturing = False
        self._set_capturing_style(False)
        self.settings_win.overlay.set_hotkey(self.cfg_key, spec)
        self.settings_win.refresh_hotkey_status()

    def focusOutEvent(self, event):
        self._end_capture()
        super().focusOutEvent(event)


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
        cranium = QPainterPath()
        cranium.addEllipse(QRectF(cx - 3.1, cy - 3.4, 6.2, 4.8))
        jaw = QPainterPath()
        jaw.addRoundedRect(QRectF(cx - 1.65, cy + 0.5, 3.3, 2.5), 0.8, 0.8)
        skull = cranium.united(jaw)
        painter.setPen(QPen(QColor(14, 16, 19, 235), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(QColor(238, 78, 84, 255))
        painter.drawPath(skull)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(18, 20, 24, 245))
        painter.drawEllipse(QPointF(cx - 1.15, cy - 0.95), 0.85, 0.85)
        painter.drawEllipse(QPointF(cx + 1.15, cy - 0.95), 0.85, 0.85)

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
        cranium = QPainterPath()
        cranium.addEllipse(QRectF(cx - 3.2, cy - 3.5, 6.4, 4.9))
        jaw = QPainterPath()
        jaw.addRoundedRect(QRectF(cx - 1.7, cy + 0.5, 3.4, 2.5), 0.8, 0.8)
        skull = cranium.united(jaw)
        painter.setPen(QPen(QColor(14, 16, 19, max(20, int(round(alpha * 0.92)))), 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(QColor(238, 78, 84, alpha))
        painter.drawPath(skull)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(18, 20, 24, max(20, int(round(alpha * 0.96)))))
        painter.drawEllipse(QPointF(cx - 1.15, cy - 0.95), 0.85, 0.85)
        painter.drawEllipse(QPointF(cx + 1.15, cy - 0.95), 0.85, 0.85)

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
        if cnt_x > 106.0:
            cnt_x = 24.0 + title_w + 3.0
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


class SkipBannerOverlay(_DraggableHudOverlay):
    BASE_W = 200
    BASE_H = 54
    REL_X_KEY = "skip_banner_rel_x"
    REL_Y_KEY = "skip_banner_rel_y"
    SCALE_KEY = "skip_banner_scale"
    ENABLED_KEY = "skip_banner_enabled"
    HUD_TITLE = ""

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
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.edit_mode:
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
        s = self.width() / float(self.BASE_W)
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

        self._draw_edit_chrome(painter, s)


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
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.edit_mode:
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
            place_w = fm.horizontalAdvance(place_txt) / s if place_txt else 0.0
            place_gap = 5.0 if place_txt else 0.0
            if is_reaction:
                badge_text = t("hud.voice.enemy_badge")
                badge_w = badge_fm.horizontalAdvance(badge_text) / s + 9.0
                max_name_w_px = max(24.0, self.BASE_W - 61.0 - badge_w - 14.0) * s
                elided = fm.elidedText(name, Qt.ElideRight, max_name_w_px)
                text_w = fm.horizontalAdvance(elided) / s
                badge_x = 61.0 + text_w + 6.0
                box_w = min(self.BASE_W - 4.0, max(124.0, badge_x + badge_w + 4.0))
                box_rect = QRectF(2.0, ry + 0.5, box_w, row_h - 1.0)
                painter.setBrush(QColor(21, 23, 26, max(15, int(180 * alpha))))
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
                if place_txt:
                    max_name_w_px = max(36.0, self.BASE_W - 67.0 - place_gap - place_w) * s
                else:
                    max_name_w_px = max_text_w_px
                elided = fm.elidedText(name, Qt.ElideRight, max_name_w_px)
                text_w = fm.horizontalAdvance(elided) / s
                if is_pov:
                    suffix_w = (place_gap + place_w) if place_txt else 0.0
                    pill_w = min(self.BASE_W - 4.0, max(110.0, 61.0 + text_w + suffix_w + 10.0))
                    pill_rect = QRectF(2.0, ry + 0.5, pill_w, row_h - 1.0)
                    grad = QLinearGradient(pill_rect.left(), 0.0, pill_rect.right(), 0.0)
                    grad.setColorAt(0.0, QColor(18, 22, 28, max(15, int(155 * alpha))))
                    grad.setColorAt(1.0, QColor(18, 22, 28, max(8, int(40 * alpha))))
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

            if place_txt:
                max_place_w = max(18.0, self.BASE_W - (61.0 + text_w + place_gap) - 6.0)
                elided_place = fm.elidedText(place_txt, Qt.ElideRight, max_place_w * s)
                place_rect = QRectF(61.0 + text_w + place_gap, ry + 1.5, max_place_w + 4.0, 21.0)
                place_col = QColor(118, 224, 104, max(20, int(252 * alpha)))
                self._draw_hud_text(
                    painter,
                    place_rect.translated(1.2, 1.2),
                    Qt.AlignLeft | Qt.AlignVCenter,
                    elided_place,
                    14.0,
                    QFont.Bold,
                    QColor(0, 0, 0, max(15, int(210 * alpha))),
                    s,
                )
                self._draw_hud_text(
                    painter,
                    place_rect,
                    Qt.AlignLeft | Qt.AlignVCenter,
                    elided_place,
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

        if self.overlay.edit_mode and not self.overlay.has_voice:
            self._draw_hud_text(
                painter,
                QRectF(self.BASE_W - 184.0, 2.0, 178.0, 14.0),
                Qt.AlignRight | Qt.AlignTop,
                t("hud.voice.no_data"),
                9.0,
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
