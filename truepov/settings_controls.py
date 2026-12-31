from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QPushButton

from truepov.config import (
    CS_COLOR_RGB,
    HUD_COLOR_PRESET_SPECS,
    HUD_PLAYER_RGB,
    HUD_TEAM_RGB,
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    UTILITY_CHAT_RGB,
    VOICE_PLAYER_RGB,
    _is_safe_global_hotkey,
    format_hotkey,
)
from truepov.i18n import t
from truepov.ui_theme import set_dynamic_prop
from truepov.win32 import _sync_interactive_cursor

if TYPE_CHECKING:
    from truepov.settings_window import OverlaySettingsWindow


CS_COLORS: dict[str, QColor] = {k: QColor(*rgb) for k, rgb in CS_COLOR_RGB.items()}
VOICE_PLAYER_COLORS: dict[str, QColor] = {k: QColor(*rgb) for k, rgb in VOICE_PLAYER_RGB.items()}
UTILITY_CHAT_COLORS: dict[str, QColor] = {k: QColor(*rgb) for k, rgb in UTILITY_CHAT_RGB.items()}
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
        set_dynamic_prop(self, "capturing", "true" if active else "false")

    def _toggle_capture(self):
        if self._capturing:
            self._end_capture()
            return
        self._capturing = True
        self._set_capturing_style(True)
        self.settings_win.overlay._unregister_hotkeys()
        self.setText(t("settings.shortcuts.press_key"))
        self.settings_win.set_hotkey_status(
            t("settings.shortcuts.press_hint"), "#9aa4b2", key="settings.shortcuts.press_hint"
        )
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
            self.settings_win.set_hotkey_status(
                t("settings.shortcuts.tab_blocked"), "#e5a95c", key="settings.shortcuts.tab_blocked"
            )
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
            self.settings_win.set_hotkey_status(
                t("settings.shortcuts.win_blocked"), "#e5a95c", key="settings.shortcuts.win_blocked"
            )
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
            self.settings_win.set_hotkey_status(
                t("settings.shortcuts.unsupported"), "#e5a95c", key="settings.shortcuts.unsupported"
            )
            self._end_capture(clear_status=False)
            return
        if not _is_safe_global_hotkey(mods, vk):
            self.settings_win.set_hotkey_status(
                t("settings.shortcuts.need_modifier"), "#e5a95c", key="settings.shortcuts.need_modifier"
            )
            self._end_capture(clear_status=False)
            return
        self._capturing = False
        self._set_capturing_style(False)
        self.settings_win.overlay.set_hotkey(self.cfg_key, spec)
        self.settings_win.refresh_hotkey_status()

    def focusOutEvent(self, event):
        self._end_capture()
        super().focusOutEvent(event)
