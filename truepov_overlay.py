from __future__ import annotations

import bisect
import ctypes
import ctypes.wintypes as wintypes
import faulthandler
import gc
import hmac
import http.server
import json
import math
import os
import re
import socket
import sys
import threading
import time
import traceback
import urllib.parse
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QRegion,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from tools.demo_extractor import (
    ACCURATE_SPEED_RATIO,
    KEY_A,
    KEY_CTRL,
    KEY_D,
    KEY_LMB,
    KEY_RMB,
    KEY_S,
    KEY_SHIFT,
    KEY_SPACE,
    KEY_W,
    build_round_facts,
    get_app_dir,
)
from tools.web_overlay_server import WEB_OVERLAY_URL, WebOverlayServer, start_web_overlay_server

BASE_DIR = get_app_dir()
MAPS_DIR = BASE_DIR / "maps"
GSI_PORT = 8766
WEB_OVERLAY_FPS = 60.0
NETCON_HOST = "127.0.0.1"
NETCON_PORT = 2121
CONFIG_PATH = BASE_DIR / "overlay_config.json"
Q_DECAY_SEC = 5.0
C4_DECAY_SEC = 8.0
DEATH_X_DECAY_SEC = 3.0
DEATH_X_DYING_FADE_SEC = 5.5
PLAYER_LOCK_DEATH_DELAY_MIN = 0
PLAYER_LOCK_DEATH_DELAY_MAX = 10
PLAYER_LOCK_DEATH_DELAY_DEFAULT = 3
PLAYER_LOCK_ROUND_LEAD_AUTO = "auto"
PLAYER_LOCK_ROUND_LEAD_MIN = 0
PLAYER_LOCK_ROUND_LEAD_MAX = 20
PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC = 3
PLAYER_LOCK_ROUND_LEAD_VOICE_PRE_SEC = 1.0
PLAYER_LOCK_ROUND_LEAD_DEFAULT = PLAYER_LOCK_ROUND_LEAD_AUTO
PLAYER_LOCK_ROUND_LEAD_AUTO_TOOLTIP = (
    "Jumps to 1s before the first freezetime voice comm, or 3s before round start if no one speaks."
)
PLAYER_LOCK_KILL_LEAD_SEC = 3.0
PLAYER_LOCK_SAVE_SKIP_DEFAULT = True
PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT = True
SAVE_SKIP_GRACE_SEC = 4.0
SAVE_SKIP_FADE_IN_SEC = 0.8
SAVE_SKIP_COUNTDOWN_SEC = 4.0
DEATH_SKIP_FADE_IN_SEC = 0.8
SAVE_SKIP_MIN_END_SEC = 13.0
SAVE_SKIP_LABELS: dict[str, str] = {
    "next_round": "Skip to Next Round",
}
HALFTIME_SKIP_DEFAULT = True
HALFTIME_NORMAL_WAIT_SEC = 15.0
HALFTIME_SKIP_FADE_IN_SEC = 0.8
HALFTIME_SKIP_COUNTDOWN_SEC = 4.0
HALFTIME_SKIP_GRACE_SEC = HALFTIME_NORMAL_WAIT_SEC - (HALFTIME_SKIP_FADE_IN_SEC + HALFTIME_SKIP_COUNTDOWN_SEC)
HALFTIME_MIN_REMAINING_SEC = 5.0
HALFTIME_MIN_GAP_SEC = HALFTIME_NORMAL_WAIT_SEC + HALFTIME_MIN_REMAINING_SEC
HALFTIME_SCOREBOARD_OFFSET_SEC = 2.0
HALFTIME_MIN_SWAP_GAP_SEC = 6.0
POV_CONE_FOV_DEG = 103.0
ELEV_ARROW_THRESHOLD = 180.0
RADAR_FLOOR_FADE_SEC = 0.5
STEAMID64_BASE = 76561197960265728
HUD_FONT_FAMILIES = ["Bahnschrift", "Arial", "Segoe UI"]
VOICE_MODES = ("off", "team", "all")
KEYSTROKE_STYLES: tuple[tuple[str, str], ...] = (
    ("classic", "Classic"),
    ("mouse", "Classic + Mouse"),
    ("wide", "Wide Bar"),
    ("compact", "Compact Grid"),
    ("stacked", "Stacked (WASD + Mouse)"),
    ("minimal", "Minimal (WASD Only)"),
)
KEYSTROKE_STYLE_KEYS: tuple[str, ...] = tuple(k for k, _ in KEYSTROKE_STYLES)
KEYSTROKE_STYLE_DEFAULT = "classic"
STRAFE_STYLES = ("gauge", "graph")
STRAFE_WIDTH_MIN = 200
STRAFE_WIDTH_MAX = 800
STRAFE_WIDTH_DEFAULT = 248
STRAFE_TIME_MIN = 0.5
STRAFE_TIME_MAX = 10.0
STRAFE_TIME_DEFAULT = 2.0
SYNC_OFFSET_TICKS_MIN = -8
SYNC_OFFSET_TICKS_MAX = 8
SYNC_OFFSET_TICKS_DEFAULT = 0
TRUEVIEW_SYNC_DEFAULT = True
TRUEVIEW_FALLBACK_PING_MS = 30.0
TRUEVIEW_MAX_LEAD_TICKS = 16.0
TRUEVIEW_INTERP_BASE_TICKS = 2.2
TRUEVIEW_LIVE_WINDOW = 15
TRUEVIEW_LIVE_SNAP_SAMPLES = 3
TRUEVIEW_LIVE_SNAP_DELTA = 1.2
TRUEVIEW_LIVE_SNAP_SPREAD = 0.6
TRUEVIEW_LIVE_ZERO_SNAP = 0.35
TRUEVIEW_LIVE_MIN_SPAN = 15.0
TRUEVIEW_LIVE_MAX_ERR = 8.0
DEFAULT_HUD_LAYOUT_CFG: dict[str, float | int] = {
    "rel_x": 0.022,
    "rel_y": 0.030,
    "rel_size": 350.0 / 1080.0,
    "keys_rel_x": 0.770,
    "keys_rel_y": 0.745,
    "keys_scale": 1.00,
    "strafe_rel_x": 0.435,
    "strafe_rel_y": 0.855,
    "strafe_scale": 1.00,
    "strafe_width": STRAFE_WIDTH_DEFAULT,
    "flash_rel_x": 0.450,
    "flash_rel_y": 0.695,
    "flash_scale": 1.00,
    "next_round_rel_x": 0.830,
    "next_round_rel_y": 0.875,
    "next_round_scale": 1.00,
    "nade_chat_rel_x": 0.014,
    "nade_chat_rel_y": 0.835,
    "nade_chat_scale": 1.00,
    "voice_rel_x": 0.014,
    "voice_rel_y": 0.690,
    "voice_scale": 1.00,
}
VOICE_HOLD_SEC = 1.0
VOICE_FADE_SEC = 0.25
VOICE_MAX_ROWS = 10
VOICE_REACTION_SEC_MIN = 1
VOICE_REACTION_SEC_MAX = 15
VOICE_REACTION_SEC_DEFAULT = 3
VOICE_PLAYER_COLORS: dict[str, QColor] = {
    "yellow": QColor(246, 238, 72),
    "purple": QColor(186, 128, 245),
    "green": QColor(42, 206, 148),
    "blue": QColor(126, 206, 252),
    "orange": QColor(255, 166, 62),
    "gray": QColor(218, 224, 232),
}
NADE_CHAT_FADE_IN_SEC = 0.5
NADE_CHAT_HOLD_SEC = 14.0
NADE_CHAT_FADE_OUT_END_SEC = 15.0
NADE_CHAT_MAX_ROWS = 8
NADE_CHAT_STYLES: dict[str, tuple[str, QColor]] = {
    "he": ("HE Grenade!", QColor(235, 78, 78)),
    "flash": ("Flashbang!", QColor(118, 168, 232)),
    "smoke": ("Smoke!", QColor(206, 224, 198)),
    "inc": ("Incendiary!", QColor(228, 168, 72)),
    "molly": ("Molotov!", QColor(228, 168, 72)),
    "decoy": ("Decoy!", QColor(218, 222, 228)),
    "plant": ("PLANTING!", QColor(232, 174, 68)),
    "defuse": ("DEFUSING!", QColor(232, 174, 68)),
}


def _u32_to_i32(val: int) -> int:
    val &= 0xFFFFFFFF
    return val - 0x100000000 if val >= 0x80000000 else val


def _normalize_round_lead(val) -> str | int:
    if isinstance(val, str) and val.strip().lower() == PLAYER_LOCK_ROUND_LEAD_AUTO:
        return PLAYER_LOCK_ROUND_LEAD_AUTO
    try:
        return max(PLAYER_LOCK_ROUND_LEAD_MIN, min(PLAYER_LOCK_ROUND_LEAD_MAX, int(val)))
    except (ValueError, TypeError):
        return PLAYER_LOCK_ROUND_LEAD_DEFAULT


CS_COLORS = {
    "green": QColor(14, 158, 118),
    "blue": QColor(108, 198, 250),
    "yellow": QColor(242, 232, 68),
    "purple": QColor(186, 48, 154),
    "orange": QColor(238, 132, 42),
    "gray": QColor(154, 164, 178),
}

HUD_COLOR_PRESETS: list[tuple[int, str, QColor | None]] = [
    (0, "Team Color", None),
    (12, "Player Color", None),
    (1, "White", QColor(232, 232, 232)),
    (2, "Bright White", QColor(255, 255, 255)),
    (3, "Light Blue", QColor(150, 200, 255)),
    (4, "Blue", QColor(36, 120, 255)),
    (5, "Purple", QColor(200, 100, 255)),
    (6, "Red", QColor(255, 41, 36)),
    (7, "Orange", QColor(255, 113, 36)),
    (8, "Yellow", QColor(255, 247, 36)),
    (9, "Green", QColor(62, 255, 36)),
    (10, "Aqua", QColor(112, 255, 219)),
    (11, "Pink", QColor(255, 156, 205)),
]
HUD_COLOR_BY_ID: dict[int, QColor | None] = {cid: col for cid, _, col in HUD_COLOR_PRESETS}
HUD_TEAM_COLORS: dict[int, QColor] = {
    3: QColor(150, 200, 250),
    2: QColor(234, 190, 84),
}
HUD_PLAYER_COLORS: dict[str, QColor] = {
    "yellow": QColor(248, 246, 45),
    "purple": QColor(192, 54, 153),
    "green": QColor(29, 162, 132),
    "blue": QColor(136, 206, 245),
    "orange": QColor(255, 155, 37),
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


GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3
WM_HOTKEY = 0x0312
HOTKEY_SETTINGS = 101
HOTKEY_ENEMIES = 103
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_F7 = 0x76
VK_F8 = 0x77
VK_TAB = 0x09
_SKIP_CANCEL_BASE_VKS: tuple[int, ...] = (
    0x08,  # Backspace
    0x0D,  # Enter
    0x1B,  # Esc
    0x20,  # Space
    *range(0x21, 0x29),  # PageUp..Down
    0x2D,
    0x2E,  # Insert, Delete
    *range(0x30, 0x3A),  # 0-9
    *range(0x41, 0x5B),  # A-Z
    *range(0x60, 0x70),  # Numpad
    *range(0x70, 0x7C),  # F1-F12
    *range(0xBA, 0xC1),  # OEM ;=,-./`
    *range(0xDB, 0xE0),  # OEM [\]'
    0xE2,  # OEM <>
)

_VK_TO_NAME: dict[int, str] = {
    **{0x70 + i: f"F{i + 1}" for i in range(24)},
    **{0x41 + i: chr(65 + i) for i in range(26)},
    **{0x30 + i: str(i) for i in range(10)},
    **{0x60 + i: f"Numpad{i}" for i in range(10)},
    0x2D: "Insert",
    0x2E: "Delete",
    0x24: "Home",
    0x23: "End",
    0x21: "PageUp",
    0x22: "PageDown",
    0x13: "Pause",
    0x20: "Space",
    0x08: "Backspace",
    0x0D: "Enter",
    0x26: "Up",
    0x28: "Down",
    0x25: "Left",
    0x27: "Right",
    0x14: "CapsLock",
    0x91: "ScrollLock",
    0xC0: "`",
    0xBD: "-",
    0xBB: "=",
    0xDB: "[",
    0xDD: "]",
    0xDC: "\\",
    0xBA: ";",
    0xDE: "'",
    0xBC: ",",
    0xBE: ".",
    0xBF: "/",
}
_NAME_TO_VK: dict[str, int] = {name.lower(): vk for vk, name in _VK_TO_NAME.items()}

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


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    if not isinstance(spec, str):
        return None
    parts = [p.strip() for p in spec.split("+") if p.strip()]
    if not parts:
        return None
    mods = 0
    for mod_part in parts[:-1]:
        low = mod_part.lower()
        if low in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif low == "alt":
            mods |= MOD_ALT
        elif low == "shift":
            mods |= MOD_SHIFT
        else:
            return None
    vk = _NAME_TO_VK.get(parts[-1].lower())
    return (mods, vk) if vk is not None else None


def format_hotkey(mods: int, vk: int) -> str | None:
    key_name = _VK_TO_NAME.get(vk)
    if key_name is None:
        return None
    parts: list[str] = []
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_ALT:
        parts.append("Alt")
    if mods & MOD_SHIFT:
        parts.append("Shift")
    parts.append(key_name)
    return "+".join(parts)


DEFAULT_OVERLAY_CFG: dict[str, object] = {
    **DEFAULT_HUD_LAYOUT_CFG,
    "radar_scale": 0.40,
    "icon_scale": 1.00,
    "radar_enabled": True,
    "rotate": True,
    "always_centered": True,
    "square": False,
    "stretch_43": False,
    "bg_alpha": 0.50,
    "sync_offset_ticks": SYNC_OFFSET_TICKS_DEFAULT,
    "trueview_sync": TRUEVIEW_SYNC_DEFAULT,
    "key_enemies": "F7",
    "key_settings": "F8",
    "keys_enabled": True,
    "keys_style": KEYSTROKE_STYLE_DEFAULT,
    "strafe_enabled": True,
    "strafe_style": "gauge",
    "hud_alpha": 0.60,
    "strafe_window_sec": STRAFE_TIME_DEFAULT,
    "radar_utility": False,
    "radar_elev_arrows": False,
    "flash_enabled": True,
    "next_round_enabled": True,
    "nade_chat_enabled": True,
    "voice_mode": "team",
    "voice_hud_enabled": True,
    "voice_enemy_reaction": False,
    "voice_enemy_reaction_sec": VOICE_REACTION_SEC_DEFAULT,
    "hud_color": 1,
    "player_lock_delay": PLAYER_LOCK_DEATH_DELAY_DEFAULT,
    "player_lock_round_lead": PLAYER_LOCK_ROUND_LEAD_DEFAULT,
    "player_lock_save_skip": PLAYER_LOCK_SAVE_SKIP_DEFAULT,
    "player_lock_enemy_save_skip": PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT,
    "halftime_skip": HALFTIME_SKIP_DEFAULT,
}

_OVERLAY_FLOAT_BOUNDS: dict[str, tuple[float, float, int | None]] = {
    "rel_x": (-0.5, 1.5, None),
    "rel_y": (-0.5, 1.5, None),
    "rel_size": (0.10, 0.90, None),
    "keys_rel_x": (-0.5, 1.5, None),
    "keys_rel_y": (-0.5, 1.5, None),
    "keys_scale": (0.50, 1.80, 2),
    "strafe_rel_x": (-0.5, 1.5, None),
    "strafe_rel_y": (-0.5, 1.5, None),
    "strafe_scale": (0.50, 1.80, 2),
    "flash_rel_x": (-0.5, 1.5, None),
    "flash_rel_y": (-0.5, 1.5, None),
    "flash_scale": (0.50, 1.80, 2),
    "next_round_rel_x": (-0.5, 1.5, None),
    "next_round_rel_y": (-0.5, 1.5, None),
    "next_round_scale": (0.50, 1.80, 2),
    "nade_chat_rel_x": (-0.5, 1.5, None),
    "nade_chat_rel_y": (-0.5, 1.5, None),
    "nade_chat_scale": (0.50, 1.80, 2),
    "voice_rel_x": (-0.5, 1.5, None),
    "voice_rel_y": (-0.5, 1.5, None),
    "voice_scale": (0.50, 1.80, 2),
    "radar_scale": (0.25, 1.00, 2),
    "icon_scale": (0.40, 1.40, 2),
    "bg_alpha": (0.10, 0.95, 2),
    "hud_alpha": (0.15, 0.95, 2),
    "strafe_window_sec": (STRAFE_TIME_MIN, STRAFE_TIME_MAX, 1),
}

_OVERLAY_INT_BOUNDS: dict[str, tuple[int, int]] = {
    "sync_offset_ticks": (SYNC_OFFSET_TICKS_MIN, SYNC_OFFSET_TICKS_MAX),
    "strafe_width": (STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX),
    "voice_enemy_reaction_sec": (VOICE_REACTION_SEC_MIN, VOICE_REACTION_SEC_MAX),
    "player_lock_delay": (PLAYER_LOCK_DEATH_DELAY_MIN, PLAYER_LOCK_DEATH_DELAY_MAX),
}

_OVERLAY_BOOL_KEYS: tuple[str, ...] = (
    "radar_enabled",
    "trueview_sync",
    "rotate",
    "always_centered",
    "square",
    "stretch_43",
    "radar_utility",
    "radar_elev_arrows",
    "keys_enabled",
    "strafe_enabled",
    "flash_enabled",
    "next_round_enabled",
    "nade_chat_enabled",
    "voice_hud_enabled",
    "voice_enemy_reaction",
    "player_lock_save_skip",
    "player_lock_enemy_save_skip",
    "halftime_skip",
)

_OVERLAY_STR_ENUMS: dict[str, tuple[str, ...]] = {
    "voice_mode": VOICE_MODES,
    "keys_style": KEYSTROKE_STYLE_KEYS,
    "strafe_style": STRAFE_STYLES,
}

_OVERLAY_HOTKEY_KEYS: tuple[str, ...] = ("key_enemies", "key_settings")


_MAX_API_BODY_BYTES = 1 * 1024 * 1024
_MAX_GSI_BODY_BYTES = 4 * 1024 * 1024
_SAFE_MAP_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _sanitize_map_name(map_name: object) -> str:
    s = str(map_name or "").strip()
    return s if _SAFE_MAP_NAME_RE.match(s) else ""


def _steamid64_to_accountid(sid: str) -> int | None:
    if not sid or not sid.isascii() or not sid.isdigit():
        return None
    accid = int(sid) - STEAMID64_BASE
    return accid if 0 < accid <= 0xFFFFFFFF else None


def _is_allowed_loopback_host(host: str, port: int) -> bool:
    h = (host or "").strip().lower()
    return h in {
        f"127.0.0.1:{port}",
        f"localhost:{port}",
        f"[::1]:{port}",
        "127.0.0.1",
        "localhost",
        "[::1]",
    }


def _hotkeys_equal(a: object, b: object) -> bool:
    pa = parse_hotkey(str(a or "").strip())
    pb = parse_hotkey(str(b or "").strip())
    if pa is not None and pb is not None:
        return pa == pb
    return str(a or "").strip().lower() == str(b or "").strip().lower()


def _is_safe_global_hotkey(mods: int, vk: int) -> bool:
    if mods & (MOD_CONTROL | MOD_ALT | MOD_SHIFT):
        return True
    if 0x70 <= vk <= 0x87:  # F1-F24
        return True
    if vk in (0x13, 0x21, 0x22, 0x23, 0x24, 0x2D, 0x2E):  # Pause, PgUp/Dn, End, Home, Ins, Del
        return True
    if 0x60 <= vk <= 0x69:  # Numpad 0-9
        return True
    return False


def normalize_overlay_cfg(raw: dict | None = None) -> dict[str, object]:
    cfg: dict[str, object] = dict(DEFAULT_OVERLAY_CFG)
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in cfg:
                cfg[k] = v
    for k, (lo, hi, dec) in _OVERLAY_FLOAT_BOUNDS.items():
        try:
            f = max(lo, min(hi, float(cfg.get(k, DEFAULT_OVERLAY_CFG[k]))))
        except (ValueError, TypeError):
            f = float(DEFAULT_OVERLAY_CFG[k])
        cfg[k] = round(f, dec) if dec is not None else f
    for k, (lo, hi) in _OVERLAY_INT_BOUNDS.items():
        try:
            cfg[k] = max(lo, min(hi, int(round(float(cfg.get(k, DEFAULT_OVERLAY_CFG[k]))))))
        except (ValueError, TypeError):
            cfg[k] = int(DEFAULT_OVERLAY_CFG[k])
    for k in _OVERLAY_BOOL_KEYS:
        cfg[k] = bool(cfg.get(k, DEFAULT_OVERLAY_CFG[k]))
    for k, valid in _OVERLAY_STR_ENUMS.items():
        if cfg.get(k) not in valid:
            cfg[k] = DEFAULT_OVERLAY_CFG[k]
    try:
        cid = int(cfg.get("hud_color", 1))
    except (ValueError, TypeError):
        cid = 1
    cfg["hud_color"] = cid if cid in HUD_COLOR_BY_ID else 1
    cfg["player_lock_round_lead"] = _normalize_round_lead(
        cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT)
    )
    for k in _OVERLAY_HOTKEY_KEYS:
        val = str(cfg.get(k, DEFAULT_OVERLAY_CFG[k]) or "").strip()
        parsed = parse_hotkey(val)
        if parsed is not None and _is_safe_global_hotkey(*parsed):
            cfg[k] = format_hotkey(*parsed) or val
        else:
            cfg[k] = str(DEFAULT_OVERLAY_CFG[k])
    if _hotkeys_equal(cfg.get("key_enemies"), cfg.get("key_settings")):
        if _hotkeys_equal(cfg.get("key_settings"), DEFAULT_OVERLAY_CFG["key_enemies"]):
            cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_settings"])
        else:
            cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_enemies"])
    return cfg


def load_overlay_cfg_file() -> dict[str, object]:
    raw = None
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            raw = None
    return normalize_overlay_cfg(raw)


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp_path.write_text(text, encoding=encoding)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def save_overlay_cfg_file(cfg: dict) -> None:
    atomic_write_text(CONFIG_PATH, json.dumps(cfg, indent=2))


def validate_overlay_cfg_updates(updates: dict) -> tuple[dict[str, object], list[str]]:
    clean: dict[str, object] = {}
    errors: list[str] = []
    if not isinstance(updates, dict):
        return (clean, ["Overlay updates must be a JSON object."])
    for k, val in updates.items():
        if k not in DEFAULT_OVERLAY_CFG:
            errors.append(f"Unknown overlay setting: {k}")
            continue
        if k in _OVERLAY_BOOL_KEYS:
            if not isinstance(val, bool):
                errors.append(f"'{k}' must be a boolean.")
                continue
            clean[k] = val
        elif k in _OVERLAY_FLOAT_BOUNDS:
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                errors.append(f"'{k}' must be a number.")
                continue
            lo, hi, dec = _OVERLAY_FLOAT_BOUNDS[k]
            f = max(lo, min(hi, float(val)))
            clean[k] = round(f, dec) if dec is not None else f
        elif k in _OVERLAY_INT_BOUNDS:
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                errors.append(f"'{k}' must be an integer.")
                continue
            lo, hi = _OVERLAY_INT_BOUNDS[k]
            clean[k] = max(lo, min(hi, int(round(float(val)))))
        elif k in _OVERLAY_STR_ENUMS:
            valid = _OVERLAY_STR_ENUMS[k]
            if not isinstance(val, str) or val not in valid:
                errors.append(f"'{k}' must be one of {list(valid)}.")
                continue
            clean[k] = val
        elif k == "hud_color":
            if isinstance(val, bool) or not isinstance(val, int):
                errors.append("'hud_color' must be an integer preset ID.")
                continue
            if val not in HUD_COLOR_BY_ID:
                errors.append(f"'hud_color' must be one of {sorted(HUD_COLOR_BY_ID.keys())}.")
                continue
            clean[k] = val
        elif k == "player_lock_round_lead":
            if isinstance(val, str) and val.strip().lower() == PLAYER_LOCK_ROUND_LEAD_AUTO:
                clean[k] = PLAYER_LOCK_ROUND_LEAD_AUTO
            elif not isinstance(val, bool) and isinstance(val, (int, float)):
                clean[k] = max(
                    PLAYER_LOCK_ROUND_LEAD_MIN,
                    min(PLAYER_LOCK_ROUND_LEAD_MAX, int(round(float(val)))),
                )
            else:
                errors.append(
                    f"'player_lock_round_lead' must be 'auto' or an integer between {PLAYER_LOCK_ROUND_LEAD_MIN} and {PLAYER_LOCK_ROUND_LEAD_MAX}."
                )
        elif k in _OVERLAY_HOTKEY_KEYS:
            if not isinstance(val, str) or not val.strip():
                errors.append(f"'{k}' must be a non-empty hotkey string.")
                continue
            parsed = parse_hotkey(val.strip())
            if parsed is None:
                errors.append(f"'{k}' is not a valid hotkey: {val}")
                continue
            if not _is_safe_global_hotkey(*parsed):
                errors.append(f"'{k}' must use Ctrl/Alt/Shift for typing keys: {val}")
                continue
            clean[k] = format_hotkey(*parsed) or val.strip()
    if (
        "key_enemies" in clean
        and "key_settings" in clean
        and _hotkeys_equal(clean["key_enemies"], clean["key_settings"])
    ):
        errors.append("'key_enemies' and 'key_settings' cannot be assigned to the same hotkey.")
    return (clean, errors)


user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowLongW.restype = wintypes.LONG
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_crash_log_file = None
_runtime_stability_configured = False


def _sync_interactive_cursor(widget: QWidget):
    widget.setCursor(Qt.PointingHandCursor if widget.isEnabled() else Qt.ArrowCursor)
def _primary_screen_geom() -> QRect:
    scr = QApplication.primaryScreen()
    return scr.geometry() if scr is not None else QRect(0, 0, 1920, 1080)


def _screen_geom_for_rect(rx: int, ry: int, rw: int, rh: int, available: bool = False) -> QRect:
    scr = QApplication.screenAt(QPoint(rx + rw // 2, ry + rh // 2)) if (rw > 0 and rh > 0) else None
    if scr is None:
        scr = QApplication.primaryScreen()
    if scr is None:
        return QRect(0, 0, 1920, 1080)
    return scr.availableGeometry() if available else scr.geometry()


def _clamp_window_to_screens(widget: QWidget):
    fg = widget.frameGeometry()
    screens = QApplication.screens()
    if not screens:
        return
    if any(s.availableGeometry().intersects(fg) for s in screens):
        sg = _screen_geom_for_rect(fg.left(), fg.top(), fg.width(), fg.height(), available=True)
    else:
        sg = _screen_geom_for_rect(0, 0, 0, 0, available=True)
    w = max(1, fg.width())
    h = max(1, fg.height())
    x = max(sg.left(), min(fg.left(), sg.right() + 1 - w))
    y = max(sg.top(), min(fg.top(), sg.bottom() + 1 - h))
    if x != widget.x() or y != widget.y():
        widget.move(x, y)


def _reference_rect() -> tuple[int, int, int, int]:
    cs_rect = find_cs2_client_rect()
    if cs_rect:
        return cs_rect[:4]
    sg = _primary_screen_geom()
    return (sg.left(), sg.top(), sg.width(), sg.height())


def _detect_widget_refresh_hz(widget: QWidget, ref_rect: tuple[int, int, int, int] | None = None) -> float:
    scr = None
    if ref_rect is not None and ref_rect[2] > 0 and ref_rect[3] > 0:
        cx, cy, cw, ch = ref_rect
        scr = QApplication.screenAt(QPoint(cx + cw // 2, cy + ch // 2))
    if scr is None:
        scr = widget.screen() or QApplication.primaryScreen()
    if scr is not None:
        hz = float(scr.refreshRate())
        if 30.0 <= hz <= 1000.0:
            return hz
    return 120.0


def configure_runtime_stability():
    global _crash_log_file, _runtime_stability_configured
    if _runtime_stability_configured:
        return
    _runtime_stability_configured = True

    # Log native faults and uncaught Python exceptions (pythonw.exe discards stderr).
    try:
        log_dir = BASE_DIR / "cache"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "truepov_crash.log"
        if log_path.exists() and log_path.stat().st_size > 262_144:
            log_path.write_text("", encoding="utf-8")
        _crash_log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_crash_log_file, all_threads=True)

        orig_excepthook = sys.excepthook

        def _logging_excepthook(exc_type, exc_value, exc_tb):
            try:
                if _crash_log_file is not None and not _crash_log_file.closed:
                    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    _crash_log_file.write(f"\n[{ts}] Unhandled exception:\n")
                    traceback.print_exception(exc_type, exc_value, exc_tb, file=_crash_log_file)
                    _crash_log_file.flush()
            except Exception:
                pass
            orig_excepthook(exc_type, exc_value, exc_tb)

        sys.excepthook = _logging_excepthook
    except Exception:
        pass

    # CPython 3.14.0-3.14.4 incremental GC (mark_stacks) has a known access-violation crash
    # under multi-threaded PySide6 apps (reverted in Python 3.14.5). TruePOV's live loops
    # create zero reference cycles, so normal refcounting reclaims all objects safely.
    if (3, 14, 0) <= sys.version_info[:3] < (3, 14, 5):
        gc.disable()


def _configure_overlay_window(widget: QWidget):
    widget.setWindowFlags(
        Qt.FramelessWindowHint
        | Qt.WindowStaysOnTopHint
        | Qt.Tool
        | Qt.WindowTransparentForInput
    )
    widget.setAttribute(Qt.WA_TranslucentBackground, True)
    widget.setAttribute(Qt.WA_ShowWithoutActivating, True)
    widget.setMouseTracking(True)


def _extract_win32_msg(event_type, message) -> wintypes.MSG | None:
    if event_type not in (b"windows_generic_MSG", "windows_generic_MSG"):
        return None
    try:
        addr = int(message)
    except (TypeError, ValueError):
        return None
    return wintypes.MSG.from_address(addr) if addr else None


def _apply_win32_overlay_styles(hwnd: int, click_through: bool, no_activate: bool | None = None):
    if not hwnd:
        return
    if no_activate is None:
        no_activate = click_through
    ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    ex |= WS_EX_LAYERED | WS_EX_TOPMOST
    if click_through:
        ex |= WS_EX_TRANSPARENT
    else:
        ex &= ~WS_EX_TRANSPARENT
    if no_activate:
        ex |= WS_EX_NOACTIVATE
    else:
        ex &= ~WS_EX_NOACTIVATE
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)


def _is_cs2_pid(pid: int) -> bool:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    try:
        buf = ctypes.create_unicode_buffer(512)
        sz = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
            return buf.value.lower().endswith("\\cs2.exe")
        return False
    finally:
        kernel32.CloseHandle(h)


@dataclass
class SyncState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    gsi_connected: bool = False
    gsi_last_ts: float = 0.0
    activity: str = ""
    observed_steamid: str = ""
    round_num: int = 0
    gsi_prev_poses: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    gsi_live_poses: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    gsi_prev_ts: float = 0.0
    gsi_pos_seq: int = 0
    gsi_last_change_ts: float = 0.0
    gsi_bomb: tuple[str, float, float, float, str] | None = None
    gsi_has_weapons: bool = False
    gsi_phase: str = ""
    gsi_phase_ends_in: float = -1.0
    gsi_phase_ts: float = 0.0
    gsi_timer_seq: int = 0
    gsi_timer_delta_sec: float = 0.0
    gsi_timer_wall_dt: float = 0.0
    gsi_timer_ts: float = 0.0
    netcon_connected: bool = False
    gsi_observer_slots: dict[str, int] = field(default_factory=dict)
    gsi_player_names: dict[str, str] = field(default_factory=dict)


class EventBroadcaster:
    def __init__(self, maxlen: int = 64):
        self._cond = threading.Condition()
        self._closed = False
        self._seq = 0
        self._subscribers = 0
        self._ever_subscribed = False
        self._history: deque[tuple[int, str, bytes]] = deque(maxlen=maxlen)

    def publish(self, event_name: str, data: dict) -> int:
        payload = json.dumps(data, ensure_ascii=False)
        with self._cond:
            if self._closed:
                return self._seq
            self._seq += 1
            seq = self._seq
            raw = f"id: {seq}\nevent: {event_name}\ndata: {payload}\n\n".encode("utf-8")
            self._history.append((seq, event_name, raw))
            self._cond.notify_all()
            return seq

    def close(self) -> None:
        with self._cond:
            if self._closed:
                return
            self._closed = True
            self._cond.notify_all()

    def current_seq(self) -> int:
        with self._cond:
            return self._seq

    def has_subscribers(self) -> bool:
        with self._cond:
            return self._subscribers > 0

    def has_ever_subscribed(self) -> bool:
        with self._cond:
            return self._ever_subscribed

    def add_subscriber(self) -> None:
        with self._cond:
            self._subscribers += 1
            self._ever_subscribed = True

    def remove_subscriber(self) -> None:
        with self._cond:
            self._subscribers = max(0, self._subscribers - 1)

    def wait_next(self, last_seq: int, timeout: float = 15.0) -> tuple[list[tuple[int, str, bytes]], bool]:
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                pending = [item for item in self._history if item[0] > last_seq]
                if pending:
                    return (pending, self._closed)
                if self._closed:
                    return ([], True)
                rem = deadline - time.monotonic()
                if rem <= 0.0:
                    return ([], False)
                self._cond.wait(timeout=rem)


_cached_cs2_hwnd: int | None = None
_last_hwnd_enum_ts: float = 0.0
_MIN_CS2_CLIENT_W = 320
_MIN_CS2_CLIENT_H = 240


MONITOR_DEFAULTTONEAREST = 2


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL


def _win32_rect_to_qt_logical(hwnd: int, px: int, py: int, pw: int, ph: int) -> tuple[int, int, int, int]:
    screens = QApplication.screens()
    if not screens:
        return (px, py, pw, ph)
    ml = mt = mr = mb = 0
    have_mon = False
    try:
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                ml, mt, mr, mb = mi.rcMonitor.left, mi.rcMonitor.top, mi.rcMonitor.right, mi.rcMonitor.bottom
                have_mon = True
    except Exception:
        pass
    if have_mon:
        mon_w = mr - ml
        mon_h = mb - mt
        best_scr = None
        best_dist = None
        for scr in screens:
            g = scr.geometry()
            dpr = max(0.5, float(scr.devicePixelRatio()))
            sw_p = int(round(g.width() * dpr))
            sh_p = int(round(g.height() * dpr))
            if abs(sw_p - mon_w) <= 2 and abs(sh_p - mon_h) <= 2:
                dist = abs(g.left() - ml) + abs(g.top() - mt)
                if best_dist is None or dist < best_dist:
                    best_dist = dist
                    best_scr = scr
        if best_scr is not None:
            g = best_scr.geometry()
            dpr = max(0.5, float(best_scr.devicePixelRatio()))
            lx = g.left() + int(round((px - ml) / dpr))
            ly = g.top() + int(round((py - mt) / dpr))
            lw = max(1, int(round(pw / dpr)))
            lh = max(1, int(round(ph / dpr)))
            return (lx, ly, lw, lh)
    scr = QApplication.primaryScreen()
    dpr = max(0.5, float(scr.devicePixelRatio())) if scr is not None else 1.0
    if dpr != 1.0:
        return (int(round(px / dpr)), int(round(py / dpr)), max(1, int(round(pw / dpr))), max(1, int(round(ph / dpr))))
    return (px, py, pw, ph)


def _is_cs2_or_self_foreground() -> bool:
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    if not pid.value:
        return False
    if pid.value == os.getpid():
        return True
    return _is_cs2_pid(pid.value)


def _client_rect_on_screen(hwnd: int, min_w: int = 0, min_h: int = 0) -> tuple[int, int, int, int, bool] | None:
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w < min_w or h < min_h:
        return None
    pt = wintypes.POINT(rect.left, rect.top)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    lx, ly, lw, lh = _win32_rect_to_qt_logical(hwnd, pt.x, pt.y, w, h)
    return (lx, ly, lw, lh, user32.GetForegroundWindow() == hwnd)


def find_cs2_client_rect() -> tuple[int, int, int, int, bool] | None:
    global _cached_cs2_hwnd, _last_hwnd_enum_ts

    hwnd = _cached_cs2_hwnd
    if hwnd:
        if user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            info = _client_rect_on_screen(hwnd, _MIN_CS2_CLIENT_W, _MIN_CS2_CLIENT_H)
            if info is not None:
                return info
        _cached_cs2_hwnd = None

    now = time.monotonic()
    if now - _last_hwnd_enum_ts < 0.5:
        return None
    _last_hwnd_enum_ts = now

    target_hwnd = None

    @_ENUM_WINDOWS_PROC
    def enum_cb(cur_hwnd, _lparam):
        nonlocal target_hwnd
        if not user32.IsWindowVisible(cur_hwnd) or user32.IsIconic(cur_hwnd):
            return True
        rect = wintypes.RECT()
        user32.GetClientRect(cur_hwnd, ctypes.byref(rect))
        if rect.right - rect.left < _MIN_CS2_CLIENT_W or rect.bottom - rect.top < _MIN_CS2_CLIENT_H:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(cur_hwnd, ctypes.byref(pid))
        if _is_cs2_pid(pid.value):
            target_hwnd = cur_hwnd
            return False
        return True

    user32.EnumWindows(enum_cb, 0)
    if not target_hwnd:
        return None

    _cached_cs2_hwnd = target_hwnd
    return _client_rect_on_screen(target_hwnd)


class GSIHandler(http.server.BaseHTTPRequestHandler):
    sync_state: SyncState = None
    control_callback = None
    api_handler = None
    api_token: str | None = None
    event_broadcaster: EventBroadcaster | None = None

    def setup(self):
        try:
            self.request.settimeout(1.0)
        except OSError:
            pass
        super().setup()

    def _send_json(self, status: int, data: dict):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def _check_loopback_origin(self) -> tuple[int, dict] | None:
        host = (self.headers.get("Host") or "").strip().lower()
        if not _is_allowed_loopback_host(host, self.server.server_port):
            return (403, {"ok": False, "error": "Forbidden host"})
        if self.headers.get("Origin") is not None or self.headers.get("Sec-Fetch-Site") is not None:
            return (403, {"ok": False, "error": "Browser requests are not allowed"})
        return None

    def _check_api_security(self) -> tuple[int, dict] | None:
        origin_err = self._check_loopback_origin()
        if origin_err is not None:
            return origin_err
        if self.api_token:
            auth = (self.headers.get("Authorization") or "").strip()
            if auth.lower().startswith("bearer "):
                provided = auth[7:].strip()
            else:
                provided = (self.headers.get("X-TruePOV-Token") or "").strip()
            if not provided or not hmac.compare_digest(provided, self.api_token):
                return (401, {"ok": False, "error": "Unauthorized"})
        return None

    def _read_bounded_body(self, max_bytes: int) -> tuple[bytes | None, tuple[int, dict] | None]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return (None, (400, {"ok": False, "error": "Invalid Content-Length"}))
        if length < 0:
            return (None, (400, {"ok": False, "error": "Invalid Content-Length"}))
        if length > max_bytes:
            return (None, (413, {"ok": False, "error": "Request body too large"}))
        if length == 0:
            return (b"", None)
        try:
            return (self.rfile.read(length), None)
        except OSError:
            return (None, None)

    def _handle_api(self, method: str):
        if self.api_handler is None:
            self._send_json(404, {"ok": False, "error": "API not enabled"})
            return
        sec_err = self._check_api_security()
        if sec_err is not None:
            self._send_json(sec_err[0], sec_err[1])
            return
        parsed = urllib.parse.urlsplit(self.path)
        query = {k: v[-1] if len(v) == 1 else v for k, v in urllib.parse.parse_qs(parsed.query).items()}
        payload: dict = {}
        if method in ("POST", "PATCH", "PUT"):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
                return
            if length < 0:
                self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
                return
            if length > _MAX_API_BODY_BYTES:
                self._send_json(413, {"ok": False, "error": "Request body too large"})
                return
            if length > 0:
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    self._send_json(415, {"ok": False, "error": "Content-Type must be application/json"})
                    return
                try:
                    raw_body = self.rfile.read(length)
                except OSError:
                    return
            else:
                raw_body = b""
            if raw_body.strip():
                try:
                    decoded = json.loads(raw_body.decode("utf-8"))
                except Exception:
                    self._send_json(400, {"ok": False, "error": "Invalid JSON body"})
                    return
                if not isinstance(decoded, dict):
                    self._send_json(400, {"ok": False, "error": "JSON body must be an object"})
                    return
                payload = decoded
        try:
            status, body = self.api_handler(method, parsed.path, query, payload)
        except Exception as e:
            self._send_json(500, {"ok": False, "error": str(e)})
            return
        self._send_json(status, body)

    def _handle_sse(self):
        if self.event_broadcaster is None:
            self._send_json(404, {"ok": False, "error": "Events not enabled"})
            return
        sec_err = self._check_api_security()
        if sec_err is not None:
            self._send_json(sec_err[0], sec_err[1])
            return
        parsed = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        raw_filters = query.get("filter")
        event_filter: set[str] | None = None
        if raw_filters:
            names = {part.strip() for v in raw_filters for part in v.split(",") if part.strip()}
            if names:
                event_filter = names

        replay_from: int | None = None
        last_id_hdr = (self.headers.get("Last-Event-ID") or "").strip()
        if last_id_hdr:
            try:
                replay_from = int(last_id_hdr)
            except ValueError:
                replay_from = None

        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.flush()
        except OSError:
            return
        self.close_connection = True

        try:
            self.request.settimeout(5.0)
        except OSError:
            pass

        self.event_broadcaster.add_subscriber()
        try:
            if replay_from is not None:
                last_seq = replay_from
            else:
                last_seq = self.event_broadcaster.current_seq()
                if self.api_handler is not None and (event_filter is None or "status" in event_filter):
                    try:
                        status_code, status_body = self.api_handler("GET", "/status", {}, {})
                        if status_code == 200:
                            init_raw = (
                                f"id: {last_seq}\nevent: status\n"
                                f"data: {json.dumps(status_body, ensure_ascii=False)}\n\n"
                            ).encode("utf-8")
                            self.wfile.write(init_raw)
                            self.wfile.flush()
                    except OSError:
                        return
                    except Exception:
                        pass

            while True:
                events, closed = self.event_broadcaster.wait_next(last_seq, timeout=15.0)
                if events:
                    try:
                        for seq, ev_name, raw in events:
                            last_seq = seq
                            if event_filter is None or ev_name in event_filter:
                                self.wfile.write(raw)
                        self.wfile.flush()
                    except OSError:
                        break
                elif not closed:
                    try:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                    except OSError:
                        break
                if closed:
                    break
        finally:
            self.event_broadcaster.remove_subscriber()

    def _handle_openapi(self):
        sec_err = self._check_api_security()
        if sec_err is not None:
            self._send_json(sec_err[0], sec_err[1])
            return
        spec_path = BASE_DIR / "openapi.yaml"
        if not spec_path.is_file():
            self._send_json(404, {"ok": False, "error": "openapi.yaml not found"})
            return
        try:
            body = spec_path.read_bytes()
        except OSError as e:
            self._send_json(500, {"ok": False, "error": str(e)})
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/yaml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def do_OPTIONS(self):
        self._send_json(403, {"ok": False, "error": "Preflight not allowed"})

    def do_GET(self):
        req_path = urllib.parse.urlsplit(self.path).path
        if req_path == "/events":
            self._handle_sse()
            return
        if req_path == "/openapi.yaml":
            self._handle_openapi()
            return
        self._handle_api("GET")

    def do_PATCH(self):
        self._handle_api("PATCH")

    def do_PUT(self):
        self._handle_api("PUT")

    def do_DELETE(self):
        self._handle_api("DELETE")

    @staticmethod
    def _parse_vec3(raw) -> tuple[float, float, float] | None:
        parts = raw.split(",")
        if len(parts) < 2:
            return None
        try:
            fx = float(parts[0])
            fy = float(parts[1])
            fz = float(parts[2]) if len(parts) >= 3 else 0.0
        except ValueError:
            return None
        if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(fz)):
            return None
        return (round(fx, 1), round(fy, 1), round(fz, 1))

    @staticmethod
    def _extract_pose(p_obj: dict, prev_yaw: float) -> tuple[float, float, float, float] | None:
        pos_str = p_obj.get("position")
        if not pos_str:
            return None
        pos = GSIHandler._parse_vec3(pos_str)
        if pos is None:
            return None
        yaw = prev_yaw
        fwd_str = p_obj.get("forward")
        if fwd_str:
            fparts = fwd_str.split(",")
            if len(fparts) >= 2:
                try:
                    fx, fy = float(fparts[0]), float(fparts[1])
                    if math.isfinite(fx) and math.isfinite(fy) and (abs(fx) > 1e-6 or abs(fy) > 1e-6):
                        yaw = round(math.degrees(math.atan2(fy, fx)), 1)
                except ValueError:
                    pass
        return (*pos, yaw)

    @staticmethod
    def _has_c4_weapon(p_obj: dict) -> bool:
        weapons = p_obj.get("weapons")
        if not isinstance(weapons, dict):
            return False
        for w in weapons.values():
            if not isinstance(w, dict):
                continue
            if str(w.get("name", "")).lower() == "weapon_c4" or str(w.get("type", "")).lower() == "c4":
                return True
        return False

    @classmethod
    def _ingest_player(
        cls,
        sid_s: str,
        p_obj: dict,
        prev_poses: dict[str, tuple[float, float, float, float]],
        pose_map: dict[str, tuple[float, float, float, float]],
        obs_slots: dict[str, int],
        p_names: dict[str, str],
    ) -> tuple[bool, bool]:
        """Merge one GSI player entry without overwriting existing keys. Returns (has_weapons, carries_c4)."""
        slot_raw = p_obj.get("observer_slot")
        if slot_raw is not None and sid_s not in obs_slots:
            try:
                obs_slots[sid_s] = int(slot_raw)
            except (TypeError, ValueError):
                pass
        pname_raw = p_obj.get("name")
        if pname_raw and sid_s not in p_names:
            p_names[sid_s] = str(pname_raw)
        has_weapons = isinstance(p_obj.get("weapons"), dict)
        st = p_obj.get("state") or {}
        if st.get("health", 1) <= 0:
            return (has_weapons, False)
        carries_c4 = cls._has_c4_weapon(p_obj)
        if sid_s not in pose_map:
            prev_yaw = prev_poses[sid_s][3] if sid_s in prev_poses else 0.0
            pose = cls._extract_pose(p_obj, prev_yaw)
            if pose is not None:
                pose_map[sid_s] = pose
        return (has_weapons, carries_c4)

    @staticmethod
    def _normalize_bomb_state(raw_state) -> str:
        raw_st = str(raw_state).lower()
        if raw_st in ("carried", "planting"):
            return "carried"
        if raw_st == "dropped":
            return "dropped"
        if raw_st in ("planted", "defusing"):
            return "planted"
        return "none"

    def do_POST(self):
        parsed_path = urllib.parse.urlsplit(self.path).path
        if parsed_path != "/" and self.api_handler is not None:
            self._handle_api("POST")
            return
        origin_err = self._check_loopback_origin()
        if origin_err is not None:
            self._send_json(origin_err[0], origin_err[1])
            return
        body, body_err = self._read_bounded_body(_MAX_GSI_BODY_BYTES)
        if body_err is not None:
            self._send_json(body_err[0], body_err[1])
            return
        if body is None:
            return
        try:
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except OSError:
            return
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return

        if parsed_path == "/control" and self.control_callback is not None:
            self.control_callback(payload)
            return

        now = time.monotonic()
        with self.sync_state.lock:
            self.sync_state.gsi_connected = True
            self.sync_state.gsi_last_ts = now
            player = payload.get("player") or {}
            self.sync_state.activity = str(player.get("activity", ""))
            sid = player.get("steamid")
            if sid:
                self.sync_state.observed_steamid = str(sid)
            mp = payload.get("map") or {}
            if "round" in mp:
                self.sync_state.round_num = int(mp["round"])

            pose_map: dict[str, tuple[float, float, float, float]] = {}

            prev_poses = self.sync_state.gsi_live_poses
            allp = payload.get("allplayers") or {}
            has_weapons_data = False
            c4_weapon_sid = ""
            obs_slots: dict[str, int] = {}
            p_names: dict[str, str] = {}
            for p_sid, p_obj in allp.items():
                if not isinstance(p_obj, dict):
                    continue
                sid_s = str(p_sid)
                has_w, has_c4 = self._ingest_player(sid_s, p_obj, prev_poses, pose_map, obs_slots, p_names)
                has_weapons_data = has_weapons_data or has_w
                if has_c4 and not c4_weapon_sid:
                    c4_weapon_sid = sid_s

            if sid:
                sid_s = str(sid)
                has_w, has_c4 = self._ingest_player(sid_s, player, prev_poses, pose_map, obs_slots, p_names)
                has_weapons_data = has_weapons_data or has_w
                if has_c4 and not c4_weapon_sid:
                    c4_weapon_sid = sid_s

            if obs_slots:
                self.sync_state.gsi_observer_slots = obs_slots
            if p_names:
                self.sync_state.gsi_player_names = p_names

            if pose_map and pose_map != prev_poses:
                self.sync_state.gsi_prev_poses = prev_poses
                self.sync_state.gsi_prev_ts = self.sync_state.gsi_last_change_ts
                self.sync_state.gsi_live_poses = pose_map
                self.sync_state.gsi_last_change_ts = now
                self.sync_state.gsi_pos_seq += 1

            bomb_obj = payload.get("bomb")
            parsed_bomb = None
            if isinstance(bomb_obj, dict):
                b_state = self._normalize_bomb_state(bomb_obj.get("state", ""))
                b_sid = str(bomb_obj.get("player", "") or "")
                if b_state == "dropped" and c4_weapon_sid:
                    b_state = "carried"
                    b_sid = c4_weapon_sid
                elif b_state == "carried" and c4_weapon_sid:
                    b_sid = c4_weapon_sid
                b_pos_str = bomb_obj.get("position")
                if b_state != "none" and b_pos_str:
                    b_pos = self._parse_vec3(str(b_pos_str))
                    if b_pos is not None:
                        parsed_bomb = (b_state, *b_pos, b_sid)
            elif c4_weapon_sid and c4_weapon_sid in pose_map:
                cx, cy, cz, _ = pose_map[c4_weapon_sid]
                parsed_bomb = ("carried", cx, cy, cz, c4_weapon_sid)
            self.sync_state.gsi_bomb = parsed_bomb
            self.sync_state.gsi_has_weapons = has_weapons_data

            pc = payload.get("phase_countdowns")
            cur_phase = str(pc.get("phase", "")) if isinstance(pc, dict) else ""
            ends_raw = pc.get("phase_ends_in") if isinstance(pc, dict) else None
            if ends_raw is None and isinstance(bomb_obj, dict) and bomb_obj.get("countdown") is not None:
                cur_phase = f"bomb:{bomb_obj.get('state', '')}"
                ends_raw = bomb_obj.get("countdown")
            if ends_raw is not None:
                try:
                    ends_f = float(ends_raw)
                except (TypeError, ValueError):
                    ends_f = None
                if ends_f is not None:
                    prev_phase = self.sync_state.gsi_phase
                    prev_ends = self.sync_state.gsi_phase_ends_in
                    if cur_phase == prev_phase and 0.0 < (prev_ends - ends_f) <= 2.0:
                        wall_dt = (now - self.sync_state.gsi_timer_ts) if self.sync_state.gsi_timer_ts > 0.0 else 0.0
                        self.sync_state.gsi_timer_seq += 1
                        self.sync_state.gsi_timer_delta_sec = prev_ends - ends_f
                        self.sync_state.gsi_timer_wall_dt = wall_dt
                        self.sync_state.gsi_timer_ts = now
                    elif cur_phase != prev_phase or self.sync_state.gsi_timer_ts == 0.0:
                        self.sync_state.gsi_timer_ts = now
                    self.sync_state.gsi_phase = cur_phase
                    self.sync_state.gsi_phase_ends_in = ends_f
                    self.sync_state.gsi_phase_ts = now

    def log_message(self, format, *args):
        return


def start_gsi_server(
    sync_state: SyncState,
    control_callback=None,
    api_handler=None,
    api_token: str | None = None,
    event_broadcaster: EventBroadcaster | None = None,
    port: int = GSI_PORT,
):
    class BoundHandler(GSIHandler):
        pass

    class ExclusiveHTTPServer(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False
        request_queue_size = 64

    BoundHandler.sync_state = sync_state
    BoundHandler.control_callback = staticmethod(control_callback) if control_callback else None
    BoundHandler.api_handler = staticmethod(api_handler) if api_handler else None
    BoundHandler.api_token = api_token
    BoundHandler.event_broadcaster = event_broadcaster
    server = ExclusiveHTTPServer(("127.0.0.1", port), BoundHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


class NetconWorker(threading.Thread):
    def __init__(self, sync_state: SyncState, auto_cvars: bool = True):
        super().__init__(daemon=True)
        self.sync_state = sync_state
        self.auto_cvars = auto_cvars
        self.stop_flag = False
        self._sock: socket.socket | None = None
        self._send_lock = threading.Lock()
        self._wake_event = threading.Event()
        self._connected_event = threading.Event()
        self._radar_hidden = False
        self.auto_hide_radar = True
        self._voice_modified = False

    def is_connected(self) -> bool:
        with self._send_lock:
            return self._sock is not None

    def ensure_connected(self, timeout: float = 0.8) -> bool:
        if self.is_connected():
            return True
        self._wake_event.set()
        self._connected_event.wait(timeout)
        return self.is_connected()

    def send_cmd(self, cmd: str) -> bool:
        failed = False
        with self._send_lock:
            if self._sock:
                try:
                    self._sock.sendall((cmd.strip() + "\n").encode("utf-8"))
                    return True
                except OSError:
                    self._sock = None
                    self._connected_event.clear()
                    failed = True
        if failed:
            with self.sync_state.lock:
                self.sync_state.netcon_connected = False
        return False

    def mark_radar_hidden(self):
        with self._send_lock:
            self._radar_hidden = True

    def set_auto_hide_radar(self, enabled: bool):
        with self._send_lock:
            self.auto_hide_radar = bool(enabled)

    def hide_radar(self) -> bool:
        sent = self.send_cmd("cl_drawhud_force_radar -1")
        if sent:
            self.mark_radar_hidden()
        return sent

    def sync_radar_cvar(self, hide: bool, in_menu: bool = False) -> bool:
        hide = bool(hide)
        self.set_auto_hide_radar(hide)
        if hide:
            return self.hide_radar() if not in_menu else False
        sent = self.send_cmd("cl_drawhud_force_radar 0")
        if sent:
            with self._send_lock:
                self._radar_hidden = False
        return sent

    def restore_radar(self) -> bool:
        with self._send_lock:
            if self._radar_hidden and self._sock:
                try:
                    self._sock.sendall(b"cl_drawhud_force_radar 0\n")
                    self._radar_hidden = False
                    return True
                except OSError:
                    pass
        return False

    def set_voice_indices(self, lo: int, hi: int) -> bool:
        lo_i = int(lo)
        hi_i = int(hi)
        sent = self.send_cmd(f"tv_listen_voice_indices {lo_i}; tv_listen_voice_indices_h {hi_i}")
        if sent:
            with self._send_lock:
                self._voice_modified = (lo_i != 0 or hi_i != 0)
        return sent

    def restore_voice(self) -> bool:
        with self._send_lock:
            if self._voice_modified and self._sock:
                try:
                    self._sock.sendall(b"tv_listen_voice_indices 0; tv_listen_voice_indices_h 0\n")
                    self._voice_modified = False
                    return True
                except OSError:
                    pass
        return False

    def stop_and_restore(self):
        restored_r = self.restore_radar()
        restored_v = self.restore_voice()
        self.stop_flag = True
        self._wake_event.set()
        if restored_r or restored_v:
            time.sleep(0.05)

    def run(self):
        while not self.stop_flag:
            self._wake_event.clear()
            sock = None
            try:
                sock = socket.create_connection((NETCON_HOST, NETCON_PORT), timeout=0.5)
                sock.settimeout(0.5)
                with self._send_lock:
                    self._sock = sock
                    self._connected_event.set()
                with self.sync_state.lock:
                    self.sync_state.netcon_connected = True

                if self.auto_cvars:
                    with self._send_lock:
                        hide_r = self.auto_hide_radar
                    radar_cvar = "cl_drawhud_force_radar -1" if hide_r else "cl_drawhud_force_radar 0"
                    if (
                        self.send_cmd(f"{radar_cvar}; cl_demo_predict 1; spec_show_xray 0; cl_spec_show_bindings 0")
                        and hide_r
                    ):
                        self.mark_radar_hidden()

                while not self.stop_flag:
                    try:
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                    except socket.timeout:
                        continue
            except OSError:
                self._wake_event.wait(1.5)
            finally:
                with self._send_lock:
                    if self._sock is sock:
                        self._sock = None
                        self._connected_event.clear()
                with self.sync_state.lock:
                    self.sync_state.netcon_connected = False
                if sock:
                    try:
                        sock.close()
                    except OSError:
                        pass


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_angle(a: float, b: float, t: float) -> float:
    return a + _angle_delta(a, b) * t


def _angle_delta(a: float, b: float) -> float:
    return ((b - a + 540.0) % 360.0) - 180.0


def catmull_rom(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def catmull_rom_angle(a0: float, a1: float, a2: float, a3: float, t: float) -> float:
    u1 = a1
    u0 = u1 + _angle_delta(u1, a0)
    u2 = u1 + _angle_delta(u1, a2)
    u3 = u2 + _angle_delta(u2, a3)
    return catmull_rom(u0, u1, u2, u3, t)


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


class _HotkeyButton(QPushButton):
    def __init__(self, settings_win: "RadarSettingsWindow", cfg_key: str):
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
        self.setText("Press key...")
        self.settings_win.set_hotkey_status("Press a shortcut (Esc or click again to cancel)", "#9aa4b2")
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
            self.settings_win.set_hotkey_status("Tab cannot be used as a global shortcut", "#e5a95c")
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
            self.settings_win.set_hotkey_status("Windows key shortcuts are not supported", "#e5a95c")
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
            self.settings_win.set_hotkey_status("Unsupported key for global shortcut", "#e5a95c")
            self._end_capture(clear_status=False)
            return
        if not _is_safe_global_hotkey(mods, vk):
            self.settings_win.set_hotkey_status("Add Ctrl/Alt/Shift for letter, number, or typing keys", "#e5a95c")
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

    def apply_scale(self):
        lw = max(1.0, self._logical_width())
        lh = max(1.0, self._logical_height())
        eff_s = max(self._scale(), 80.0 / lw, 40.0 / lh)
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

    def sync_calib_mode(self, calib: bool):
        was_visible = self.isVisible()
        if not calib:
            self._clear_drag_state()
        self.setWindowFlag(Qt.WindowTransparentForInput, not calib)
        if calib:
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.unsetCursor()
        if not self.is_enabled():
            self.hide()
            return
        if calib:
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

    def _update_calib_cursor(self, pos: QPointF):
        if not self.overlay.calib_mode:
            return
        self.setCursor(Qt.SizeFDiagCursor if self._is_in_resize_zone(pos) else Qt.SizeAllCursor)

    def enterEvent(self, event):
        if self.overlay.calib_mode:
            self._update_calib_cursor(event.position())
        super().enterEvent(event)

    def mousePressEvent(self, event):
        if self.overlay.calib_mode and event.button() == Qt.LeftButton:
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
        if not self.overlay.calib_mode:
            self._clear_drag_state()
            return
        if self._drag_mode is not None and not (event.buttons() & Qt.LeftButton):
            self._clear_drag_state()
            self._update_calib_cursor(event.position())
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
            self._update_calib_cursor(event.position())

    def _set_scale(self, raw_scale: float):
        self.overlay.cfg[self.SCALE_KEY] = max(0.50, min(1.80, round(raw_scale, 2)))
        self.apply_scale()
        self.overlay.settings_win.refresh_labels()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            had_drag = self._drag_mode is not None
            self._clear_drag_state()
            if had_drag:
                self.overlay._save_cfg_debounced()
        if self.overlay.calib_mode:
            self._update_calib_cursor(event.position())

    def focusOutEvent(self, event):
        self._clear_drag_state()
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._clear_drag_state()
        super().hideEvent(event)

    def wheelEvent(self, event):
        if not self.overlay.calib_mode:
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
    ):
        s = max(0.01, s)
        painter.save()
        painter.scale(1.0 / s, 1.0 / s)
        f = QFont()
        f.setFamilies(HUD_FONT_FAMILIES)
        f.setWeight(weight)
        f.setPixelSize(max(5, int(round(px * s))))
        f.setStyleStrategy(QFont.PreferAntialias)
        s_rect = QRectF(rect.x() * s, rect.y() * s, rect.width() * s, rect.height() * s)
        if tight_vcenter:
            fm = QFontMetricsF(f)
            tb = fm.tightBoundingRect(text)
            v_off = -tb.center().y() - (fm.ascent() - fm.descent()) / 2.0
            s_rect = s_rect.translated(0.0, v_off)
        painter.setFont(f)
        painter.setPen(color)
        painter.drawText(s_rect, align, text)
        painter.restore()

    def _draw_calib_chrome(
        self,
        painter: QPainter,
        s: float,
        title_rect: QRectF | None = None,
        title_align: Qt.AlignmentFlag = Qt.AlignHCenter | Qt.AlignTop,
    ):
        if not self.overlay.calib_mode:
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

        if self.HUD_TITLE:
            t_rect = title_rect if title_rect is not None else QRectF(0.0, 2.0, float(w), 12.0)
            self._draw_hud_text(painter, t_rect, title_align, self.HUD_TITLE, 9.0, QFont.DemiBold, QColor("#b8c6d8"), s)

        grip = QRectF(w - 18.0, h - 18.0, 16.0, 16.0)
        painter.setBrush(QColor(31, 35, 41, 230))
        painter.setPen(QPen(QColor(72, 123, 176, 200), 1.0 / s))
        painter.drawRoundedRect(grip, 4.0, 4.0)
        gf = QFont("Segoe UI", 9, QFont.Bold)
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
        if tab_held and not self.overlay.calib_mode:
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

        if self.overlay.calib_mode and not self.overlay.has_keystrokes and not self.overlay._is_preview:
            pill = QRectF(4.0, self._logical_height() - 14.0, 58.0, 12.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(18, 20, 24, 215))
            painter.drawRoundedRect(pill, 3.0, 3.0)
            self._draw_hud_text(painter, pill, Qt.AlignCenter, "No key data", 7.5, QFont.Normal, QColor("#e5a95c"), s)

        if style in ("classic", "mouse"):
            title_rect = QRectF(168.0, 3.0, w_log - 172.0, 12.0)
            title_align = Qt.AlignRight | Qt.AlignTop
        else:
            title_pill = QRectF(w_log - 62.0, 2.0, 60.0, 13.0)
            if self.overlay.calib_mode:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(18, 20, 24, 215))
                painter.drawRoundedRect(title_pill, 3.0, 3.0)
            title_rect = QRectF(w_log - 62.0, 2.0, 58.0, 13.0)
            title_align = Qt.AlignCenter

        self._draw_calib_chrome(
            painter,
            s,
            title_rect=title_rect,
            title_align=title_align,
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

    def _update_calib_cursor(self, pos: QPointF):
        if not self.overlay.calib_mode:
            return
        if self._is_in_resize_zone(pos):
            self.setCursor(Qt.SizeFDiagCursor)
        elif self._is_in_right_width_zone(pos) or self._is_in_left_width_zone(pos):
            self.setCursor(Qt.SizeHorCursor)
        else:
            self.setCursor(Qt.SizeAllCursor)

    def mousePressEvent(self, event):
        if self.overlay.calib_mode and event.button() == Qt.LeftButton:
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
        if not self.overlay.calib_mode:
            self._clear_drag_state()
            return
        if self._drag_mode is not None and not (event.buttons() & Qt.LeftButton):
            self._clear_drag_state()
            self._update_calib_cursor(event.position())
            return
        if self._drag_mode == "resize_w_right" and self._resize_start_pos is not None:
            dx = event.globalPosition().toPoint().x() - self._resize_start_pos.x()
            self._set_strafe_width(self._resize_start_w_log + dx / max(0.01, self._scale()))
            self.overlay.settings_win.refresh_labels()
            self.update()
        elif self._drag_mode == "resize_w_left" and self._resize_start_pos is not None:
            dx = event.globalPosition().toPoint().x() - self._resize_start_pos.x()
            self._set_strafe_width(self._resize_start_w_log - dx / max(0.01, self._scale()))
            cx, _, cw, _ = self._drag_ref_rect or self._ref_rect()
            new_x = max(cx, min(self._resize_start_right - self.width(), cx + max(0, cw - self.width())))
            self.move(new_x, self.y())
            self.overlay.cfg[self.REL_X_KEY] = (new_x - cx) / max(1, cw)
            self.overlay.settings_win.refresh_labels()
            self.update()
        elif self._drag_mode is None:
            self._update_calib_cursor(event.position())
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

        if not self.overlay.calib_mode:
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
        min_left = 132.0 if self.overlay.calib_mode else 90.0
        min_left_compact = 132.0 if self.overlay.calib_mode else 88.0

        tiers = [
            ([("hit", "Hit", 4.6), ("kill", "Kill", 5.6), ("tag", "Tagged", 5.8)], 8.5, 2.5, 6.5, min_left),
            ([("hit", "Hit", 4.6), ("kill", "Kill", 5.6), ("tag", "Tag", 5.8)], 8.0, 2.2, 5.0, min_left_compact),
        ]

        chosen = None
        for items, font_px, icon_gap, item_gap, tier_min_left in tiers:
            f = QFont()
            f.setFamilies(HUD_FONT_FAMILIES)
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
        if tab_held and not self.overlay.calib_mode:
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

        if not self.overlay.calib_mode:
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

        if self.overlay.calib_mode:
            pill_y = (card_h - 18.0) * 0.36
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(138, 178, 224, 190))
            painter.drawRoundedRect(QRectF(1.8, pill_y, 2.4, 16.0), 1.2, 1.2)
            painter.drawRoundedRect(QRectF(w_log - 4.2, pill_y, 2.4, 16.0), 1.2, 1.2)

        title_rect = QRectF(68.0, 2.0, max(60.0, w_log - 122.0), 12.0)
        if self.overlay.calib_mode and legend_left is not None and (title_rect.right() + 4.0) > legend_left:
            title_rect = QRectF(64.0, 2.0, max(54.0, (legend_left - 4.0) - 64.0), 12.0)

        self._draw_calib_chrome(
            painter,
            s,
            title_rect=title_rect,
            title_align=Qt.AlignHCenter | Qt.AlignTop,
        )


class UtilityHitOverlay(_DraggableHudOverlay):
    BASE_W = 192
    BASE_H = 138
    REL_X_KEY = "flash_rel_x"
    REL_Y_KEY = "flash_rel_y"
    SCALE_KEY = "flash_scale"
    ENABLED_KEY = "flash_enabled"
    HUD_TITLE = "Utility Hit"

    def __init__(self, overlay: "TruePovOverlay"):
        super().__init__(overlay)
        self.active_hits: list[tuple[str, int, int, float, float, float, int, bool]] = []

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
        info: tuple[str, int, int, float, float, float, int, bool],
    ):
        kind, _, count, primary_val, bar_frac, fade_alpha, kills, is_burning = info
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
            title = "Flash Hit"
            val_str = f"{primary_val:.1f}s"
        elif kind == "he":
            self._draw_he_icon(painter, icon_cx, icon_cy, fg_a)
            title = "HE Hit"
            val_str = f"-{int(round(primary_val))}"
        else:
            self._draw_fire_icon(painter, icon_cx, icon_cy, fg_a)
            title = "Fire Hit"
            val_str = f"-{int(round(primary_val))}"

        self._draw_hud_text(painter, QRectF(24.0, cy + 5.5, 58.0, 18.0), Qt.AlignLeft | Qt.AlignVCenter, title, 11.0, QFont.DemiBold, QColor(240, 244, 248, fg_a), s)
        self._draw_hud_text(painter, QRectF(82.0, cy + 6.5, 28.0, 16.0), Qt.AlignLeft | Qt.AlignVCenter, f"×{count}", 10.0, QFont.DemiBold, QColor(184, 198, 216, fg_a), s)

        val_right = self.BASE_W - 9.0
        self._draw_hud_text(painter, QRectF(110.0, cy + 5.5, val_right - 110.0, 18.0), Qt.AlignRight | Qt.AlignVCenter, val_str, 11.0, QFont.DemiBold, QColor(244, 247, 250, fg_a), s)

        if kills > 0:
            vf = QFont()
            vf.setFamilies(HUD_FONT_FAMILIES)
            vf.setWeight(QFont.DemiBold)
            vf.setPixelSize(max(7, int(round(11.0 * s))))
            val_w = QFontMetricsF(vf).horizontalAdvance(val_str) / max(0.01, s)
            kill_anchor_x = val_right - val_w - 5.0
            if kills > 1:
                kf = QFont()
                kf.setFamilies(HUD_FONT_FAMILIES)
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
                    if (self.overlay._is_playing and not self.overlay.calib_mode)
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
        if tab_held and not self.overlay.calib_mode:
            return

        cards = self.active_hits
        if not cards:
            if not self.overlay.calib_mode:
                return
            cards = [
                ("flash", 0, 2, 3.4, 0.68, 1.0, 0, False),
                ("he", 1, 2, 118.0, 0.78, 1.0, 1, False),
                ("fire", 2, 2, 64.0, 1.0, 1.0, 0, True),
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

        self._draw_calib_chrome(
            painter,
            s,
            title_rect=QRectF(6.0, 2.0, 110.0, 12.0),
            title_align=Qt.AlignLeft | Qt.AlignTop,
        )


class NextRoundOverlay(_DraggableHudOverlay):
    BASE_W = 200
    BASE_H = 54
    REL_X_KEY = "next_round_rel_x"
    REL_Y_KEY = "next_round_rel_y"
    SCALE_KEY = "next_round_scale"
    ENABLED_KEY = "next_round_enabled"
    HUD_TITLE = ""

    def __init__(self, overlay: "TruePovOverlay"):
        self.active_skip: tuple[int, int, float, float, float, str, str, tuple[int, int] | None, float] | None = None
        self._hovered: bool = False
        super().__init__(overlay)
        self.setWindowFlag(Qt.WindowTransparentForInput, False)
        self.setCursor(Qt.PointingHandCursor)

    def sync_calib_mode(self, calib: bool):
        if not calib:
            self._clear_drag_state()
        self._hovered = False
        self.setWindowFlag(Qt.WindowTransparentForInput, False)
        self.setCursor(Qt.SizeAllCursor if calib else Qt.PointingHandCursor)
        if not self.is_enabled():
            self.hide()
            return
        if calib:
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
        if not self.overlay.calib_mode:
            self.setCursor(Qt.PointingHandCursor)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if self.overlay.calib_mode:
            super().mousePressEvent(event)
        elif event.button() == Qt.LeftButton:
            mode = self.active_skip[5] if self.active_skip is not None else None
            if mode in ("save_skip", "enemy_save_skip"):
                self.overlay.cancel_save_skip_now()
            elif mode == "halftime_skip":
                self.overlay.cancel_halftime_skip_now()
            elif mode == "match_end_pause":
                self.overlay.cancel_final_pause_now()
            else:
                self.overlay.cancel_death_skip_now()

    def mouseMoveEvent(self, event):
        if self.overlay.calib_mode:
            super().mouseMoveEvent(event)
        else:
            self.setCursor(Qt.PointingHandCursor)

    def nativeEvent(self, eventType, message):
        if not self.overlay.calib_mode:
            msg = _extract_win32_msg(eventType, message)
            if msg is not None and msg.message == WM_MOUSEACTIVATE:
                return (True, MA_NOACTIVATE)
        return super().nativeEvent(eventType, message)

    def paintEvent(self, event):
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.calib_mode:
            return

        info = self.active_skip
        if info is None:
            if not self.overlay.calib_mode:
                return
            info = (1, 0, 0.38, 1.9, 3.0, "death_skip", "Next Round", None, 1.0)

        _, _, progress, rem_sec, _, mode, label, _, fade_alpha = info
        draw_alpha = 1.0 if self.overlay.calib_mode else max(0.0, min(1.0, float(fade_alpha)))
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
        hovered = self._hovered and not self.overlay.calib_mode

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

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(240, 244, 248, 245))
        eyebrow: str | None = None
        if mode in ("save_skip", "enemy_save_skip", "halftime_skip"):
            painter.drawPolygon(QPolygonF([QPointF(10.0, 21.6), QPointF(16.5, 26.0), QPointF(10.0, 30.4)]))
            painter.drawPolygon(QPolygonF([QPointF(16.5, 21.6), QPointF(23.0, 26.0), QPointF(16.5, 30.4)]))
            eyebrow = {
                "halftime_skip": "Halftime",
                "enemy_save_skip": "Enemy Save Round",
            }.get(mode, "Save Round")
            disp_label = "Cancel Skip" if hovered else label
        elif mode == "match_end_pause":
            painter.drawRoundedRect(QRectF(12.0, 21.0, 3.2, 10.0), 1.0, 1.0)
            painter.drawRoundedRect(QRectF(17.6, 21.0, 3.2, 10.0), 1.0, 1.0)
            eyebrow = "Match Ended"
            disp_label = "Cancel Pause" if hovered else label
        else:
            painter.drawPolygon(QPolygonF([QPointF(12.0, 21.2), QPointF(20.5, 26.0), QPointF(12.0, 30.8)]))
            disp_label = "Cancel Skip" if hovered else label

        sub_max_w = (self.BASE_W - 50.0) if self.overlay.calib_mode else (self.BASE_W - 36.0)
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
        )
        self._draw_hud_text(
            painter,
            sub_rect,
            Qt.AlignLeft | Qt.AlignVCenter,
            "Click or press any key to cancel",
            8.5,
            QFont.Normal,
            QColor(176, 192, 212, 210),
            s,
        )
        self._draw_hud_text(
            painter,
            timer_rect,
            Qt.AlignRight | Qt.AlignVCenter,
            f"{max(0.0, rem_sec):.1f}s",
            11.0,
            QFont.DemiBold,
            QColor(184, 198, 216, 240),
            s,
        )
        painter.restore()

        self._draw_calib_chrome(painter, s)


class VoiceOverlay(_DraggableHudOverlay):
    BASE_W = 340
    BASE_H = 132
    REL_X_KEY = "voice_rel_x"
    REL_Y_KEY = "voice_rel_y"
    SCALE_KEY = "voice_scale"
    ENABLED_KEY = "voice_hud_enabled"
    HUD_TITLE = "Voice"

    def __init__(self, overlay: "TruePovOverlay"):
        self.active_speakers: list[tuple[int, str, int, QColor, bool, bool, float, bool, float, str]] = []
        super().__init__(overlay)

    def is_enabled(self) -> bool:
        return bool(self.overlay.cfg.get("voice_hud_enabled", True)) and str(self.overlay.cfg.get("voice_mode", "team")) != "off"

    def _logical_height(self) -> float:
        if self.overlay.calib_mode:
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
        py = max(cy, base_py - max(0, self.height() - base_h))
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
        if tab_held and not self.overlay.calib_mode:
            return

        speakers = self.active_speakers
        if not speakers:
            if not self.overlay.calib_mode:
                return
            speakers = [
                (0, "You", 3, VOICE_PLAYER_COLORS["blue"], True, True, 1.0, False, 0.0, "Long A"),
                (1, "Teammate", 3, VOICE_PLAYER_COLORS["purple"], False, False, 1.0, False, 0.0, ""),
            ]
            if (
                bool(self.overlay.cfg.get("voice_enemy_reaction", False))
                and str(self.overlay.cfg.get("voice_mode", "team")) == "team"
            ):
                speakers.append(
                    (2, "Enemy", 2, VOICE_PLAYER_COLORS["yellow"], False, False, 1.0, True, 0.68, "")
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
        font.setFamilies(HUD_FONT_FAMILIES)
        font.setWeight(QFont.Bold)
        font.setPixelSize(max(7, int(round(14.0 * s))))
        font.setStyleStrategy(QFont.PreferAntialias)
        fm = QFontMetricsF(font)
        max_text_w_px = (self.BASE_W - 67.0) * s

        badge_font = QFont()
        badge_font.setFamilies(HUD_FONT_FAMILIES)
        badge_font.setWeight(QFont.Bold)
        badge_font.setPixelSize(max(6, int(round(8.5 * s))))
        badge_font.setStyleStrategy(QFont.PreferAntialias)
        badge_fm = QFontMetricsF(badge_font)

        max_rows = 5 if self.overlay.calib_mode else VOICE_MAX_ROWS
        for idx, (p_idx, name, team_num, dot_col, is_alive, is_pov, alpha, is_reaction, reaction_frac, place) in enumerate(speakers[:max_rows]):
            ry = base_y - (idx + 1) * row_h
            team_col = HUD_TEAM_COLORS.get(team_num, QColor(232, 232, 232))
            place_txt = f"@{place}" if (not is_reaction and is_alive and place) else ""
            place_w = fm.horizontalAdvance(place_txt) / s if place_txt else 0.0
            place_gap = 5.0 if place_txt else 0.0
            if is_reaction:
                badge_text = "ENEMY"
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
                if (self.overlay._is_playing and not self.overlay.calib_mode)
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
            painter.setBrush(QColor(dot_col.red(), dot_col.green(), dot_col.blue(), max(20, int(250 * alpha))))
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

        if self.overlay.calib_mode and not self.overlay.has_voice:
            self._draw_hud_text(
                painter,
                QRectF(self.BASE_W - 108.0, 2.0, 102.0, 14.0),
                Qt.AlignRight | Qt.AlignTop,
                "No voice data",
                9.0,
                QFont.Normal,
                QColor("#e5a95c"),
                s,
            )

        self._draw_calib_chrome(
            painter,
            s,
            title_rect=QRectF(6.0, 2.0, 100.0, 14.0),
            title_align=Qt.AlignLeft | Qt.AlignTop,
        )


class NadeChatOverlay(_DraggableHudOverlay):
    BASE_W = 360
    BASE_H = 148
    REL_X_KEY = "nade_chat_rel_x"
    REL_Y_KEY = "nade_chat_rel_y"
    SCALE_KEY = "nade_chat_scale"
    ENABLED_KEY = "nade_chat_enabled"
    HUD_TITLE = "Utility Chat"

    def __init__(self, overlay: "TruePovOverlay"):
        self.active_messages: list[tuple[int, QColor, str, str, float, str]] = []
        super().__init__(overlay)

    def paintEvent(self, event):
        tab_held = bool(self.overlay._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.overlay.calib_mode:
            return

        msgs = self.active_messages
        if not msgs:
            if not self.overlay.calib_mode:
                return
            msgs = [
                (3, VOICE_PLAYER_COLORS["blue"], "Player", "inc", 1.0, "Long A"),
                (3, VOICE_PLAYER_COLORS["yellow"], "Teammate", "flash", 1.0, "Under A"),
                (3, VOICE_PLAYER_COLORS["green"], "Teammate", "he", 1.0, "Bombsite B"),
            ]

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        s = max(0.01, self.width() / float(self.BASE_W))
        painter.scale(s, s)

        painter.save()
        painter.scale(1.0 / s, 1.0 / s)

        font = QFont()
        font.setFamilies(HUD_FONT_FAMILIES)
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

        n_msgs = min(NADE_CHAT_MAX_ROWS, len(msgs))
        shown = msgs[-n_msgs:]
        for idx, (team_num, dot_col, name, nade_code, raw_alpha, place) in enumerate(reversed(shown)):
            alpha = max(0.0, min(1.0, float(raw_alpha)))
            if alpha <= 0.01:
                continue
            ry = base_y - (idx + 1) * row_h
            a255 = max(5, min(255, int(round(252 * alpha))))
            sh_col = QColor(0, 0, 0, max(5, int(round(215 * alpha))))
            team_tag = "[CT]" if team_num == 3 else "[T]"
            team_col = QColor(154, 194, 236, a255) if team_num == 3 else QColor(232, 196, 118, a255)
            nade_txt, nade_base = NADE_CHAT_STYLES.get(nade_code, ("Grenade!", QColor(220, 224, 230)))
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
            painter.setBrush(QColor(dot_col.red(), dot_col.green(), dot_col.blue(), a255))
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

        self._draw_calib_chrome(
            painter,
            s,
            title_rect=QRectF(6.0, 2.0, 110.0, 14.0),
            title_align=Qt.AlignLeft | Qt.AlignTop,
        )


class _DarkCheckBox(QCheckBox):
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
        w = 16 + (6 + tw if tw else 0) + 4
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
            fill = QColor("#284a6e") if pressed else (QColor("#3a699b") if hovered else QColor("#335d8a"))
            border = QColor("#8cc4ff") if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
        else:
            fill = QColor("#121519") if pressed else (QColor("#1b2027") if hovered else QColor("#16191e"))
            border = QColor("#8cc4ff") if focused else (QColor("#6994c2") if hovered else QColor("#4a5363"))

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
            p.setPen(QColor("#dcdfe4") if enabled else QColor("#616975"))
            p.drawText(
                QRectF(bx + box_sz + 7.0, 0.0, max(0.0, self.width() - (bx + box_sz + 8.0)), float(self.height())),
                Qt.AlignLeft | Qt.AlignVCenter,
                txt,
            )


class _ToggleSwitch(QCheckBox):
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
            t_fill = QColor("#284a6e") if pressed else (QColor("#3a699b") if hovered else QColor("#335d8a"))
            t_border = QColor("#8cc4ff") if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
            knob_col = QColor("#f4f7fb")
        else:
            t_fill = QColor("#121519") if pressed else (QColor("#1a1f26") if hovered else QColor("#14171c"))
            t_border = QColor("#8cc4ff") if focused else (QColor("#6994c2") if hovered else QColor("#454e5e"))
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
            p.setPen(QColor("#e6ebf2") if (enabled and checked) else (QColor("#dcdfe4") if enabled else QColor("#616975")))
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


def _install_unfocused_wheel_guard(widget: QWidget):
    global _unfocused_wheel_filter
    if _unfocused_wheel_filter is None:
        _unfocused_wheel_filter = _IgnoreUnfocusedWheelFilter(QApplication.instance())
    widget.setFocusPolicy(Qt.StrongFocus)
    widget.installEventFilter(_unfocused_wheel_filter)


def _configure_slider_page_step(sld: QSlider):
    span = max(1, sld.maximum() - sld.minimum())
    sld.setPageStep(1 if span <= 25 else max(1, span // 10))


class _StyledComboBox(QComboBox):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        _install_unfocused_wheel_guard(self)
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


def _make_settings_card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setProperty("class", "card")
    cl = QVBoxLayout(card)
    cl.setContentsMargins(10, 7, 10, 7)
    cl.setSpacing(5)
    if title:
        tl = QLabel(title)
        tl.setProperty("class", "cardTitle")
        cl.addWidget(tl)
    return card, cl


class RadarSettingsWindow(QWidget):
    def __init__(self, overlay: "TruePovOverlay"):
        super().__init__()
        self.overlay = overlay
        self._positioned_once = False
        self._drag_origin = None
        self._last_conn_sig: tuple | None = None
        self.setObjectName("settingsRoot")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setStyleSheet(
            """
            QWidget#settingsRoot {
                background-color: #15171a;
                border: 1px solid #2c313a;
            }
            QFrame#headerBar {
                background-color: #1a1e24;
                border: none;
                border-bottom: 1px solid #262c35;
            }
            QFrame#footerBar {
                background-color: #1a1e24;
                border: none;
                border-top: 1px solid #262c35;
            }
            QFrame[class="card"] {
                background-color: #1b1f25;
                border: 1px solid #272d37;
                border-radius: 6px;
            }
            QFrame[class="tabBar"] {
                background-color: #111317;
                border: 1px solid #252a33;
                border-radius: 6px;
            }
            QLabel, QCheckBox {
                background: transparent;
                color: #dcdfe4;
                font-family: "Segoe UI", sans-serif;
                font-size: 12px;
            }
            QLabel:disabled, QCheckBox:disabled { color: #616975; }
            QLabel[class="paneHdr"] {
                font-size: 10px;
                font-weight: 700;
                color: #7d8797;
                letter-spacing: 0.5px;
            }
            QLabel[class="cardTitle"] {
                font-size: 11px;
                font-weight: 600;
                color: #9aa4b2;
            }
            QLabel[class="hint"] {
                font-size: 10.5px;
                color: #788291;
            }
            QLabel[class="valLbl"] {
                font-size: 11px;
                color: #b8c2d0;
                font-weight: 600;
            }
            QSlider::groove:horizontal { height: 4px; background: #2a2e35; border-radius: 2px; }
            QSlider::sub-page:horizontal { height: 4px; background: #3b6998; border-radius: 2px; }
            QSlider::handle:horizontal { width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: #d4dbe4; }
            QSlider::handle:horizontal:hover { background: #ffffff; border: 1px solid #6ba6e0; }
            QSlider::handle:horizontal:pressed { background: #9bc4ee; }
            QSlider::handle:horizontal:disabled { background: #4a505b; }
            QSlider::sub-page:horizontal:disabled { background: #262b33; }
            QSlider:focus { border: none; outline: none; }
            QSlider::handle:horizontal:focus { border: 1px solid #8cc4ff; background: #eaf2fb; }
            QPushButton {
                background: #1f2329; border: 1px solid #303640; border-radius: 4px;
                padding: 4px 10px; font-family: "Segoe UI", sans-serif; font-size: 12px; font-weight: 500; color: #dcdfe4;
            }
            QPushButton:hover { background: #282d35; border-color: #487bb0; }
            QPushButton:pressed { background: #16191e; border-color: #699dd1; }
            QPushButton:focus { border-color: #8cc4ff; }
            QPushButton:disabled { background: #181b20; color: #5b626e; border-color: #252932; }
            QPushButton#headerCloseBtn {
                background: transparent; border: none; border-radius: 4px;
                color: #8c96a6; font-size: 14px; font-weight: 600; padding: 0px;
            }
            QPushButton#headerCloseBtn:hover { background: #3a2326; color: #f4d8da; }
            QPushButton#headerCloseBtn:pressed { background: #4d2c30; color: #ffffff; }
            QPushButton[class="primary"] {
                background: #335d8a; border: 1px solid #487bb0; border-radius: 4px;
                padding: 5px 12px; font-weight: 600; color: #f0f4f8;
            }
            QPushButton[class="primary"]:hover { background: #3d6da1; }
            QPushButton[class="primary"]:pressed { background: #284a6e; }
            QPushButton[class="primary"]:focus { border-color: #8cc4ff; }
            QPushButton[class="tabBtn"] {
                background: transparent; border: none; border-radius: 4px;
                padding: 4px 8px; font-size: 11.5px; font-weight: 600; color: #8c96a6;
            }
            QPushButton[class="tabBtn"]:hover { color: #dcdfe4; background: #1d2229; }
            QPushButton[class="tabBtn"]:pressed { background: #242b34; }
            QPushButton[class="tabBtn"]:focus { border: 1px solid #8cc4ff; }
            QPushButton[class="tabBtn"][active="true"] {
                background: #2c4f75; border: 1px solid #4372a3; color: #f4f7fb;
            }
            QPushButton[class="segBtn"] {
                background: #16191e; border: 1px solid #2b303a; border-radius: 4px;
                padding: 3px 8px; font-size: 11px; font-weight: 500; color: #9aa4b2;
            }
            QPushButton[class="segBtn"]:hover { background: #21262e; border-color: #487bb0; color: #e4e8ee; }
            QPushButton[class="segBtn"]:pressed { background: #121519; }
            QPushButton[class="segBtn"]:focus { border-color: #8cc4ff; }
            QPushButton[class="segBtn"][active="true"] {
                background: #335d8a; border: 1px solid #487bb0; color: #f4f7fb; font-weight: 600;
            }
            QPushButton[class="segBtn"]:disabled {
                background: #16191e; border-color: #22262e; color: #525965;
            }
            QPushButton[class="segBtn"][active="true"]:disabled {
                background: #203144; border-color: #2f4966; color: #70869e;
            }
            QPushButton[class="keybtn"] {
                background: #16191e; border: 1px solid #303640; color: #e4e8ee; font-weight: 600;
                padding: 3px 8px; min-width: 72px;
            }
            QPushButton[class="keybtn"]:hover { background: #252b34; border-color: #487bb0; }
            QPushButton[class="keybtn"]:pressed { background: #121519; }
            QPushButton[class="keybtn"]:focus { border-color: #8cc4ff; }
            QPushButton[class="keybtn"][capturing="true"] {
                background: #223850; border: 1px solid #6aa8e8; color: #ffffff;
            }
            QCheckBox { spacing: 6px; }
            QComboBox {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 12px;
                padding: 3px 22px 3px 8px; min-height: 18px;
            }
            QComboBox:hover, QComboBox:focus { border-color: #487bb0; }
            QComboBox:disabled { background: #16181c; color: #636b78; border-color: #232730; }
            QScrollArea#settingsBodyScroll { background: transparent; border: none; }
            QComboBox::drop-down { border: none; width: 18px; }
            QComboBox QAbstractItemView {
                background: #1a1d22; border: 1px solid #303640; color: #dcdfe4;
                selection-background-color: #335d8a; selection-color: #f0f4f8; outline: 0;
            }
            QSpinBox {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 12px;
                padding: 2px 6px; min-height: 18px;
                selection-background-color: #335d8a; selection-color: #f0f4f8;
            }
            QSpinBox:hover, QSpinBox:focus { border-color: #487bb0; }
            QSpinBox:disabled { background: #16181c; color: #636b78; border-color: #232730; }
            QSpinBox::up-button, QSpinBox::down-button {
                subcontrol-origin: border; width: 0px; height: 0px; border: none;
            }
            """
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header_bar = QFrame()
        self._header_bar = header_bar
        header_bar.setObjectName("headerBar")
        header_bar.setFixedHeight(34)
        header_bar.setCursor(Qt.SizeAllCursor)
        hdr_l = QHBoxLayout(header_bar)
        hdr_l.setContentsMargins(14, 0, 14, 0)
        hdr_l.setSpacing(8)
        title_lbl = QLabel("TruePOV")
        title_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #eef2f7;")
        sub_lbl = QLabel("Overlay & Demo Control")
        sub_lbl.setStyleSheet("font-size: 11px; color: #7f8a9a;")

        status_pill = QFrame()
        status_pill.setStyleSheet(
            "QFrame { background: #14171c; border: 1px solid #262c35; border-radius: 4px; }"
        )
        sp_l = QHBoxLayout(status_pill)
        sp_l.setContentsMargins(7, 2, 8, 2)
        sp_l.setSpacing(5)
        self.status_dot = QLabel()
        self.status_dot.setFixedSize(8, 8)
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #9aa4b2;")
        sp_l.addWidget(self.status_dot)
        sp_l.addWidget(self.status_lbl)

        hint_pill = QLabel("Drag HUDs on screen · Scroll to resize")
        hint_pill.setStyleSheet(
            "background: #14171c; border: 1px solid #262c35; border-radius: 4px; "
            "padding: 2px 8px; color: #8c96a6; font-size: 10.5px;"
        )
        self._btn_header_close = QPushButton("×")
        self._btn_header_close.setObjectName("headerCloseBtn")
        self._btn_header_close.setFixedSize(22, 22)
        self._btn_header_close.setCursor(Qt.PointingHandCursor)
        self._btn_header_close.setToolTip("Close settings")
        self._btn_header_close.clicked.connect(self.overlay._toggle_calib_mode)
        hdr_l.addWidget(title_lbl)
        hdr_l.addWidget(sub_lbl)
        hdr_l.addWidget(status_pill)
        hdr_l.addStretch(1)
        hdr_l.addWidget(hint_pill)
        hdr_l.addWidget(self._btn_header_close)
        outer.addWidget(header_bar)

        body_wrap = QWidget()
        self._body_wrap = body_wrap
        panes = QHBoxLayout(body_wrap)
        panes.setContentsMargins(12, 8, 12, 8)
        panes.setSpacing(10)
        self._body_scroll = QScrollArea()
        self._body_scroll.setObjectName("settingsBodyScroll")
        self._body_scroll.setWidgetResizable(True)
        self._body_scroll.setFrameShape(QFrame.NoFrame)
        self._body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._body_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._body_scroll.setWidget(body_wrap)
        outer.addWidget(self._body_scroll, 1)

        left_pane = QWidget()
        left_pane.setFixedWidth(326)
        left_l = QVBoxLayout(left_pane)
        left_l.setContentsMargins(0, 0, 0, 0)
        left_l.setSpacing(7)
        panes.addWidget(left_pane)

        v_sep1 = QWidget()
        v_sep1.setFixedWidth(1)
        v_sep1.setStyleSheet("background-color: #262b34;")
        panes.addWidget(v_sep1)

        self.remote_panel = DemoRemotePanel(self.overlay, self)
        panes.addWidget(self.remote_panel)

        v_sep2 = QWidget()
        v_sep2.setFixedWidth(1)
        v_sep2.setStyleSheet("background-color: #262b34;")
        panes.addWidget(v_sep2)

        self.voice_panel = VoicePanel(self.overlay, self)
        panes.addWidget(self.voice_panel)

        make_card = _make_settings_card

        def add_slider(parent_l: QVBoxLayout, label: str, min_v: int, max_v: int, init_v: int, fmt, on_change):
            row = QHBoxLayout()
            row.setSpacing(6)
            lbl = QLabel(label)
            lbl.setFixedWidth(80)
            val_lbl = QLabel(fmt(init_v))
            val_lbl.setProperty("class", "valLbl")
            val_lbl.setFixedWidth(44)
            val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            sld = QSlider(Qt.Horizontal)
            sld.setRange(min_v, max_v)
            sld.setValue(init_v)
            sld.setCursor(Qt.PointingHandCursor)
            _configure_slider_page_step(sld)
            _install_unfocused_wheel_guard(sld)

            def _changed(v):
                val_lbl.setText(fmt(v))
                on_change(v)

            sld.valueChanged.connect(_changed)
            row.addWidget(lbl)
            row.addWidget(sld, 1)
            row.addWidget(val_lbl)
            parent_l.addLayout(row)
            return lbl, sld, val_lbl

        left_hdr = QLabel("OVERLAY SETTINGS")
        left_hdr.setProperty("class", "paneHdr")
        left_l.addWidget(left_hdr)

        tab_bar = QFrame()
        tab_bar.setProperty("class", "tabBar")
        tab_bar_l = QHBoxLayout(tab_bar)
        tab_bar_l.setContentsMargins(3, 3, 3, 3)
        tab_bar_l.setSpacing(3)
        self._left_tab_btns: list[QPushButton] = []
        self.left_stack = QStackedWidget()
        for idx, t_label in enumerate(("Radar", "POV HUD", "Hotkeys")):
            tb = QPushButton(t_label)
            tb.setProperty("class", "tabBtn")
            tb.setCursor(Qt.PointingHandCursor)
            tb.clicked.connect(lambda _=False, i=idx: self._set_left_tab(i))
            self._left_tab_btns.append(tb)
            tab_bar_l.addWidget(tb, 1)
        left_l.addWidget(tab_bar)
        left_l.addWidget(self.left_stack, 1)

        # --- Tab 0: Radar ---
        page_radar = QWidget()
        pr_l = QVBoxLayout(page_radar)
        pr_l.setContentsMargins(0, 0, 0, 0)
        pr_l.setSpacing(8)

        card_r_disp, crd_l = make_card("Display")
        r_top = QHBoxLayout()
        r_top.setSpacing(6)
        self.chk_radar = _ToggleSwitch("Enable Radar")
        self.chk_radar.setToolTip("Show TruePOV radar overlay (when unchecked, restores CS2's default radar).")
        self.mode_btn = QPushButton()
        self.mode_btn.setCursor(Qt.PointingHandCursor)
        self.mode_btn.clicked.connect(self._toggle_mode)
        r_top.addWidget(self.chk_radar, 1)
        r_top.addWidget(self.mode_btn)
        crd_l.addLayout(r_top)

        theme_row = QHBoxLayout()
        theme_row.setSpacing(6)
        self.lbl_hud_color = QLabel("HUD Color")
        self.lbl_hud_color.setFixedWidth(74)
        self.cmb_hud_color = _StyledComboBox()
        for cid, label, col in HUD_COLOR_PRESETS:
            self.cmb_hud_color.addItem(_make_hud_swatch_icon(cid, col), label, cid)
        self.cmb_hud_color.currentIndexChanged.connect(self._on_hud_color_changed)
        theme_row.addWidget(self.lbl_hud_color)
        theme_row.addWidget(self.cmb_hud_color, 1)
        crd_l.addLayout(theme_row)

        self.lbl_sync_name, self.sld_sync, self.lbl_sync_val = add_slider(
            crd_l,
            "Tick Sync",
            SYNC_OFFSET_TICKS_MIN,
            SYNC_OFFSET_TICKS_MAX,
            int(self.overlay.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT)),
            lambda v: f"+{v}t" if v > 0 else f"{v}t",
            self._on_sync_offset,
        )
        sync_tip = "Shift all overlay drawing forward (+) or backward (-) in ticks."
        self.lbl_sync_name.setToolTip(sync_tip)
        self.sld_sync.setToolTip(sync_tip)

        tv_row = QHBoxLayout()
        tv_row.setSpacing(6)
        self.chk_trueview_sync = _ToggleSwitch("Auto TrueView Sync")
        tv_tip = "Automatically syncs the overlay with the TrueView offset."
        self.chk_trueview_sync.setToolTip(tv_tip)
        self.lbl_trueview_val = QLabel("")
        self.lbl_trueview_val.setProperty("class", "valLbl")
        self.lbl_trueview_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_trueview_val.setToolTip(tv_tip)
        tv_row.addWidget(self.chk_trueview_sync, 1)
        tv_row.addWidget(self.lbl_trueview_val)
        crd_l.addLayout(tv_row)
        pr_l.addWidget(card_r_disp)

        card_r_opts, cro_l = make_card("Map Options")
        self.chk_rotate = _DarkCheckBox("Rotate")
        self.chk_centered = _DarkCheckBox("Always Centered")
        self.chk_square = _DarkCheckBox("Square")
        self.chk_stretch = _DarkCheckBox("4:3 Stretch")
        self.chk_utility = _DarkCheckBox("Smokes / Fire")
        self.chk_elev_arrows = _DarkCheckBox("Elevation Arrows")
        self.chk_elev_arrows.setToolTip("Show up/down triangle markers on players above or below your elevation.")
        r_grid = QGridLayout()
        r_grid.setContentsMargins(0, 0, 0, 0)
        r_grid.setHorizontalSpacing(10)
        r_grid.setVerticalSpacing(6)
        r_grid.addWidget(self.chk_rotate, 0, 0)
        r_grid.addWidget(self.chk_centered, 0, 1)
        r_grid.addWidget(self.chk_square, 1, 0)
        r_grid.addWidget(self.chk_stretch, 1, 1)
        r_grid.addWidget(self.chk_utility, 2, 0)
        r_grid.addWidget(self.chk_elev_arrows, 2, 1)
        cro_l.addLayout(r_grid)
        pr_l.addWidget(card_r_opts)

        for chk, key in (
            (self.chk_radar, "radar_enabled"),
            (self.chk_trueview_sync, "trueview_sync"),
            (self.chk_rotate, "rotate"),
            (self.chk_centered, "always_centered"),
            (self.chk_square, "square"),
            (self.chk_stretch, "stretch_43"),
            (self.chk_utility, "radar_utility"),
            (self.chk_elev_arrows, "radar_elev_arrows"),
        ):
            chk.setChecked(bool(self.overlay.cfg[key]))
            chk.toggled.connect(lambda val, k=key: self._on_toggle(k, bool(val)))

        card_r_dim, crdim_l = make_card("Size & Opacity")
        self.lbl_size_name, self.sld_size, self.lbl_size_val = add_slider(
            crdim_l,
            "Size",
            160,
            720,
            self.overlay.radar_size(),
            lambda v: f"{v}px",
            self._on_size_slider,
        )
        self.lbl_zoom_name, self.sld_zoom, self.lbl_zoom_val = add_slider(
            crdim_l,
            "Zoom",
            25,
            100,
            int(round(self.overlay.cfg["radar_scale"] * 100)),
            lambda v: f"{v / 100:.2f}",
            lambda v: self._set_cfg("radar_scale", round(v / 100.0, 2)),
        )
        self.lbl_icons_name, self.sld_icons, self.lbl_icons_val = add_slider(
            crdim_l,
            "Icons",
            40,
            140,
            int(round(self.overlay.cfg["icon_scale"] * 100)),
            lambda v: f"{v / 100:.2f}",
            lambda v: self._set_cfg("icon_scale", round(v / 100.0, 2)),
        )
        self.lbl_opacity_name, self.sld_opacity, self.lbl_opacity_val = add_slider(
            crdim_l,
            "Opacity",
            10,
            95,
            int(round(self.overlay.cfg["bg_alpha"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._set_cfg("bg_alpha", round(v / 100.0, 2)),
        )
        pr_l.addWidget(card_r_dim)
        pr_l.addStretch(1)
        self.left_stack.addWidget(page_radar)

        # --- Tab 1: POV HUD ---
        page_hud = QWidget()
        ph_l = QVBoxLayout(page_hud)
        ph_l.setContentsMargins(0, 0, 0, 0)
        ph_l.setSpacing(7)

        card_h_glob, chg_l = make_card()
        _, self.sld_hud_alpha, self.lbl_hud_alpha_val = add_slider(
            chg_l,
            "HUD Opacity",
            15,
            95,
            int(round(self.overlay.cfg["hud_alpha"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._set_hud_cfg("hud_alpha", round(v / 100.0, 2)),
        )
        ph_l.addWidget(card_h_glob)

        card_h_keys, self.keys_card_layout = make_card()
        self.chk_keys = _ToggleSwitch("Keystrokes")
        self.keys_card_layout.addWidget(self.chk_keys)
        ks_style_row = QHBoxLayout()
        ks_style_row.setSpacing(6)
        self.lbl_keys_style_name = QLabel("Layout")
        self.lbl_keys_style_name.setFixedWidth(74)
        self.cmb_keys_style = _StyledComboBox()
        for ks_key, ks_label in KEYSTROKE_STYLES:
            self.cmb_keys_style.addItem(ks_label, ks_key)
        self.cmb_keys_style.currentIndexChanged.connect(self._on_keys_style_changed)
        ks_style_row.addWidget(self.lbl_keys_style_name)
        ks_style_row.addWidget(self.cmb_keys_style, 1)
        self.keys_card_layout.addLayout(ks_style_row)
        self.lbl_keys_scale_name, self.sld_keys_scale, self.lbl_keys_scale_val = add_slider(
            self.keys_card_layout,
            "Scale",
            50,
            180,
            int(round(self.overlay.cfg["keys_scale"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._on_hud_scale("keys_scale", v),
        )
        ph_l.addWidget(card_h_keys)

        card_h_strafe, chs_l = make_card()
        st_hdr = QHBoxLayout()
        st_hdr.setSpacing(6)
        self.chk_strafe = _ToggleSwitch("Velocity / Strafe")
        st_hdr.addWidget(self.chk_strafe, 1)
        self._strafe_style_btns: dict[str, QPushButton] = {}
        for st_key, st_label in (("gauge", "Gauge"), ("graph", "Graph")):
            sb = QPushButton(st_label)
            sb.setProperty("class", "segBtn")
            sb.setFixedWidth(56)
            sb.setCursor(Qt.PointingHandCursor)
            sb.clicked.connect(lambda _=False, sk=st_key: self._on_strafe_style_changed(sk))
            self._strafe_style_btns[st_key] = sb
            st_hdr.addWidget(sb)
        chs_l.addLayout(st_hdr)

        self.lbl_strafe_scale_name, self.sld_strafe_scale, self.lbl_strafe_scale_val = add_slider(
            chs_l,
            "Scale",
            50,
            180,
            int(round(self.overlay.cfg["strafe_scale"] * 100)),
            lambda v: f"{v}%",
            lambda v: self._on_hud_scale("strafe_scale", v),
        )
        sw_init = int(self.overlay.cfg.get("strafe_width", STRAFE_WIDTH_DEFAULT))
        sw_row = QHBoxLayout()
        sw_row.setSpacing(6)
        self.lbl_sw = QLabel("Width")
        self.lbl_sw.setFixedWidth(80)
        self.sld_strafe_width = QSlider(Qt.Horizontal)
        self.sld_strafe_width.setRange(STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX)
        self.sld_strafe_width.setValue(sw_init)
        self.sld_strafe_width.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_strafe_width)
        _install_unfocused_wheel_guard(self.sld_strafe_width)
        self.spn_strafe_width = QSpinBox()
        self.spn_strafe_width.setRange(STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX)
        self.spn_strafe_width.setSuffix("px")
        self.spn_strafe_width.setButtonSymbols(QSpinBox.NoButtons)
        self.spn_strafe_width.setAlignment(Qt.AlignRight)
        self.spn_strafe_width.setFixedWidth(44)
        self.spn_strafe_width.setValue(sw_init)
        _install_unfocused_wheel_guard(self.spn_strafe_width)
        self.sld_strafe_width.valueChanged.connect(self._on_strafe_width)
        self.spn_strafe_width.valueChanged.connect(self._on_strafe_width)
        sw_row.addWidget(self.lbl_sw)
        sw_row.addWidget(self.sld_strafe_width, 1)
        sw_row.addWidget(self.spn_strafe_width)
        chs_l.addLayout(sw_row)

        self.lbl_strafe_time_name, self.sld_strafe_time, self.lbl_strafe_time_val = add_slider(
            chs_l,
            "Time Window",
            int(round(STRAFE_TIME_MIN * 10)),
            int(round(STRAFE_TIME_MAX * 10)),
            int(round(self.overlay.cfg["strafe_window_sec"] * 10)),
            lambda v: f"{v / 10:.1f}s",
            lambda v: self._set_hud_cfg("strafe_window_sec", round(v / 10.0, 1)),
        )
        ph_l.addWidget(card_h_strafe)

        card_h_alerts, cha_l = make_card("Alerts & Radio")
        self.chk_flash = _DarkCheckBox("Utility Hit")
        self.chk_flash.setToolTip("Show enemy Flash, HE Grenade, and Molotov/Incendiary hits.")
        self.chk_next_round = _DarkCheckBox("Next Round")
        self.chk_next_round.setToolTip("Show countdown banner before auto-skipping to the next round.")
        self.chk_nade_chat = _DarkCheckBox("Utility Chat")
        self.chk_nade_chat.setToolTip("Simulate CS2 team radio chat (Smoke, Flash, HE, Molotov, Decoy, Planting, Defusing).")
        a_grid = QGridLayout()
        a_grid.setContentsMargins(0, 0, 0, 0)
        a_grid.setHorizontalSpacing(10)
        a_grid.setVerticalSpacing(6)
        a_grid.addWidget(self.chk_flash, 0, 0)
        a_grid.addWidget(self.chk_next_round, 0, 1)
        a_grid.addWidget(self.chk_nade_chat, 1, 0)
        cha_l.addLayout(a_grid)
        ph_l.addWidget(card_h_alerts)
        ph_l.addStretch(1)
        self.left_stack.addWidget(page_hud)

        for chk, key in (
            (self.chk_keys, "keys_enabled"),
            (self.chk_strafe, "strafe_enabled"),
            (self.chk_flash, "flash_enabled"),
            (self.chk_next_round, "next_round_enabled"),
            (self.chk_nade_chat, "nade_chat_enabled"),
        ):
            chk.setChecked(bool(self.overlay.cfg[key]))
            chk.toggled.connect(lambda val, k=key: self._on_toggle(k, bool(val)))

        # --- Tab 2: Hotkeys ---
        page_keys = QWidget()
        pk_l = QVBoxLayout(page_keys)
        pk_l.setContentsMargins(0, 0, 0, 0)
        pk_l.setSpacing(8)

        card_hk, chk_l = make_card("Global Shortcuts")
        self.btn_key_enemies = _HotkeyButton(self, "key_enemies")
        self.btn_key_settings = _HotkeyButton(self, "key_settings")
        for title_txt, desc_txt, key_btn in (
            ("Toggle Enemies", "Show / hide unspotted enemies", self.btn_key_enemies),
            ("Settings / Save", "Open or save & lock overlays", self.btn_key_settings),
        ):
            k_row = QHBoxLayout()
            k_row.setSpacing(8)
            info_col = QVBoxLayout()
            info_col.setSpacing(1)
            lbl_t = QLabel(title_txt)
            lbl_t.setStyleSheet("font-weight: 600;")
            lbl_d = QLabel(desc_txt)
            lbl_d.setProperty("class", "hint")
            info_col.addWidget(lbl_t)
            info_col.addWidget(lbl_d)
            k_row.addLayout(info_col, 1)
            k_row.addWidget(key_btn)
            chk_l.addLayout(k_row)
        self.lbl_hotkey_status = QLabel("")
        self.lbl_hotkey_status.setProperty("class", "hint")
        self.lbl_hotkey_status.setWordWrap(True)
        chk_l.addWidget(self.lbl_hotkey_status)
        pk_l.addWidget(card_hk)

        card_cal, ccal_l = make_card("On-Screen Calibration")
        for action_txt, detail_txt in (
            ("Drag overlay", "Move position"),
            ("Corner grip / Wheel", "Resize scale"),
            ("Velocity side edges", "Adjust width"),
        ):
            c_row = QHBoxLayout()
            c_row.setSpacing(6)
            l_act = QLabel(action_txt)
            l_act.setStyleSheet("color: #c8d0dc;")
            l_det = QLabel(detail_txt)
            l_det.setProperty("class", "hint")
            l_det.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            c_row.addWidget(l_act)
            c_row.addStretch(1)
            c_row.addWidget(l_det)
            ccal_l.addLayout(c_row)
        pk_l.addWidget(card_cal)

        self._reset_armed: bool = False
        self._reset_arm_timer = QTimer(self)
        self._reset_arm_timer.setSingleShot(True)
        self._reset_arm_timer.timeout.connect(self._disarm_reset_layout)

        self.btn_reset_layout = QPushButton("Reset HUD Layout")
        self.btn_reset_layout.setCursor(Qt.PointingHandCursor)
        self.btn_reset_layout.setToolTip("Restore all overlay positions, scales, and widths to default.")
        self._disarm_reset_layout()
        self.btn_reset_layout.clicked.connect(self._on_reset_layout)
        pk_l.addWidget(self.btn_reset_layout)

        card_web_overlay, cweb_l = make_card("Browser Source")
        web_overlay_url = self.overlay.web_overlay_server.url if self.overlay.web_overlay_server is not None else WEB_OVERLAY_URL
        web_overlay_row = QHBoxLayout()
        web_overlay_row.setSpacing(6)
        self.lbl_web_overlay_url = QLabel(web_overlay_url)
        self.lbl_web_overlay_url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_web_overlay_url.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 11px; color: #b8d2ef;"
        )
        self.btn_copy_web_overlay_url = QPushButton("Copy URL")
        self.btn_copy_web_overlay_url.setCursor(Qt.PointingHandCursor)
        self.btn_copy_web_overlay_url.setFixedWidth(74)
        self.btn_copy_web_overlay_url.clicked.connect(self._on_copy_web_overlay_url)
        web_overlay_row.addWidget(self.lbl_web_overlay_url, 1)
        web_overlay_row.addWidget(self.btn_copy_web_overlay_url)
        cweb_l.addLayout(web_overlay_row)
        self.lbl_web_overlay_status = QLabel("")
        self.lbl_web_overlay_status.setProperty("class", "hint")
        cweb_l.addWidget(self.lbl_web_overlay_status)
        pk_l.addWidget(card_web_overlay)
        pk_l.addStretch(1)
        self.left_stack.addWidget(page_keys)

        self._copy_url_timer = QTimer(self)
        self._copy_url_timer.setSingleShot(True)
        self._copy_url_timer.setInterval(1500)
        self._copy_url_timer.timeout.connect(lambda: self.btn_copy_web_overlay_url.setText("Copy URL"))

        self._quit_armed: bool = False
        self._quit_arm_timer = QTimer(self)
        self._quit_arm_timer.setSingleShot(True)
        self._quit_arm_timer.timeout.connect(self._disarm_quit_btn)

        footer_bar = QFrame()
        self._footer_bar = footer_bar
        footer_bar.setObjectName("footerBar")
        footer_l = QHBoxLayout(footer_bar)
        footer_l.setContentsMargins(12, 8, 12, 8)
        footer_l.setSpacing(8)
        self.done_btn = QPushButton()
        self.done_btn.setProperty("class", "primary")
        self.done_btn.setCursor(Qt.PointingHandCursor)
        self.done_btn.clicked.connect(self.overlay._toggle_calib_mode)
        footer_l.addWidget(self.done_btn, 1)

        self.quit_btn = QPushButton("Quit Overlay")
        self.quit_btn.setMinimumWidth(92)
        self.quit_btn.setCursor(Qt.PointingHandCursor)
        self.quit_btn.setToolTip("Quit TruePOV overlay")
        self._disarm_quit_btn()
        self.quit_btn.clicked.connect(self._on_quit_clicked)
        footer_l.addWidget(self.quit_btn)
        outer.addWidget(footer_bar)

        self._set_left_tab(0)
        self.refresh_labels()
        self.refresh_connection_status()
        self._sync_window_size()

    def _set_left_tab(self, idx: int):
        idx = max(0, min(len(self._left_tab_btns) - 1, idx))
        if idx != 2 and getattr(self, "_reset_armed", False):
            self._disarm_reset_layout()
        self.left_stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._left_tab_btns):
            btn.setProperty("active", "true" if i == idx else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _toggle_mode(self):
        self.overlay.pov_mode = not self.overlay.pov_mode
        self.refresh_labels()
        self.overlay.update()

    def refresh_labels(self):
        k_enemies = str(self.overlay.cfg.get("key_enemies", "F7"))
        k_settings = str(self.overlay.cfg.get("key_settings", "F8"))
        k_disp = k_enemies if len(k_enemies) <= 10 else f"{k_enemies[:9]}…"
        self.mode_btn.setToolTip(f"Toggle unspotted enemies on radar ({k_enemies}).")
        if self.overlay.pov_mode:
            self.mode_btn.setText(f"Enemies: OFF ({k_disp})")
            self.mode_btn.setStyleSheet(
                "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; font-weight: 500; padding: 3px 9px; font-size: 11.5px; }"
                "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
                "QPushButton:disabled { background: #16181c; color: #5b626e; border-color: #232730; }"
            )
        else:
            self.mode_btn.setText(f"Enemies: ON ({k_disp})")
            self.mode_btn.setStyleSheet(
                "QPushButton { background: #335d8a; border: 1px solid #487bb0; color: #f0f4f8; font-weight: 600; padding: 3px 9px; font-size: 11.5px; }"
                "QPushButton:hover { background: #3d6da1; }"
                "QPushButton:disabled { background: #16181c; color: #5b626e; border-color: #232730; }"
            )
        self.done_btn.setText(f"Done ({k_settings})")
        if not self.btn_key_enemies._capturing:
            self.btn_key_enemies.setText(k_enemies)
        if not self.btn_key_settings._capturing:
            self.btn_key_settings.setText(k_settings)

        for chk, key in (
            (self.chk_radar, "radar_enabled"),
            (self.chk_trueview_sync, "trueview_sync"),
            (self.chk_rotate, "rotate"),
            (self.chk_centered, "always_centered"),
            (self.chk_square, "square"),
            (self.chk_stretch, "stretch_43"),
            (self.chk_utility, "radar_utility"),
            (self.chk_elev_arrows, "radar_elev_arrows"),
            (self.chk_keys, "keys_enabled"),
            (self.chk_strafe, "strafe_enabled"),
            (self.chk_flash, "flash_enabled"),
            (self.chk_next_round, "next_round_enabled"),
            (self.chk_nade_chat, "nade_chat_enabled"),
        ):
            chk.blockSignals(True)
            chk.setChecked(bool(self.overlay.cfg.get(key, False)))
            chk.blockSignals(False)

        radar_on = bool(self.overlay.cfg.get("radar_enabled", True))
        for w in (
            self.mode_btn,
            self.chk_trueview_sync,
            self.lbl_trueview_val,
            self.lbl_hud_color,
            self.chk_square,
            self.chk_stretch,
            self.chk_utility,
            self.chk_elev_arrows,
            self.cmb_hud_color,
            self.lbl_size_name,
            self.sld_size,
            self.lbl_size_val,
            self.lbl_icons_name,
            self.sld_icons,
            self.lbl_icons_val,
            self.lbl_opacity_name,
            self.sld_opacity,
            self.lbl_opacity_val,
        ):
            w.setEnabled(radar_on)
        square_on = bool(self.overlay.cfg.get("square", False))
        for w in (
            self.chk_rotate,
            self.chk_centered,
            self.lbl_zoom_name,
            self.sld_zoom,
            self.lbl_zoom_val,
        ):
            w.setEnabled(radar_on and not square_on)

        keys_on = bool(self.overlay.cfg.get("keys_enabled", True))
        for w in (
            self.lbl_keys_style_name,
            self.cmb_keys_style,
            self.lbl_keys_scale_name,
            self.sld_keys_scale,
            self.lbl_keys_scale_val,
        ):
            w.setEnabled(keys_on)

        k_style = str(self.overlay.cfg.get("keys_style", KEYSTROKE_STYLE_DEFAULT))
        ks_idx = self.cmb_keys_style.findData(k_style)
        if ks_idx >= 0 and self.cmb_keys_style.currentIndex() != ks_idx:
            self.cmb_keys_style.blockSignals(True)
            self.cmb_keys_style.setCurrentIndex(ks_idx)
            self.cmb_keys_style.blockSignals(False)

        strafe_on = bool(self.overlay.cfg.get("strafe_enabled", True))
        for w in (
            self.lbl_strafe_scale_name,
            self.sld_strafe_scale,
            self.lbl_strafe_scale_val,
            self.lbl_sw,
            self.sld_strafe_width,
            self.spn_strafe_width,
            self.lbl_strafe_time_name,
            self.sld_strafe_time,
            self.lbl_strafe_time_val,
            *self._strafe_style_btns.values(),
        ):
            w.setEnabled(strafe_on)

        active_cid = self.overlay._active_hud_color_id()
        cmb_idx = self.cmb_hud_color.findData(active_cid)
        if cmb_idx >= 0:
            self.cmb_hud_color.blockSignals(True)
            self.cmb_hud_color.setCurrentIndex(cmb_idx)
            self.cmb_hud_color.blockSignals(False)

        h = self.overlay.radar_size()
        self.sld_size.blockSignals(True)
        self.sld_size.setValue(h)
        self.sld_size.blockSignals(False)
        self.lbl_size_val.setText(f"{h}px")

        z_val = max(25, min(100, int(round(float(self.overlay.cfg.get("radar_scale", 0.40)) * 100))))
        self.sld_zoom.blockSignals(True)
        self.sld_zoom.setValue(z_val)
        self.sld_zoom.blockSignals(False)
        self.lbl_zoom_val.setText(f"{z_val / 100:.2f}")

        ic_val = max(40, min(140, int(round(float(self.overlay.cfg.get("icon_scale", 1.00)) * 100))))
        self.sld_icons.blockSignals(True)
        self.sld_icons.setValue(ic_val)
        self.sld_icons.blockSignals(False)
        self.lbl_icons_val.setText(f"{ic_val / 100:.2f}")

        op_val = max(10, min(95, int(round(float(self.overlay.cfg.get("bg_alpha", 0.50)) * 100))))
        self.sld_opacity.blockSignals(True)
        self.sld_opacity.setValue(op_val)
        self.sld_opacity.blockSignals(False)
        self.lbl_opacity_val.setText(f"{op_val}%")

        ks_pct = max(50, min(180, int(round(float(self.overlay.cfg.get("keys_scale", 1.0)) * 100))))
        self.sld_keys_scale.blockSignals(True)
        self.sld_keys_scale.setValue(ks_pct)
        self.sld_keys_scale.blockSignals(False)
        self.lbl_keys_scale_val.setText(f"{ks_pct}%")

        ss_pct = max(50, min(180, int(round(float(self.overlay.cfg.get("strafe_scale", 1.0)) * 100))))
        self.sld_strafe_scale.blockSignals(True)
        self.sld_strafe_scale.setValue(ss_pct)
        self.sld_strafe_scale.blockSignals(False)
        self.lbl_strafe_scale_val.setText(f"{ss_pct}%")

        s_style = str(self.overlay.cfg.get("strafe_style", "gauge"))
        for st_key, btn in self._strafe_style_btns.items():
            btn.setProperty("active", "true" if st_key == s_style else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        sw_val = max(
            STRAFE_WIDTH_MIN,
            min(STRAFE_WIDTH_MAX, int(round(float(self.overlay.cfg.get("strafe_width", STRAFE_WIDTH_DEFAULT))))),
        )
        self.sld_strafe_width.blockSignals(True)
        self.sld_strafe_width.setValue(sw_val)
        self.sld_strafe_width.blockSignals(False)
        self.spn_strafe_width.blockSignals(True)
        self.spn_strafe_width.setValue(sw_val)
        self.spn_strafe_width.blockSignals(False)

        ha_pct = max(10, min(100, int(round(float(self.overlay.cfg.get("hud_alpha", 0.60)) * 100))))
        self.sld_hud_alpha.blockSignals(True)
        self.sld_hud_alpha.setValue(ha_pct)
        self.sld_hud_alpha.blockSignals(False)
        self.lbl_hud_alpha_val.setText(f"{ha_pct}%")

        st_ds = max(
            int(round(STRAFE_TIME_MIN * 10)),
            min(int(round(STRAFE_TIME_MAX * 10)), int(round(float(self.overlay.cfg.get("strafe_window_sec", STRAFE_TIME_DEFAULT)) * 10))),
        )
        self.sld_strafe_time.blockSignals(True)
        self.sld_strafe_time.setValue(st_ds)
        self.sld_strafe_time.blockSignals(False)
        self.lbl_strafe_time_val.setText(f"{st_ds / 10:.1f}s")

        so_val = max(
            SYNC_OFFSET_TICKS_MIN,
            min(SYNC_OFFSET_TICKS_MAX, int(round(float(self.overlay.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT))))),
        )
        self.sld_sync.blockSignals(True)
        self.sld_sync.setValue(so_val)
        self.sld_sync.blockSignals(False)
        self.lbl_sync_val.setText(f"+{so_val}t" if so_val > 0 else f"{so_val}t")
        self._refresh_trueview_label()

    def _refresh_trueview_label(self):
        if bool(self.overlay.cfg.get("trueview_sync", TRUEVIEW_SYNC_DEFAULT)):
            lead, ping, source = self.overlay._trueview_pov_lead_ticks()
            if self.overlay._is_preview:
                txt = "Auto"
            elif source == "live":
                txt = "0.0t (Live)" if lead <= 0.05 else f"+{lead:.1f}t (Live)"
            elif ping is not None:
                txt = f"~+{lead:.1f}t ({int(round(ping))}ms)"
            else:
                txt = f"~+{lead:.1f}t"
        else:
            txt = "Off"
        if txt != getattr(self, "_last_trueview_text", None):
            self._last_trueview_text = txt
            self.lbl_trueview_val.setText(txt)

    def set_hotkey_status(self, text: str, color: str = "#8c96a6"):
        if hasattr(self, "lbl_hotkey_status"):
            self.lbl_hotkey_status.setText(text)
            self.lbl_hotkey_status.setStyleSheet(f"font-size: 10.5px; color: {color};")

    def refresh_hotkey_status(self):
        reg_ok = getattr(self.overlay, "_hotkey_reg_ok", {})
        failed = []
        for cfg_key, label in (("key_enemies", "Toggle Enemies"), ("key_settings", "Settings / Save")):
            if reg_ok.get(cfg_key) is False:
                failed.append(f"{label} ({self.overlay.cfg.get(cfg_key, '')})")
        if failed:
            self.set_hotkey_status(f"Shortcut in use by another app: {', '.join(failed)}", "#e5a95c")
        else:
            self.set_hotkey_status("", "#8c96a6")

    def _on_toggle(self, key: str, val: bool):
        if key == "radar_enabled":
            self.overlay.set_radar_enabled(val)
            return
        self.overlay.cfg[key] = val
        self.overlay._save_cfg_debounced()
        if key == "trueview_sync":
            self.overlay._desktop_radar_sig = None
            self.overlay._refresh_hud_overlays(force=True)
            self.overlay.update()
            self.refresh_labels()
        elif key == "square":
            self.overlay.update()
            self.refresh_labels()
        elif key == "stretch_43":
            self.overlay._resize_by_height(self.overlay.radar_size())
            self.overlay.update()
        elif key == "keys_enabled":
            self.overlay.keystroke_overlay.sync_calib_mode(self.overlay.calib_mode)
            self.refresh_labels()
        elif key == "strafe_enabled":
            self.overlay.strafe_overlay.sync_calib_mode(self.overlay.calib_mode)
            self.overlay.keystroke_overlay.update()
            self.refresh_labels()
        elif key == "flash_enabled":
            self.overlay.flash_overlay.sync_calib_mode(self.overlay.calib_mode)
        elif key == "next_round_enabled":
            self.overlay.next_round_overlay.sync_calib_mode(self.overlay.calib_mode)
        elif key == "nade_chat_enabled":
            self.overlay.nade_chat_overlay.sync_calib_mode(self.overlay.calib_mode)
        else:
            self.overlay.update()

    def _on_hud_color_changed(self, idx: int):
        cid = self.cmb_hud_color.itemData(idx)
        if cid is not None:
            self.overlay.cfg["hud_color"] = int(cid)
            self.overlay._save_cfg_debounced()
            self.overlay.update()

    def _on_keys_style_changed(self, idx: int):
        style = self.cmb_keys_style.itemData(idx)
        if style in KEYSTROKE_STYLE_KEYS:
            self.overlay.cfg["keys_style"] = str(style)
            self.overlay._save_cfg_debounced()
            self.overlay.keystroke_overlay.apply_scale()
            self.overlay.keystroke_overlay.update()

    def _on_strafe_style_changed(self, style: str):
        if style in STRAFE_STYLES:
            self.overlay.cfg["strafe_style"] = str(style)
            self.overlay._save_cfg_debounced()
            self.overlay.strafe_overlay.apply_scale()
            self.overlay._refresh_hud_overlays()
            self.overlay.strafe_overlay.update()
            self.refresh_labels()

    def _set_cfg(self, key: str, val):
        self.overlay.cfg[key] = val
        self.overlay._save_cfg_debounced()
        self.overlay.update()

    def _on_hud_scale(self, key: str, pct: int):
        self.overlay.cfg[key] = round(pct / 100.0, 2)
        self.overlay._save_cfg_debounced()
        if key == "keys_scale":
            self.overlay.keystroke_overlay.apply_scale()
            self.overlay.keystroke_overlay.update()
        elif key == "strafe_scale":
            self.overlay.strafe_overlay.apply_scale()
            self.overlay.strafe_overlay.update()

    def _on_strafe_width(self, px: int):
        clamped = max(STRAFE_WIDTH_MIN, min(STRAFE_WIDTH_MAX, int(px)))
        self.overlay.cfg["strafe_width"] = clamped
        self.overlay._save_cfg_debounced()
        if self.sld_strafe_width.value() != clamped:
            self.sld_strafe_width.blockSignals(True)
            self.sld_strafe_width.setValue(clamped)
            self.sld_strafe_width.blockSignals(False)
        if self.spn_strafe_width.value() != clamped:
            self.spn_strafe_width.blockSignals(True)
            self.spn_strafe_width.setValue(clamped)
            self.spn_strafe_width.blockSignals(False)
        self.overlay.strafe_overlay.apply_scale()
        self.overlay.strafe_overlay.update()

    def _set_hud_cfg(self, key: str, val):
        self.overlay.cfg[key] = val
        self.overlay._save_cfg_debounced()
        self.overlay._refresh_hud_overlays()

    def _on_sync_offset(self, ticks: int):
        clamped = max(SYNC_OFFSET_TICKS_MIN, min(SYNC_OFFSET_TICKS_MAX, int(ticks)))
        self.overlay.cfg["sync_offset_ticks"] = clamped
        self.overlay._save_cfg_debounced()
        self.overlay._last_frame_floor = -1
        self.overlay._refresh_hud_overlays()
        self.overlay.update()

    def _disarm_reset_layout(self):
        self._reset_arm_timer.stop()
        self._reset_armed = False
        self.btn_reset_layout.setText("Reset HUD Layout")
        self.btn_reset_layout.setStyleSheet(
            "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; font-weight: 500; padding: 5px 10px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
        )

    def _on_reset_layout(self):
        if not self._reset_armed:
            self._reset_armed = True
            self.btn_reset_layout.setText("Click again to reset")
            self.btn_reset_layout.setStyleSheet(
                "QPushButton { background: #4a2226; border: 1px solid #8a3a42; color: #ffd6da; font-weight: 600; padding: 5px 10px; }"
                "QPushButton:hover { background: #5c292e; border-color: #a6464f; color: #ffffff; }"
            )
            self._reset_arm_timer.start(3000)
            return
        self._disarm_reset_layout()
        self.overlay.reset_hud_layout()
        self.btn_reset_layout.setText("Layout reset")
        self._reset_arm_timer.start(1500)

    def _disarm_quit_btn(self):
        self._quit_arm_timer.stop()
        self._quit_armed = False
        self.quit_btn.setText("Quit Overlay")
        self.quit_btn.setStyleSheet(
            "QPushButton { background: #1f2329; border: 1px solid #303640; color: #dcdfe4; font-weight: 500; padding: 5px 10px; }"
            "QPushButton:hover { background: #3a2326; border-color: #64383d; color: #f4d8da; }"
        )

    def _on_quit_clicked(self):
        if not self._quit_armed:
            self._quit_armed = True
            self.quit_btn.setText("Click again to quit")
            self.quit_btn.setStyleSheet(
                "QPushButton { background: #4a2226; border: 1px solid #8a3a42; color: #ffd6da; font-weight: 600; padding: 5px 10px; }"
                "QPushButton:hover { background: #5c292e; border-color: #a6464f; color: #ffffff; }"
            )
            self._quit_arm_timer.start(3000)
            return
        self._disarm_quit_btn()
        self.overlay.quit_overlay()

    def _on_copy_web_overlay_url(self):
        if self.overlay.web_overlay_server is None:
            return
        url = self.overlay.web_overlay_server.url
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(url)
        self.btn_copy_web_overlay_url.setText("Copied")
        self._copy_url_timer.start()

    def _on_size_slider(self, px: int):
        self.overlay._resize_by_height(px)
        _, _, _, ch = self.overlay._ref_rect()
        self.overlay.cfg["rel_size"] = self.overlay.radar_size() / max(1, ch)
        self.overlay._save_cfg_debounced()
        self.overlay.update()

    def refresh_connection_status(self):
        now = time.monotonic()
        with self.overlay.sync_state.lock:
            gsi_ok = self.overlay.sync_state.gsi_connected and (now - self.overlay.sync_state.gsi_last_ts < 5.0)
            nc_ok = self.overlay.sync_state.netcon_connected
        is_preview = bool(getattr(self.overlay, "_is_preview", False))
        map_name = str(self.overlay.overview.get("map_name", "") or "").strip()
        if map_name == "preview":
            map_name = ""
        if gsi_ok or nc_ok:
            state = "live"
            txt = f"CS2 Connected · {map_name}" if map_name else "CS2 Connected"
            dot_col = "#4cc38a"
            txt_col = "#b8e6cf"
        elif is_preview:
            state = "preview"
            txt = "Preview"
            dot_col = "#6d7785"
            txt_col = "#8c96a6"
        else:
            state = "demo"
            txt = f"Demo · {map_name}" if map_name else "Demo Loaded"
            dot_col = "#5e9ad6"
            txt_col = "#b8d2ef"
        sig = (state, txt)
        if sig != self._last_conn_sig:
            self._last_conn_sig = sig
            self.status_dot.setStyleSheet(f"background: {dot_col}; border-radius: 4px;")
            self.status_lbl.setText(txt)
            self.status_lbl.setStyleSheet(f"font-size: 10.5px; font-weight: 600; color: {txt_col};")

        web_srv = self.overlay.web_overlay_server
        self.btn_copy_web_overlay_url.setEnabled(web_srv is not None)
        if web_srv is None:
            web_txt = "Port unavailable"
            web_col = "#e5a95c"
        else:
            cnt = web_srv.client_count()
            if cnt > 0:
                web_txt = f"Connected ({cnt} client{'s' if cnt != 1 else ''})"
                web_col = "#4cc38a"
            else:
                web_txt = "Idle · Add as Browser Source"
                web_col = "#8c96a6"
        web_sig = (web_txt, web_col)
        if web_sig != getattr(self, "_last_web_overlay_sig", None):
            self._last_web_overlay_sig = web_sig
            self.lbl_web_overlay_status.setText(web_txt)
            self.lbl_web_overlay_status.setStyleSheet(f"font-size: 10.5px; color: {web_col};")

    def populate_players(self, players: list[dict]):
        self.remote_panel.populate_players(players)
        self.voice_panel.rebuild_voice_mixer(players)
        self.voice_panel.refresh_voice_ui()
        self.refresh_connection_status()

    def refresh_state(self):
        self.remote_panel.refresh_state()
        self.voice_panel.refresh_voice_ui()
        self.refresh_connection_status()
        self._refresh_trueview_label()

    def refresh_info(self):
        self.remote_panel.refresh_info()
        self.refresh_connection_status()
        self._refresh_trueview_label()

    def refresh_voice_ui(self):
        self.voice_panel.refresh_voice_ui()

    def _sync_window_size(self, screen: QRect | None = None):
        if self._body_wrap.layout() is not None:
            self._body_wrap.layout().activate()
        body_sh = self._body_wrap.sizeHint()
        hdr_h = self._header_bar.height() or self._header_bar.sizeHint().height()
        ftr_h = self._footer_bar.sizeHint().height()
        natural_w = max(962, body_sh.width() + 2)
        natural_h = body_sh.height() + hdr_h + ftr_h + 2
        if screen is None:
            screen = _screen_geom_for_rect(
                self.x(), self.y(), max(1, self.width()), max(1, self.height()), available=True
            )
        max_w = max(480, screen.width() - 16)
        max_h = max(360, screen.height() - 16)
        need_v = natural_h > max_h
        need_h = (natural_w + (14 if need_v else 0)) > max_w
        self._body_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if need_v else Qt.ScrollBarAlwaysOff)
        self._body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded if need_h else Qt.ScrollBarAlwaysOff)
        target_w = min(natural_w + (14 if need_v else 0), max_w)
        target_h = min(natural_h + (14 if need_h else 0), max_h)
        self.setFixedSize(target_w, target_h)

    def position_center(self):
        cs_rect = find_cs2_client_rect()
        if cs_rect:
            rx, ry, rw, rh, _ = cs_rect
        else:
            sg = _primary_screen_geom()
            rx, ry, rw, rh = sg.left(), sg.top(), sg.width(), sg.height()
        screen = _screen_geom_for_rect(rx, ry, rw, rh, available=True)
        self._sync_window_size(screen)
        x = rx + max(0, (rw - self.width()) // 2)
        y = ry + max(0, (rh - self.height()) // 2)
        x = max(screen.left(), min(x, screen.right() + 1 - self.width()))
        y = max(screen.top(), min(y, screen.bottom() + 1 - self.height()))
        self.move(x, y)
        self._positioned_once = True

    def mousePressEvent(self, event):
        pt = event.position().toPoint()
        in_header = self._header_bar.rect().contains(self._header_bar.mapFrom(self, pt))
        in_close = self._btn_header_close.rect().contains(self._btn_header_close.mapFrom(self, pt))
        if event.button() == Qt.LeftButton and in_header and not in_close:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        self._drag_origin = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_origin is not None and (event.buttons() & Qt.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_origin
            sg = _screen_geom_for_rect(target.x(), target.y(), self.width(), self.height(), available=True)
            tx = max(sg.left() - self.width() + 80, min(target.x(), sg.right() - 79))
            ty = max(sg.top(), min(target.y(), sg.bottom() - self._header_bar.height() + 1))
            self.move(tx, ty)
            event.accept()
            return
        if not (event.buttons() & Qt.LeftButton):
            self._drag_origin = None
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_origin = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if not (self.btn_key_enemies._capturing or self.btn_key_settings._capturing):
                self.overlay._toggle_calib_mode()
                event.accept()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.overlay.calib_mode and not getattr(self.overlay, "_quitting", False):
            self.overlay._toggle_calib_mode()
            event.ignore()
            return
        super().closeEvent(event)

    def hideEvent(self, event):
        self._drag_origin = None
        if hasattr(self, "btn_key_enemies") and self.btn_key_enemies._capturing:
            self.btn_key_enemies._end_capture()
        if hasattr(self, "btn_key_settings") and self.btn_key_settings._capturing:
            self.btn_key_settings._end_capture()
        if getattr(self, "_reset_armed", False):
            self._disarm_reset_layout()
        if getattr(self, "_quit_armed", False):
            self._disarm_quit_btn()
        super().hideEvent(event)


class DemoRemotePanel(QWidget):
    def __init__(self, overlay: "TruePovOverlay", parent: QWidget | None = None):
        super().__init__(parent)
        self.overlay = overlay
        self._last_info_text: str | None = None
        self._last_info_kind: str | None = None
        self._feedback_text = ""
        self._feedback_until = 0.0

        init_lead = _normalize_round_lead(
            self.overlay.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT)
        )
        self._round_lead_auto = init_lead == PLAYER_LOCK_ROUND_LEAD_AUTO
        self._last_manual_round_lead = (
            PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC if self._round_lead_auto else int(init_lead)
        )

        self.setObjectName("remoteRoot")
        self.setStyleSheet(
            """
            QWidget#remoteRoot QPushButton[class="navBtn"] {
                background: #16191e; border: 1px solid #2e343f; border-radius: 4px;
                padding: 5px 8px; color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 11.5px; font-weight: 600;
            }
            QWidget#remoteRoot QPushButton[class="navBtn"]:hover { background: #232832; border-color: #487bb0; color: #f2f6fb; }
            QWidget#remoteRoot QPushButton[class="navBtn"]:disabled { background: #16181c; color: #525965; border-color: #22262e; }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(7)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        hdr = QLabel("DEMO REMOTE")
        hdr.setProperty("class", "paneHdr")
        hdr_row.addWidget(hdr)
        hdr_row.addStretch(1)
        self.info_lbl = QLabel("")
        self.info_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.info_lbl.setMinimumHeight(18)
        hdr_row.addWidget(self.info_lbl)
        root.addLayout(hdr_row)

        # Card 1: Quick Transport + Round Start
        card_nav, cnav_l = _make_settings_card("Quick Transport")
        nav_grid = QGridLayout()
        nav_grid.setContentsMargins(0, 0, 0, 0)
        nav_grid.setHorizontalSpacing(6)
        nav_grid.setVerticalSpacing(5)

        self.btn_prev_round = QPushButton("◀ Prev Round")
        self.btn_prev_round.setProperty("class", "navBtn")
        self.btn_prev_round.setCursor(Qt.PointingHandCursor)
        self.btn_prev_round.clicked.connect(lambda: self._on_remote_round(-1))

        self.btn_next_round = QPushButton("Next Round ▶")
        self.btn_next_round.setProperty("class", "navBtn")
        self.btn_next_round.setCursor(Qt.PointingHandCursor)
        self.btn_next_round.clicked.connect(lambda: self._on_remote_round(1))

        self.btn_prev_kill = QPushButton("◀ Prev Kill")
        self.btn_prev_kill.setProperty("class", "navBtn")
        self.btn_prev_kill.setCursor(Qt.PointingHandCursor)
        self.btn_prev_kill.setToolTip("Jump to previous kill of locked player")
        self.btn_prev_kill.clicked.connect(lambda: self._on_remote_kill(-1))

        self.btn_next_kill = QPushButton("Next Kill ▶")
        self.btn_next_kill.setProperty("class", "navBtn")
        self.btn_next_kill.setCursor(Qt.PointingHandCursor)
        self.btn_next_kill.setToolTip("Jump to next kill of locked player")
        self.btn_next_kill.clicked.connect(lambda: self._on_remote_kill(1))

        nav_grid.addWidget(self.btn_prev_round, 0, 0)
        nav_grid.addWidget(self.btn_next_round, 0, 1)
        nav_grid.addWidget(self.btn_prev_kill, 1, 0)
        nav_grid.addWidget(self.btn_next_kill, 1, 1)
        cnav_l.addLayout(nav_grid)

        sep_nav = QWidget()
        sep_nav.setFixedHeight(1)
        sep_nav.setStyleSheet("background-color: #252b34;")
        cnav_l.addWidget(sep_nav)

        rl_top = QHBoxLayout()
        rl_top.setSpacing(6)
        lbl_round_lead = QLabel("Round Start")
        lbl_round_lead.setStyleSheet("color: #c8d0dc; font-size: 11.5px; font-weight: 600;")
        self.btn_round_lead_auto = QPushButton("Auto")
        self.btn_round_lead_auto.setProperty("class", "segBtn")
        self.btn_round_lead_auto.setFixedWidth(48)
        self.btn_round_lead_auto.setCursor(Qt.PointingHandCursor)
        self.btn_round_lead_auto.setToolTip(PLAYER_LOCK_ROUND_LEAD_AUTO_TOOLTIP)
        self.btn_round_lead_auto.clicked.connect(self._toggle_round_lead_auto)

        self.lbl_round_lead_val = QLabel("")
        self.lbl_round_lead_val.setProperty("class", "valLbl")
        self.lbl_round_lead_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        rl_top.addWidget(lbl_round_lead)
        rl_top.addWidget(self.btn_round_lead_auto)
        rl_top.addStretch(1)
        rl_top.addWidget(self.lbl_round_lead_val)
        cnav_l.addLayout(rl_top)

        self.sld_round_lead = QSlider(Qt.Horizontal)
        self.sld_round_lead.setRange(PLAYER_LOCK_ROUND_LEAD_MIN, PLAYER_LOCK_ROUND_LEAD_MAX)
        self.sld_round_lead.setValue(self._last_manual_round_lead)
        self.sld_round_lead.setCursor(Qt.PointingHandCursor)
        self.sld_round_lead.setToolTip("Seconds before freeze end to jump into each round. Toggle Auto off to adjust manually.")
        _configure_slider_page_step(self.sld_round_lead)
        _install_unfocused_wheel_guard(self.sld_round_lead)
        self.sld_round_lead.valueChanged.connect(self._on_round_lead_slider)
        cnav_l.addWidget(self.sld_round_lead)

        self.lbl_round_lead_hint = QLabel("")
        self.lbl_round_lead_hint.setProperty("class", "hint")
        cnav_l.addWidget(self.lbl_round_lead_hint)

        self.chk_halftime_skip = _DarkCheckBox("Skip Halftime")
        self.chk_halftime_skip.setToolTip(
            "Skip halftime breaks to the next half. Press any key or click the banner to cancel."
        )
        self.chk_halftime_skip.setChecked(bool(self.overlay.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT)))
        self.chk_halftime_skip.toggled.connect(self._on_player_lock_changed)
        cnav_l.addWidget(self.chk_halftime_skip)
        root.addWidget(card_nav)

        # Card 2: Player Lock & Auto-Skip Rules
        card_lock, clk_l = _make_settings_card("Player Lock")
        self.chk_player_lock = _ToggleSwitch("Enable Player Lock")
        self.chk_player_lock.setToolTip("Lock to selected player and skip to next round after death.")
        self.chk_player_lock.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_player_lock)

        lock_hint = QLabel("Lock camera to player & skip downtime")
        lock_hint.setProperty("class", "hint")
        clk_l.addWidget(lock_hint)

        self.cmb_lock_player = _StyledComboBox()
        self.cmb_lock_player.currentIndexChanged.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.cmb_lock_player)

        sep_rules = QWidget()
        sep_rules.setFixedHeight(1)
        sep_rules.setStyleSheet("background-color: #252b34;")
        clk_l.addWidget(sep_rules)

        death_delay_row = QHBoxLayout()
        death_delay_row.setSpacing(6)
        self.lbl_lock_delay = QLabel("Death Wait")
        self.lbl_lock_delay.setFixedWidth(68)
        init_delay = max(
            PLAYER_LOCK_DEATH_DELAY_MIN,
            min(
                PLAYER_LOCK_DEATH_DELAY_MAX,
                int(self.overlay.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)),
            ),
        )
        self.sld_lock_delay = QSlider(Qt.Horizontal)
        self.sld_lock_delay.setRange(PLAYER_LOCK_DEATH_DELAY_MIN, PLAYER_LOCK_DEATH_DELAY_MAX)
        self.sld_lock_delay.setValue(init_delay)
        self.sld_lock_delay.setCursor(Qt.PointingHandCursor)
        _configure_slider_page_step(self.sld_lock_delay)
        _install_unfocused_wheel_guard(self.sld_lock_delay)
        self.sld_lock_delay.setToolTip("Seconds to wait after the locked player dies before skipping to the next round.")
        self.sld_lock_delay.valueChanged.connect(self._on_player_lock_changed)
        self.lbl_lock_delay_val = QLabel("")
        self.lbl_lock_delay_val.setProperty("class", "valLbl")
        self.lbl_lock_delay_val.setFixedWidth(44)
        self.lbl_lock_delay_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        death_delay_row.addWidget(self.lbl_lock_delay)
        death_delay_row.addWidget(self.sld_lock_delay, 1)
        death_delay_row.addWidget(self.lbl_lock_delay_val)
        clk_l.addLayout(death_delay_row)

        self.lbl_lock_delay_hint = QLabel("")
        self.lbl_lock_delay_hint.setProperty("class", "hint")
        clk_l.addWidget(self.lbl_lock_delay_hint)

        self.chk_save_skip = _DarkCheckBox("Skip Own Save Round")
        self.chk_save_skip.setToolTip(
            "Skip to the next round when the locked player is saving. Press any key or click the banner to cancel."
        )
        self.chk_save_skip.setChecked(bool(self.overlay.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT)))
        self.chk_save_skip.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_save_skip)

        self.chk_enemy_save_skip = _DarkCheckBox("Skip Enemy Save Round")
        self.chk_enemy_save_skip.setToolTip(
            "Skip to the next round when the enemy team is saving. Press any key or click the banner to cancel."
        )
        self.chk_enemy_save_skip.setChecked(
            bool(self.overlay.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT))
        )
        self.chk_enemy_save_skip.toggled.connect(self._on_player_lock_changed)
        clk_l.addWidget(self.chk_enemy_save_skip)
        root.addWidget(card_lock)
        root.addStretch(1)

        self.setFixedWidth(286)
        self._refresh_round_lead_ui()
        self._refresh_death_delay_label()
        self.populate_players(self.overlay.players)

    def _current_round_lead_value(self) -> str | int:
        return PLAYER_LOCK_ROUND_LEAD_AUTO if self._round_lead_auto else int(self.sld_round_lead.value())

    def _refresh_round_lead_ui(self):
        active_val = "true" if self._round_lead_auto else "false"
        if self.btn_round_lead_auto.property("active") != active_val:
            self.btn_round_lead_auto.setProperty("active", active_val)
            self.btn_round_lead_auto.style().unpolish(self.btn_round_lead_auto)
            self.btn_round_lead_auto.style().polish(self.btn_round_lead_auto)
        self.sld_round_lead.setEnabled(not self._round_lead_auto)

        if self._round_lead_auto:
            self.lbl_round_lead_val.setText("Auto")
            self.lbl_round_lead_hint.setText("1s before first voice comm (3s fallback)")
        else:
            sec = int(self.sld_round_lead.value())
            if sec == 0:
                self.lbl_round_lead_val.setText("0s (Instant)")
                self.lbl_round_lead_hint.setText("Skip entire freezetime")
            elif sec == PLAYER_LOCK_ROUND_LEAD_MAX:
                self.lbl_round_lead_val.setText(f"{sec}s (No skip)")
                self.lbl_round_lead_hint.setText("Keep full freezetime")
            else:
                self.lbl_round_lead_val.setText(f"{sec}s")
                self.lbl_round_lead_hint.setText(f"Start with {sec}s of freezetime left")

    def _refresh_death_delay_label(self):
        sec = int(self.sld_lock_delay.value())
        if sec == 0:
            self.lbl_lock_delay_val.setText("Instant")
            self.lbl_lock_delay_hint.setText("Skip to next round immediately on death")
        else:
            self.lbl_lock_delay_val.setText(f"{sec}s")
            self.lbl_lock_delay_hint.setText(f"Wait {sec}s after death before skipping")

    def _toggle_round_lead_auto(self):
        self._round_lead_auto = not self._round_lead_auto
        if not self._round_lead_auto:
            self.sld_round_lead.blockSignals(True)
            self.sld_round_lead.setValue(self._last_manual_round_lead)
            self.sld_round_lead.blockSignals(False)
        self._on_player_lock_changed()

    def _on_round_lead_slider(self, val: int):
        self._last_manual_round_lead = int(val)
        self._round_lead_auto = False
        self._on_player_lock_changed()

    def populate_players(self, players: list[dict]):
        prev_sid = str(self.cmb_lock_player.currentData() or "")
        self.cmb_lock_player.blockSignals(True)
        self.chk_player_lock.blockSignals(True)
        self.cmb_lock_player.clear()

        if not players:
            msg = (
                "Load a demo to select player"
                if getattr(self.overlay, "_is_preview", False)
                else "No players found"
            )
            self.cmb_lock_player.addItem(msg, "")
            self.cmb_lock_player.setEnabled(False)
            self.chk_player_lock.setChecked(False)
            self.chk_player_lock.setEnabled(False)
        else:
            ordered = sorted(players, key=lambda p: str(p.get("name", "")).lower())
            for p in ordered:
                self.cmb_lock_player.addItem(str(p.get("name", "Player")), str(p.get("steamid", "")))
            idx = self.cmb_lock_player.findData(prev_sid) if prev_sid else -1
            if idx >= 0:
                self.cmb_lock_player.setCurrentIndex(idx)
            else:
                self.chk_player_lock.setChecked(False)
                pov_pl = next((p for p in ordered if p.get("idx") == self.overlay.pov_idx), None)
                if pov_pl is not None:
                    pov_idx = self.cmb_lock_player.findData(str(pov_pl.get("steamid", "")))
                    if pov_idx >= 0:
                        self.cmb_lock_player.setCurrentIndex(pov_idx)
            self.cmb_lock_player.setEnabled(True)
            self.chk_player_lock.setEnabled(True)

        self.cmb_lock_player.blockSignals(False)
        self.chk_player_lock.blockSignals(False)
        self._sync_player_lock()

    def _sync_player_lock(self):
        enabled = self.chk_player_lock.isChecked()
        sid = str(self.cmb_lock_player.currentData() or "")
        if enabled and not sid:
            self.chk_player_lock.blockSignals(True)
            self.chk_player_lock.setChecked(False)
            self.chk_player_lock.blockSignals(False)
            enabled = False
        delay_sec = int(self.sld_lock_delay.value())
        round_lead = _normalize_round_lead(self._current_round_lead_value())
        save_skip = bool(self.chk_save_skip.isChecked())
        enemy_save_skip = bool(self.chk_enemy_save_skip.isChecked())
        halftime_skip = bool(self.chk_halftime_skip.isChecked())
        self.overlay.set_player_lock(
            enabled and bool(sid),
            sid,
            float(delay_sec),
            round_lead,
            save_skip=save_skip,
            enemy_save_skip=enemy_save_skip,
            halftime_skip=halftime_skip,
        )
        self._refresh_round_lead_ui()
        self._refresh_death_delay_label()
        self._update_buttons()
        self.refresh_info()
        if hasattr(self.overlay, "settings_win"):
            self.overlay.settings_win.refresh_voice_ui()

    def _on_player_lock_changed(self):
        changed = False
        clamped_delay = max(
            PLAYER_LOCK_DEATH_DELAY_MIN,
            min(PLAYER_LOCK_DEATH_DELAY_MAX, int(self.sld_lock_delay.value())),
        )
        if int(self.overlay.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)) != clamped_delay:
            self.overlay.cfg["player_lock_delay"] = clamped_delay
            changed = True
        norm_lead = _normalize_round_lead(self._current_round_lead_value())
        if self.overlay.cfg.get("player_lock_round_lead") != norm_lead:
            self.overlay.cfg["player_lock_round_lead"] = norm_lead
            changed = True
        save_skip_val = bool(self.chk_save_skip.isChecked())
        if bool(self.overlay.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT)) != save_skip_val:
            self.overlay.cfg["player_lock_save_skip"] = save_skip_val
            changed = True
        enemy_save_val = bool(self.chk_enemy_save_skip.isChecked())
        if bool(self.overlay.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT)) != enemy_save_val:
            self.overlay.cfg["player_lock_enemy_save_skip"] = enemy_save_val
            changed = True
        halftime_val = bool(self.chk_halftime_skip.isChecked())
        if bool(self.overlay.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT)) != halftime_val:
            self.overlay.cfg["halftime_skip"] = halftime_val
            changed = True
        if changed:
            self.overlay._save_cfg_debounced()
        self._feedback_text = ""
        self._feedback_until = 0.0
        self._sync_player_lock()

    def _update_buttons(self):
        with self.overlay.sync_state.lock:
            netcon_ok = bool(self.overlay.sync_state.netcon_connected)
        self._last_netcon_ok = netcon_ok
        has_rounds = bool(self.overlay.rounds)
        rounds_ok = has_rounds and netcon_ok
        self.btn_prev_round.setEnabled(rounds_ok)
        self.btn_next_round.setEnabled(rounds_ok)
        self.btn_prev_round.setToolTip("Jump to previous round" if rounds_ok else ("Connect to CS2 to jump" if has_rounds else "No rounds loaded"))
        self.btn_next_round.setToolTip("Jump to next round" if rounds_ok else ("Connect to CS2 to jump" if has_rounds else "No rounds loaded"))
        lock_active = bool(self.chk_player_lock.isChecked() and self.cmb_lock_player.currentData())
        has_kills = lock_active and self.overlay.locked_kill_count() > 0
        kills_ok = has_kills and netcon_ok
        self.btn_prev_kill.setEnabled(kills_ok)
        self.btn_next_kill.setEnabled(kills_ok)
        if not lock_active:
            k_tip_prev = k_tip_next = "Enable Player Lock to jump between kills"
        elif not has_kills:
            k_tip_prev = k_tip_next = "No kills recorded for this player"
        elif not netcon_ok:
            k_tip_prev = k_tip_next = "Connect to CS2 to jump"
        else:
            k_tip_prev = "Jump to previous kill of locked player"
            k_tip_next = "Jump to next kill of locked player"
        self.btn_prev_kill.setToolTip(k_tip_prev)
        self.btn_next_kill.setToolTip(k_tip_next)
        for w in (
            self.lbl_lock_delay,
            self.sld_lock_delay,
            self.lbl_lock_delay_val,
            self.lbl_lock_delay_hint,
            self.chk_save_skip,
            self.chk_enemy_save_skip,
        ):
            w.setEnabled(lock_active)

    def _set_feedback(self, text: str, duration: float = 1.8):
        self._feedback_text = text
        self._feedback_until = time.monotonic() + duration
        self.refresh_info()

    def refresh_info(self):
        with self.overlay.sync_state.lock:
            netcon_ok = bool(self.overlay.sync_state.netcon_connected)
        if getattr(self, "_last_netcon_ok", None) != netcon_ok:
            self._update_buttons()
        now = time.monotonic()
        if self._feedback_text and now < self._feedback_until:
            text = self._feedback_text
            kind = "feedback"
        else:
            self._feedback_text = ""
            self._feedback_until = 0.0
            parts: list[str] = []
            round_info = self.overlay.current_round_info()
            if round_info is not None:
                parts.append(f"Round {round_info[0]} / {round_info[1]}")
            kill_info = self.overlay.current_locked_kill_info()
            if kill_info is not None:
                parts.append(f"Kill {kill_info[0]} / {kill_info[1]}")
            if parts:
                text = "  ·  ".join(parts)
                kind = "live"
            elif getattr(self.overlay, "_is_preview", False):
                text = "Preview Mode"
                kind = "idle"
            else:
                text = "Ready"
                kind = "idle"
        if text != self._last_info_text or kind != self._last_info_kind:
            self._last_info_text = text
            self._last_info_kind = kind
            self.info_lbl.setText(text)
            if kind == "feedback":
                self.info_lbl.setStyleSheet(
                    "background: #2b2217; border: 1px solid #6b4d25; border-radius: 4px; "
                    "padding: 1px 7px; color: #f0b36a; font-size: 10.5px; font-weight: 600;"
                )
            elif kind == "live":
                self.info_lbl.setStyleSheet(
                    "background: #1a2634; border: 1px solid #2d4663; border-radius: 4px; "
                    "padding: 1px 7px; color: #b8d2ef; font-size: 10.5px; font-weight: 600;"
                )
            else:
                self.info_lbl.setStyleSheet(
                    "background: #181b21; border: 1px solid #272d37; border-radius: 4px; "
                    "padding: 1px 7px; color: #8c96a6; font-size: 10.5px; font-weight: 500;"
                )

    def refresh_state(self):
        lock_sid = str(getattr(self.overlay, "_lock_target_sid", "") or "")
        if lock_sid:
            p_idx = self.cmb_lock_player.findData(lock_sid)
            if p_idx >= 0 and self.cmb_lock_player.currentIndex() != p_idx:
                self.cmb_lock_player.blockSignals(True)
                self.cmb_lock_player.setCurrentIndex(p_idx)
                self.cmb_lock_player.blockSignals(False)
        lock_on = bool(getattr(self.overlay, "_lock_enabled", False) and lock_sid)
        if self.chk_player_lock.isChecked() != lock_on:
            self.chk_player_lock.blockSignals(True)
            self.chk_player_lock.setChecked(lock_on)
            self.chk_player_lock.blockSignals(False)

        delay_sec = max(
            PLAYER_LOCK_DEATH_DELAY_MIN,
            min(
                PLAYER_LOCK_DEATH_DELAY_MAX,
                int(self.overlay.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)),
            ),
        )
        if self.sld_lock_delay.value() != delay_sec:
            self.sld_lock_delay.blockSignals(True)
            self.sld_lock_delay.setValue(delay_sec)
            self.sld_lock_delay.blockSignals(False)
        self._refresh_death_delay_label()

        round_lead = _normalize_round_lead(
            self.overlay.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT)
        )
        self._round_lead_auto = round_lead == PLAYER_LOCK_ROUND_LEAD_AUTO
        if not self._round_lead_auto:
            self._last_manual_round_lead = int(round_lead)
            if self.sld_round_lead.value() != self._last_manual_round_lead:
                self.sld_round_lead.blockSignals(True)
                self.sld_round_lead.setValue(self._last_manual_round_lead)
                self.sld_round_lead.blockSignals(False)
        self._refresh_round_lead_ui()

        save_skip = bool(self.overlay.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT))
        if self.chk_save_skip.isChecked() != save_skip:
            self.chk_save_skip.blockSignals(True)
            self.chk_save_skip.setChecked(save_skip)
            self.chk_save_skip.blockSignals(False)
        enemy_save = bool(
            self.overlay.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT)
        )
        if self.chk_enemy_save_skip.isChecked() != enemy_save:
            self.chk_enemy_save_skip.blockSignals(True)
            self.chk_enemy_save_skip.setChecked(enemy_save)
            self.chk_enemy_save_skip.blockSignals(False)
        halftime_skip = bool(self.overlay.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT))
        if self.chk_halftime_skip.isChecked() != halftime_skip:
            self.chk_halftime_skip.blockSignals(True)
            self.chk_halftime_skip.setChecked(halftime_skip)
            self.chk_halftime_skip.blockSignals(False)

        self._update_buttons()
        self.refresh_info()

    def _on_remote_round(self, delta: int):
        res = self.overlay.jump_locked_round(delta)
        if res is not None:
            self._feedback_text = ""
            self._feedback_until = 0.0
            self.refresh_info()
        else:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                self._set_feedback("CS2 not connected")
            elif st == "at_first":
                self._set_feedback("Already at first round")
            elif st == "at_last":
                self._set_feedback("Already at last round")
            else:
                self._set_feedback("No rounds loaded")

    def _on_remote_kill(self, delta: int):
        res = self.overlay.jump_locked_kill(delta)
        if res is not None:
            self._feedback_text = ""
            self._feedback_until = 0.0
            self.refresh_info()
        else:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                self._set_feedback("CS2 not connected")
            else:
                self._set_feedback("No next kill" if delta > 0 else "No previous kill")


class VoicePanel(QWidget):
    def __init__(self, overlay: "TruePovOverlay", parent: QWidget | None = None):
        super().__init__(parent)
        self.overlay = overlay
        self._mixer_rows: dict[int, tuple[QLabel, QLabel, str, QPushButton, QPushButton]] = {}
        self._last_voice_ui_sig: tuple | None = None

        self.setObjectName("voiceRoot")
        self.setStyleSheet(
            """
            QScrollArea#voiceMixerScroll, QWidget#voiceMixerBody {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                background: #15171a;
                width: 6px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #303640;
                border-radius: 3px;
                min-height: 18px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(7)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        hdr = QLabel("VOICE")
        hdr.setProperty("class", "paneHdr")
        hdr_row.addWidget(hdr)
        self.voice_status_lbl = QLabel("")
        self.voice_status_lbl.setStyleSheet("color: #8c96a6; font-size: 10.5px;")
        self.voice_status_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hdr_row.addWidget(self.voice_status_lbl, 1)
        self.btn_voice_reset = QPushButton("Reset")
        self.btn_voice_reset.setToolTip("Clear all Mute / Solo overrides")
        self.btn_voice_reset.setCursor(Qt.PointingHandCursor)
        self.btn_voice_reset.setStyleSheet(
            "QPushButton { background: #16191e; border: 1px solid #2e343f; color: #b8c2d0; padding: 1px 8px; font-size: 10.5px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f0f4f8; }"
            "QPushButton:disabled { background: #16181c; color: #4c535e; border-color: #22262e; }"
        )
        self.btn_voice_reset.clicked.connect(self.overlay.clear_voice_mixer)
        hdr_row.addWidget(self.btn_voice_reset)
        root.addLayout(hdr_row)

        card_comms, ccm_l = _make_settings_card("Comms")
        voice_row = QHBoxLayout()
        voice_row.setSpacing(4)
        self._voice_mode_btns: dict[str, QPushButton] = {}
        for v_mode, v_label, v_tip in (
            ("off", "Off", "Disable demo voice chat"),
            ("team", "Team", "Listen to current POV player and teammates only"),
            ("all", "All", "Listen to all players on both teams"),
        ):
            btn = QPushButton(v_label)
            btn.setProperty("class", "segBtn")
            btn.setToolTip(v_tip)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, m=v_mode: self.overlay.set_voice_mode(m))
            self._voice_mode_btns[v_mode] = btn
            voice_row.addWidget(btn, 1)
        ccm_l.addLayout(voice_row)

        self.chk_voice_hud = _DarkCheckBox("Speaker HUD")
        self.chk_voice_hud.setToolTip("Show on-screen speaker indicator for active voice chat.")
        self.chk_voice_hud.setChecked(bool(self.overlay.cfg.get("voice_hud_enabled", True)))
        self.chk_voice_hud.toggled.connect(lambda val: self.overlay.set_voice_hud_enabled(bool(val)))
        ccm_l.addWidget(self.chk_voice_hud)

        reaction_row = QHBoxLayout()
        reaction_row.setSpacing(4)
        self.chk_voice_reaction = _DarkCheckBox("Kill Reaction")
        self.chk_voice_reaction.setToolTip(
            "Briefly unmute enemies you kill in Team mode to hear their reaction. Disabled while Solo is active."
        )
        self.chk_voice_reaction.setChecked(bool(self.overlay.cfg.get("voice_enemy_reaction", False)))
        self.chk_voice_reaction.toggled.connect(lambda val: self.overlay.set_voice_enemy_reaction(bool(val)))
        reaction_row.addWidget(self.chk_voice_reaction, 1)

        step_css = (
            "QPushButton { background: #16191e; border: 1px solid #2e343f; border-radius: 4px; "
            "color: #dcdfe4; font-size: 12px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #232830; border-color: #487bb0; color: #f4f7fb; }"
            "QPushButton:disabled { background: #16181c; color: #4c535e; border-color: #22262e; }"
        )
        self.btn_reaction_minus = QPushButton("−")
        self.btn_reaction_minus.setFixedSize(24, 24)
        self.btn_reaction_minus.setAutoRepeat(True)
        self.btn_reaction_minus.setCursor(Qt.PointingHandCursor)
        self.btn_reaction_minus.setStyleSheet(step_css)
        self.btn_reaction_minus.clicked.connect(lambda: self._step_reaction_sec(-1))

        self.spn_voice_reaction_sec = QSpinBox()
        self.spn_voice_reaction_sec.setRange(VOICE_REACTION_SEC_MIN, VOICE_REACTION_SEC_MAX)
        self.spn_voice_reaction_sec.setSuffix("s")
        self.spn_voice_reaction_sec.setButtonSymbols(QSpinBox.NoButtons)
        self.spn_voice_reaction_sec.setAlignment(Qt.AlignCenter)
        self.spn_voice_reaction_sec.setFixedSize(44, 24)
        self.spn_voice_reaction_sec.setKeyboardTracking(False)
        self.spn_voice_reaction_sec.setToolTip("Duration to unmute a killed enemy.")
        self.spn_voice_reaction_sec.setValue(
            int(self.overlay.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT))
        )
        _install_unfocused_wheel_guard(self.spn_voice_reaction_sec)
        self.spn_voice_reaction_sec.valueChanged.connect(self._on_voice_reaction_sec_changed)

        self.btn_reaction_plus = QPushButton("+")
        self.btn_reaction_plus.setFixedSize(24, 24)
        self.btn_reaction_plus.setAutoRepeat(True)
        self.btn_reaction_plus.setCursor(Qt.PointingHandCursor)
        self.btn_reaction_plus.setStyleSheet(step_css)
        self.btn_reaction_plus.clicked.connect(lambda: self._step_reaction_sec(1))

        reaction_row.addWidget(self.btn_reaction_minus)
        reaction_row.addWidget(self.spn_voice_reaction_sec)
        reaction_row.addWidget(self.btn_reaction_plus)
        ccm_l.addLayout(reaction_row)
        root.addWidget(card_comms)

        card_mixer, cmx_l = _make_settings_card("Player Mixer")
        cmx_l.setSpacing(4)
        self._col_hdr_w = QWidget()
        col_hdr_row = QHBoxLayout(self._col_hdr_w)
        col_hdr_row.setContentsMargins(2, 0, 4, 0)
        col_hdr_row.setSpacing(5)
        lbl_pl_col = QLabel("Player")
        lbl_pl_col.setStyleSheet("color: #6b7380; font-size: 10px; font-weight: 600;")
        col_hdr_row.addWidget(lbl_pl_col, 1)
        for ch_txt, ch_tip in (("M", "Mute"), ("S", "Solo")):
            ch_lbl = QLabel(ch_txt)
            ch_lbl.setFixedWidth(22)
            ch_lbl.setAlignment(Qt.AlignCenter)
            ch_lbl.setToolTip(ch_tip)
            ch_lbl.setStyleSheet("color: #6b7380; font-size: 10px; font-weight: 700;")
            col_hdr_row.addWidget(ch_lbl)
        cmx_l.addWidget(self._col_hdr_w)

        self.voice_scroll = QScrollArea()
        self.voice_scroll.setObjectName("voiceMixerScroll")
        self.voice_scroll.setWidgetResizable(True)
        self.voice_scroll.setFrameShape(QFrame.NoFrame)
        self.voice_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.voice_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.voice_scroll.setFixedHeight(276)
        self._mixer_body = QWidget()
        self._mixer_body.setObjectName("voiceMixerBody")
        self._mixer_layout = QVBoxLayout(self._mixer_body)
        self._mixer_layout.setContentsMargins(0, 1, 2, 1)
        self._mixer_layout.setSpacing(2)
        self.voice_scroll.setWidget(self._mixer_body)
        cmx_l.addWidget(self.voice_scroll)
        root.addWidget(card_mixer, 1)

        self.setFixedWidth(276)
        self.rebuild_voice_mixer(self.overlay.players)
        self.refresh_voice_ui()

    def rebuild_voice_mixer(self, players: list[dict], team_overrides: dict[int, int] | None = None):
        while self._mixer_layout.count():
            item = self._mixer_layout.takeAt(0)
            w_item = item.widget()
            if w_item is not None:
                w_item.hide()
                w_item.setParent(None)
                w_item.deleteLater()
        self._mixer_rows.clear()
        self._last_voice_ui_sig = None
        self._mixer_team_sig = tuple(
            sorted(
                (int(p.get("idx", 0)), int((team_overrides or {}).get(int(p.get("idx", 0)), p.get("init_team", 0))))
                for p in players
            )
        )
        self._col_hdr_w.setVisible(bool(players))

        if not players:
            msg = (
                "Load a demo to use Voice Mixer"
                if getattr(self.overlay, "_is_preview", False)
                else "No players found"
            )
            empty_lbl = QLabel(msg)
            empty_lbl.setAlignment(Qt.AlignCenter)
            empty_lbl.setStyleSheet("color: #6b7380; font-size: 11px; padding: 36px 4px;")
            self._mixer_layout.addWidget(empty_lbl)
            self._mixer_layout.addStretch(1)
            return

        def _p_team(p: dict) -> int:
            pid = int(p.get("idx", 0))
            return int((team_overrides or {}).get(pid, p.get("init_team", 0)))

        ct_list = sorted((p for p in players if _p_team(p) == 3), key=lambda p: str(p.get("name", "")).lower())
        t_list = sorted((p for p in players if _p_team(p) == 2), key=lambda p: str(p.get("name", "")).lower())
        other_list = sorted((p for p in players if _p_team(p) not in (2, 3)), key=lambda p: str(p.get("name", "")).lower())
        groups = [
            ("COUNTER-TERRORISTS", "#7ab3ea", ct_list),
            ("TERRORISTS", "#e3b859", t_list),
            ("OTHER", "#8c96a6", other_list),
        ]
        groups = [(title, col, grp) for title, col, grp in groups if grp]

        for g_idx, (grp_title, grp_col, grp) in enumerate(groups):
            if g_idx > 0:
                spacer = QWidget()
                spacer.setFixedHeight(4)
                spacer.setStyleSheet("background: transparent;")
                self._mixer_layout.addWidget(spacer)
            grp_lbl = QLabel(grp_title)
            grp_lbl.setStyleSheet(
                f"color: {grp_col}; font-size: 9.5px; font-weight: 700; padding: 1px 2px;"
            )
            self._mixer_layout.addWidget(grp_lbl)
            for p in grp:
                p_idx = int(p.get("idx", 0))
                raw_name = str(p.get("name", "Player"))
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(2, 0, 2, 0)
                row_l.setSpacing(5)

                dot_lbl = QLabel()
                dot_lbl.setFixedSize(8, 8)
                dot_lbl.setStyleSheet("background: #9aa4b2; border-radius: 4px;")
                row_l.addWidget(dot_lbl)

                name_lbl = QLabel()
                name_lbl.setTextFormat(Qt.PlainText)
                name_lbl.setMinimumWidth(0)
                name_font = QFont("Segoe UI")
                name_font.setPixelSize(11)
                name_font.setWeight(QFont.DemiBold)
                name_lbl.setFont(name_font)
                elided_name = QFontMetrics(name_font).elidedText(raw_name, Qt.ElideRight, 168)
                name_lbl.setText(elided_name)
                if elided_name != raw_name:
                    name_lbl.setToolTip(raw_name)
                row_l.addWidget(name_lbl, 1)

                btn_m = QPushButton("M")
                btn_m.setFixedSize(22, 18)
                btn_m.setCursor(Qt.PointingHandCursor)
                btn_m.setToolTip("Mute player")
                btn_m.clicked.connect(lambda _=False, pid=p_idx: self.overlay.toggle_voice_mute(pid))
                row_l.addWidget(btn_m)

                btn_s = QPushButton("S")
                btn_s.setFixedSize(22, 18)
                btn_s.setCursor(Qt.PointingHandCursor)
                btn_s.setToolTip("Solo player (hear soloed players only)")
                btn_s.clicked.connect(lambda _=False, pid=p_idx: self.overlay.toggle_voice_solo(pid))
                row_l.addWidget(btn_s)

                self._mixer_layout.addWidget(row_w)
                self._mixer_rows[p_idx] = (dot_lbl, name_lbl, elided_name, btn_m, btn_s)
        self._mixer_layout.addStretch(1)

    def _step_reaction_sec(self, delta: int):
        new_val = max(
            VOICE_REACTION_SEC_MIN,
            min(VOICE_REACTION_SEC_MAX, int(self.spn_voice_reaction_sec.value()) + delta),
        )
        self.spn_voice_reaction_sec.setValue(new_val)

    def _on_voice_reaction_sec_changed(self, val: int):
        self.overlay.set_voice_enemy_reaction_sec(int(val))

    def refresh_voice_ui(self):
        vmode = str(self.overlay.cfg.get("voice_mode", "team"))
        hud_on = bool(self.overlay.cfg.get("voice_hud_enabled", True))
        reaction_on = bool(self.overlay.cfg.get("voice_enemy_reaction", False))
        reaction_sec = max(
            VOICE_REACTION_SEC_MIN,
            min(
                VOICE_REACTION_SEC_MAX,
                int(self.overlay.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT)),
            ),
        )
        muted = frozenset(self.overlay._voice_muted)
        solo = frozenset(self.overlay._voice_solo)
        allowed, use_all = self.overlay._effective_voice_pidxs()
        reaction_map = self.overlay._active_enemy_reaction_map()
        meta = self.overlay._get_player_frame_meta()
        cur_team_overrides = {
            int(p.get("idx", 0)): int(meta[int(p.get("idx", 0))][0])
            for p in self.overlay.players
            if int(p.get("idx", 0)) in meta and int(meta[int(p.get("idx", 0))][0]) in (2, 3)
        }
        cur_team_sig = tuple(
            sorted(
                (int(p.get("idx", 0)), int(cur_team_overrides.get(int(p.get("idx", 0)), p.get("init_team", 0))))
                for p in self.overlay.players
            )
        )
        if self.overlay.players and cur_team_sig != getattr(self, "_mixer_team_sig", None):
            self.rebuild_voice_mixer(self.overlay.players, cur_team_overrides)
        meta_sig = tuple(sorted((pid, meta[pid][0], meta[pid][2]) for pid in meta))
        sig = (
            vmode,
            hud_on,
            reaction_on,
            reaction_sec,
            muted,
            solo,
            frozenset(allowed),
            frozenset(reaction_map.keys()),
            use_all,
            meta_sig,
        )
        if sig == self._last_voice_ui_sig:
            return
        self._last_voice_ui_sig = sig

        for m_key, btn in self._voice_mode_btns.items():
            btn.setProperty("active", "true" if (m_key == vmode and not (solo and m_key != "off")) else "false")
            if m_key == vmode and (solo and m_key != "off"):
                btn.setStyleSheet(
                    "QPushButton { background: #223244; border: 1px solid #35506d; border-radius: 4px; color: #b8c8da; font-weight: 600; padding: 3px 8px; font-size: 11px; }"
                    "QPushButton:hover { background: #2a3e54; }"
                )
            else:
                btn.setStyleSheet("")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

        voice_on = vmode != "off"
        self.chk_voice_hud.blockSignals(True)
        self.chk_voice_hud.setChecked(hud_on)
        self.chk_voice_hud.blockSignals(False)
        self.chk_voice_hud.setEnabled(voice_on)
        self.chk_voice_hud.setToolTip(
            "Show on-screen speaker indicator for active voice chat."
            if voice_on
            else "Enable Team or All voice mode to use Speaker HUD."
        )

        reaction_avail = (vmode == "team") and (not solo)
        self.chk_voice_reaction.blockSignals(True)
        self.chk_voice_reaction.setChecked(reaction_on)
        self.chk_voice_reaction.blockSignals(False)
        self.chk_voice_reaction.setEnabled(reaction_avail)

        if self.spn_voice_reaction_sec.value() != reaction_sec:
            self.spn_voice_reaction_sec.blockSignals(True)
            self.spn_voice_reaction_sec.setValue(reaction_sec)
            self.spn_voice_reaction_sec.blockSignals(False)
        stepper_on = reaction_avail and reaction_on
        self.spn_voice_reaction_sec.setEnabled(stepper_on)
        self.btn_reaction_minus.setEnabled(stepper_on and reaction_sec > VOICE_REACTION_SEC_MIN)
        self.btn_reaction_plus.setEnabled(stepper_on and reaction_sec < VOICE_REACTION_SEC_MAX)

        self.btn_voice_reset.setEnabled(bool(muted or solo))
        status_parts: list[str] = []
        if solo:
            status_parts.append(f"Solo: {len(solo)}")
        if muted:
            status_parts.append(f"Muted: {len(muted)}")
        if reaction_map:
            status_parts.append(f"Reaction: {len(reaction_map)}")
        self.voice_status_lbl.setText(" · ".join(status_parts))

        m_off_css = (
            "QPushButton { background: #1f2329; border: 1px solid #303640; border-radius: 3px; "
            "color: #7c8594; font-size: 10px; font-weight: 600; padding: 0px; }"
            "QPushButton:hover { background: #282d35; border-color: #487bb0; color: #dcdfe4; }"
        )
        m_on_css = (
            "QPushButton { background: #9e343b; border: 1px solid #d45b63; border-radius: 3px; "
            "color: #ffffff; font-size: 10px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #b43c44; }"
        )
        s_off_css = m_off_css
        s_on_css = (
            "QPushButton { background: #a87b22; border: 1px solid #e0b048; border-radius: 3px; "
            "color: #ffffff; font-size: 10px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background: #bf8d28; }"
        )

        init_teams = {int(p["idx"]): int(p.get("init_team", 0)) for p in self.overlay.players}
        for p_idx, (dot_lbl, name_lbl, _, btn_m, btn_s) in self._mixer_rows.items():
            if p_idx in meta:
                p_team, _, p_color = meta[p_idx]
            else:
                p_team = init_teams.get(p_idx, 0)
                p_color = "gray"

            dot_col = VOICE_PLAYER_COLORS.get(p_color, VOICE_PLAYER_COLORS["gray"])
            audible = vmode != "off" and (use_all or p_idx in allowed)
            dot_a = 240 if audible else 85
            dot_lbl.setStyleSheet(
                f"background: rgba({dot_col.red()},{dot_col.green()},{dot_col.blue()},{dot_a}); border-radius: 4px;"
            )

            if p_idx in reaction_map:
                name_lbl.setStyleSheet(
                    "color: #ff747c; font-size: 11px; font-weight: 600;"
                )
            elif audible:
                t_col = HUD_TEAM_COLORS.get(p_team, QColor(220, 224, 232))
                name_lbl.setStyleSheet(
                    f"color: rgb({t_col.red()},{t_col.green()},{t_col.blue()}); font-size: 11px; font-weight: 600;"
                )
            elif p_idx in muted:
                name_lbl.setStyleSheet(
                    "color: #5d6572; font-size: 11px; font-weight: 600; text-decoration: line-through;"
                )
            else:
                name_lbl.setStyleSheet("color: #5d6572; font-size: 11px; font-weight: 600;")

            btn_m.setEnabled(voice_on)
            btn_m.setStyleSheet(m_on_css if p_idx in muted else m_off_css)
            btn_s.setStyleSheet(s_on_css if p_idx in solo else s_off_css)
            _sync_interactive_cursor(btn_m)
            _sync_interactive_cursor(btn_s)


class TruePovOverlay(QWidget):
    def __init__(
        self,
        data: dict,
        radar_pixmap: QPixmap,
        lower_pixmap: QPixmap | None,
        sync_state: SyncState,
        netcon: NetconWorker,
        web_overlay_server: WebOverlayServer | None = None,
        on_quit_callback=None,
    ):
        super().__init__()
        self.sync_state = sync_state
        self.netcon = netcon
        self._on_quit_callback = on_quit_callback
        self._quitting = False
        self._cfg_dirty = False
        self._last_jump_status = ""
        if web_overlay_server is None:
            self._owns_web_overlay_server = True
            self.web_overlay_server: WebOverlayServer | None = start_web_overlay_server()
        else:
            self._owns_web_overlay_server = False
            self.web_overlay_server = web_overlay_server

        self.cfg = load_overlay_cfg_file()
        self.netcon.set_auto_hide_radar(bool(self.cfg.get("radar_enabled", True)))

        self.pov_mode = True
        self.calib_mode = False
        self.drag_mode = None
        self.drag_origin = None
        self.resize_start_pos = None
        self.resize_start_size = 0
        self.last_seen: dict[int, dict] = {}
        self.last_seen_c4: dict | None = None
        self.was_spotted_before_death: set[int] = set()
        self.death_ticks: dict[int, int] = {}
        self._last_frame_floor = -1
        self._last_pos_seq = -1
        self._menu_clear_streak = 0
        self._demo_render_tick: float = 0.0
        self._demo_render_ts: float = 0.0
        self._tv_live_samples: deque[float] = deque(maxlen=TRUEVIEW_LIVE_WINDOW)
        self._tv_step_buf: list[float] = []
        self._tv_live_lead: float | None = None
        self._tv_detected_on: bool | None = None
        self._ticks_per_frame: float = 1.0
        self._display_hz: float = 120.0
        self._last_hz_check_ts: float = 0.0
        self._cs2_foreground: bool = False
        self._web_overlay_next_push_ts: float = 0.0
        self._radar_web_capture_pending: bool = False
        self._radar_web_captured_rgba: tuple[int, int, bytes] | None = None
        self._web_overlay_img_bufs: dict[int, QImage] = {}
        self._web_overlay_layer_sigs: dict[int, object] = {}
        self._web_overlay_last_canvas: tuple[int, int] = (0, 0)
        self._web_overlay_last_vmask: int = 0
        self._glyph_path_cache: dict[tuple[str, int], QPainterPath] = {}
        self._radar_bg_cache_key: tuple | None = None
        self._radar_bg_clip: QPainterPath | None = None
        self._radar_bg_brush: QRadialGradient | None = None
        self._hud_strafe_data_key: tuple | None = None
        self._hud_flash_data_key: tuple | None = None
        self._hud_voice_data_key: tuple | None = None
        self._hud_nade_data_key: tuple | None = None
        self._hud_paint_sigs: dict[str, object] = {}
        self._desktop_radar_sig: object = None
        self._lock_enabled: bool = False
        self._lock_target_sid: str = ""
        self._lock_target_idx: int | None = None
        self._lock_target_name: str = ""
        self._lock_target_accid: int | None = None
        self._lock_death_delay: float = float(self.cfg["player_lock_delay"])
        self._lock_save_skip: bool = bool(self.cfg["player_lock_save_skip"])
        self._lock_enemy_save_skip: bool = bool(self.cfg["player_lock_enemy_save_skip"])
        self._halftime_skip: bool = bool(self.cfg["halftime_skip"])
        self._halftime_scoreboard_targets: dict[int, tuple[int, int]] = {}
        self._halftime_segments: dict[int, tuple[int, int, int]] = {}
        self._cancelled_halftime_skips: set[int] = set()
        self._lock_save_segments: dict[int, list[tuple[int, int, int, str, str]]] = {}
        self._lock_cancelled_save_skips: set[tuple[int, int]] = set()
        self._lock_cancelled_death_skips: set[tuple[int, int]] = set()
        self._skip_cancel_active_id: tuple | None = None
        self._skip_cancel_prev_down: set[int] = set()
        self._death_skip_shown_key: tuple[int, int] | None = None
        self._death_skip_shown_ts: float = 0.0
        self._final_pause_shown_key: tuple[int, int] | None = None
        self._final_pause_shown_ts: float = 0.0
        self._lock_final_round_info: dict | None = None
        self._lock_final_spec_sid: str = ""
        self._lock_final_spec_attempt: int = 0
        self._lock_final_pause_cancelled: bool = False
        self._lock_final_paused: bool = False
        init_round_lead = self.cfg["player_lock_round_lead"]
        self._lock_round_lead_auto: bool = init_round_lead == PLAYER_LOCK_ROUND_LEAD_AUTO
        self._lock_round_lead: float = (
            float(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC)
            if self._lock_round_lead_auto
            else float(init_round_lead)
        )
        self._round_entry_cache_key: tuple | None = None
        self._round_entry_cache: list[int] = []
        self._round_facts: list[dict] = []
        self._lock_schedules: dict[int, tuple[list, list[int], dict, dict | None]] = {}
        self._round_next_starts: list[int | None] = []
        self._round_start_ticks: list[int] = []
        self._lock_rounds: list[tuple[int, int, int | None, bool, int | None]] = []
        self._lock_kills: list[int] = []
        self._lock_last_kill_idx: int | None = None
        self._lock_jump_cooldown_until: float = 0.0
        self._lock_pending_target_tick: int | None = None
        self._lock_jump_sent_ts: float = 0.0
        self._lock_auto_jumped_target: int | None = None
        self._lock_auto_jumped_ts: float = 0.0
        self._lock_auto_jump_retries: int = 0
        self._lock_last_enforce_ts: float = 0.0
        self._lock_last_mode_ts: float = 0.0
        self._lock_spec_attempt: int = 0
        self._last_voice_mask: tuple[int, int] | None = None
        self._last_voice_netcon: bool = False
        self._last_voice_in_menu: bool = True
        self._voice_muted: set[int] = set()
        self._voice_solo: set[int] = set()
        self._voice_spectating_player: bool = True
        self._radar_size: int = 350
        self._lower_floor_blend: float = 0.0
        self._lower_floor_initialized: bool = False
        self._lower_floor_last_ts: float = 0.0
        self._lower_floor_last_pov: int | None = None
        self._lower_floor_last_tick: float | None = None

        self._init_demo_state(data, radar_pixmap, lower_pixmap)

        _configure_overlay_window(self)

        self._apply_saved_placement()
        self.keystroke_overlay = KeystrokeOverlay(self)
        self.strafe_overlay = StrafeOverlay(self)
        self.flash_overlay = UtilityHitOverlay(self)
        self.voice_overlay = VoiceOverlay(self)
        self.next_round_overlay = NextRoundOverlay(self)
        self.nade_chat_overlay = NadeChatOverlay(self)
        self.settings_win = RadarSettingsWindow(self)
        int(self.winId())
        if self.cfg.get("radar_enabled", True) and not self._is_preview:
            self.show()
            self._apply_win32_styles(click_through=True)
        else:
            self.hide()
        self._register_hotkeys()

        self._cfg_save_timer = QTimer(self)
        self._cfg_save_timer.setSingleShot(True)
        self._cfg_save_timer.setInterval(250)
        self._cfg_save_timer.timeout.connect(self._save_cfg)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.aboutToQuit.connect(self._flush_cfg_if_dirty)

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._on_tick)
        self._sync_refresh_rate(force=True)
        self.timer.start(max(1, min(16, int(round(1000.0 / self._display_hz)))))

    def _sync_refresh_rate(
        self,
        now: float | None = None,
        force: bool = False,
        cs_rect: tuple[int, int, int, int, bool] | None = None,
    ):
        t_now = time.monotonic() if now is None else now
        if not force and (t_now - self._last_hz_check_ts) < 2.0:
            return
        self._last_hz_check_ts = t_now
        hz = _detect_widget_refresh_hz(self, cs_rect[:4] if cs_rect else None)
        interval_ms = max(1, min(16, int(round(1000.0 / hz))))
        self._display_hz = hz
        if hasattr(self, "timer") and self.timer.interval() != interval_ms:
            self.timer.setInterval(interval_ms)

    def _x_stretch(self) -> float:
        return 1.33 if self.cfg.get("stretch_43", False) else 1.0

    def _active_hud_color_id(self) -> int:
        cid = int(self.cfg.get("hud_color", 1))
        return cid if cid in HUD_COLOR_BY_ID else 1

    def _resolve_hud_color(self, pov_team: int, pov_color: str) -> tuple[QColor, bool]:
        cid = self._active_hud_color_id()
        if cid == 0:
            return (HUD_TEAM_COLORS.get(pov_team, QColor(232, 232, 232)), False)
        if cid == 12:
            return (HUD_PLAYER_COLORS.get(pov_color, HUD_TEAM_COLORS.get(pov_team, QColor(232, 232, 232))), False)
        col = HUD_COLOR_BY_ID.get(cid) or QColor(232, 232, 232)
        return (col, cid in (1, 2))

    @staticmethod
    def _radar_extra_h(base_h: int) -> int:
        return max(32, int(round(base_h * 0.135)))

    def radar_size(self) -> int:
        return int(self._radar_size)

    def _resize_by_height(self, base_h: int):
        h = max(160, min(720, int(base_h)))
        self._radar_size = h
        w = int(round(h * self._x_stretch()))
        self.resize(w, h + self._radar_extra_h(h))

    def _hud_overlays(self) -> tuple[_DraggableHudOverlay, ...]:
        return (
            self.keystroke_overlay,
            self.strafe_overlay,
            self.flash_overlay,
            self.voice_overlay,
            self.next_round_overlay,
            self.nade_chat_overlay,
        )

    def _hide_all_overlays(self):
        if self.isVisible():
            self.hide()
        self._desktop_radar_sig = None
        for child in self._hud_overlays():
            if child.isVisible():
                child.hide()
        self._hud_paint_sigs.clear()

    def _ref_rect(self) -> tuple[int, int, int, int]:
        return _reference_rect()

    def _apply_saved_placement(self, cs_rect: tuple[int, int, int, int, bool] | None = None):
        cx, cy, cw, ch = cs_rect[:4] if cs_rect else self._ref_rect()
        psize = max(160, min(720, int(round(ch * float(self.cfg["rel_size"])))))
        pw = int(round(psize * self._x_stretch()))
        ph = psize + self._radar_extra_h(psize)
        px = int(cx + cw * float(self.cfg["rel_x"]))
        py = int(cy + ch * float(self.cfg["rel_y"]))
        px = max(cx, min(px, cx + max(0, cw - pw)))
        py = max(cy, min(py, cy + max(0, ch - ph)))
        self._radar_size = psize
        if self.x() != px or self.y() != py or self.width() != pw or self.height() != ph:
            self.setGeometry(px, py, pw, ph)

    def _reposition_all_overlays(self):
        cs_rect = find_cs2_client_rect()
        self._apply_saved_placement(cs_rect)
        for child in self._hud_overlays():
            child.update_placement(cs_rect)
            if child.isVisible():
                child.update()

    def reset_hud_layout(self):
        self.cfg.update(DEFAULT_HUD_LAYOUT_CFG)
        self._reposition_all_overlays()
        self._save_cfg()
        self.settings_win.refresh_labels()
        self.update()

    def reset_all_settings(self):
        self.apply_settings(dict(DEFAULT_OVERLAY_CFG))

    @staticmethod
    def _sanitize_spec_name(name: str) -> str:
        cleaned = "".join(
            ch
            for ch in str(name or "")
            if ord(ch) >= 32 and ord(ch) != 127 and ch not in ('"', ";", "\\", "\u0085", "\u2028", "\u2029")
        )
        return cleaned.strip()

    def _infer_round_winner(self, ri: int) -> tuple[int, str, int | None, int, int]:
        if 0 <= ri < len(self._round_facts):
            rf = self._round_facts[ri]
            return (
                int(rf.get("winner", 0)),
                str(rf.get("reason", "unknown")),
                rf.get("plant_tick"),
                int(rf.get("ct_end", 0)),
                int(rf.get("t_end", 0)),
            )
        if ri < 0 or ri >= len(self.rounds) or not self.frames:
            return (0, "unknown", None, 0, 0)
        r = self.rounds[ri]
        tr = max(1.0, self.tickrate)
        fe = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
        re_act = int(r["end_tick"]) - 128
        plants = [
            int(e["tick"])
            for e in self.bomb_events
            if e.get("type", "bomb_planted") == "bomb_planted" and fe <= int(e["tick"]) <= re_act
        ]
        plant_t = plants[-1] if plants else None
        fi_end = min(len(self.frames) - 1, max(0, bisect.bisect_right(self._frame_ticks, re_act + 12) - 1))
        p_end = self.frames[fi_end][2]
        ct_end = sum(1 for p in p_end if int(p[5]) == 3 and int(p[6]) == 1)
        t_end = sum(1 for p in p_end if int(p[5]) == 2 and int(p[6]) == 1)
        if plant_t is not None:
            dt_plant = (re_act - plant_t) / tr
            if dt_plant >= 39.0:
                winner, reason = 2, "exploded"
            elif ct_end == 0:
                winner, reason = 2, "t_elim_postplant"
            else:
                winner, reason = 3, "defused"
        else:
            if t_end == 0 and ct_end > 0:
                winner, reason = 3, "ct_elim"
            elif ct_end == 0 and t_end > 0:
                winner, reason = 2, "t_elim"
            elif ct_end > 0 and t_end > 0:
                winner, reason = 3, "time_expired"
            else:
                winner, reason = 0, "unknown"
        return (winner, reason, plant_t, ct_end, t_end)

    def _compute_round_save_segments(self, ri: int, t_idx: int) -> list[tuple[int, int, int, str, str]]:
        if ri < 0 or ri + 1 >= len(self.rounds) or ri >= len(self._round_facts):
            return []
        r = self.rounds[ri]
        rf = self._round_facts[ri]
        tr = max(1.0, self.tickrate)
        fe = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
        re_act = int(r["end_tick"]) - 128
        if re_act <= fe + int(20.0 * tr):
            return []

        winner = int(rf.get("winner", 0))
        reason = str(rf.get("reason", "unknown"))
        plant_t = rf.get("plant_tick")
        ct_end = int(rf.get("ct_end", 0))
        t_end = int(rf.get("t_end", 0))

        pf = rf.get("players", {}).get(str(t_idx))
        if not pf:
            return []
        pov_team = int(pf.get("fe_team", 0))
        ever_alive = bool(pf.get("fe_ever_alive", False))
        death_tick = pf.get("fe_death_tick")
        en_outnumbered_tick = pf.get("en_outnumbered_tick")
        spot_ticks = pf.get("spot_ticks") or ()

        if not ever_alive or winner == 0:
            return []

        is_enemy_save = pov_team == winner
        source = "enemy" if is_enemy_save else "self"

        combat_death_tick = int(death_tick) if death_tick is not None else None
        if combat_death_tick is not None and reason == "exploded" and combat_death_tick >= re_act - 8:
            combat_death_tick = None

        if combat_death_tick is not None:
            return []

        cands: list[int] = []
        if not is_enemy_save:
            if pov_team == 3 and reason == "exploded" and plant_t is not None:
                cands.append(int(plant_t))
            else:
                return []
        else:
            if pov_team == 2 and reason == "exploded" and plant_t is not None and ct_end > 0:
                cands.append(int(plant_t))
            elif pov_team == 3 and reason == "time_expired" and t_end > 0:
                cands.append(
                    int(en_outnumbered_tick) if en_outnumbered_tick is not None else (fe + int(30.0 * tr))
                )
            else:
                return []
        if not cands:
            return []
        save_gate = min(cands)

        end_tick_lim = re_act

        combat: list[tuple[int, str]] = []
        if 0 <= t_idx < len(self.kills):
            for tk in self.kills[t_idx]:
                if fe <= int(tk) <= end_tick_lim:
                    combat.append((int(tk), "kill"))
        if combat_death_tick is not None and fe <= combat_death_tick <= re_act + 16:
            combat.append((int(combat_death_tick), "death"))

        def _collect_fight_ticks(ticks_list: list[int]):
            lo = bisect.bisect_left(ticks_list, fe)
            hi = bisect.bisect_right(ticks_list, end_tick_lim)
            for tk in ticks_list[lo:hi]:
                combat.append((int(tk), "fight"))

        if 0 <= t_idx < len(self._shot_ticks):
            _collect_fight_ticks(self._shot_ticks[t_idx])
        if 0 <= t_idx < len(self.bullet_hits):
            _collect_fight_ticks(self.bullet_hits[t_idx])
        if 0 <= t_idx < len(self._flash_hit_ticks):
            _collect_fight_ticks(self._flash_hit_ticks[t_idx])
        if 0 <= t_idx < len(self._he_hit_ticks):
            _collect_fight_ticks(self._he_hit_ticks[t_idx])
        if 0 <= t_idx < len(self._fire_hit_ticks):
            _collect_fight_ticks(self._fire_hit_ticks[t_idx])
        combat.sort(key=lambda x: x[0])

        nade_ticks_p: list[int] = []
        n_lo = bisect.bisect_left(self._nade_throw_ticks, fe)
        n_hi = bisect.bisect_right(self._nade_throw_ticks, end_tick_lim)
        for ev in self.nade_throws[n_lo:n_hi]:
            if int(ev[1]) == t_idx:
                nade_ticks_p.append(int(ev[0]))

        team_act_ticks: list[int] = []
        if is_enemy_save:
            team_cut = end_tick_lim - int(3.0 * tr)
            for p_kills in self.kills:
                for tk in p_kills:
                    itk = int(tk)
                    if fe <= itk <= team_cut:
                        team_act_ticks.append(itk)
            for be in self.bomb_events:
                if be.get("type") == "bomb_defused":
                    bt = int(be["tick"])
                    if fe <= bt <= end_tick_lim:
                        team_act_ticks.append(bt)

        activity = sorted(
            [c[0] for c in combat]
            + nade_ticks_p
            + [int(tk) for tk in spot_ticks if int(tk) <= end_tick_lim]
            + team_act_ticks
        )

        grace = int(round(SAVE_SKIP_GRACE_SEC * tr))
        cd = int(round((SAVE_SKIP_FADE_IN_SEC + SAVE_SKIP_COUNTDOWN_SEC) * tr))
        min_skip_end = int(round(SAVE_SKIP_MIN_END_SEC * tr))

        last_act = max((a for a in activity if save_gate <= a < end_tick_lim), default=save_gate)
        trig = last_act + grace
        exec_t = trig + cd
        if (re_act - exec_t) >= min_skip_end:
            return [(trig, exec_t, -1, "next_round", source)]
        return []

    def _build_player_lock_schedule(
        self,
        t_idx: int,
    ) -> tuple[
        list[tuple[int, int, int | None, bool, int | None]],
        list[int],
        dict[int, list[tuple[int, int, int, str, str]]],
        dict | None,
    ]:
        lock_rounds: list[tuple[int, int, int | None, bool, int | None]] = []
        lock_kills = list(self.kills[t_idx]) if 0 <= t_idx < len(self.kills) else []
        lock_save_segments: dict[int, list[tuple[int, int, int, str, str]]] = {}
        t_key = str(t_idx)

        for ri, r in enumerate(self.rounds):
            r_start = int(r["start_tick"])
            r_end = int(r["end_tick"])
            rf = self._round_facts[ri] if ri < len(self._round_facts) else None
            next_rs = rf.get("next_round_start") if rf is not None else None
            pf = rf.get("players", {}).get(t_key) if rf is not None else None
            death_tick = int(pf["death_tick"]) if (pf and pf.get("death_tick") is not None) else None
            ever_alive = bool(pf.get("ever_alive", False)) if pf else False
            lock_rounds.append((r_start, r_end, death_tick, ever_alive, next_rs))
            segs = self._compute_round_save_segments(ri, t_idx)
            if segs:
                lock_save_segments[ri] = segs

        final_info: dict | None = None
        if lock_rounds and len(self._round_facts) >= len(lock_rounds):
            last_ri = len(lock_rounds) - 1
            _, r_end, death_tick, ever_alive, _ = lock_rounds[last_ri]
            if ever_alive and death_tick is not None:
                rf_last = self._round_facts[last_ri]
                winner = int(rf_last.get("winner", 0))
                players_facts = rf_last.get("players", {})
                pf_last = players_facts.get(t_key)
                pov_team = int(pf_last.get("team", 0)) if pf_last else 0
                sid_by_idx = {int(p["idx"]): str(p.get("steamid", "")) for p in self.players}
                scored_tm: list[tuple[tuple[int, int, int], str]] = []
                if pov_team in (2, 3):
                    for pid_s, p_fact in players_facts.items():
                        pid = int(pid_s)
                        last_tk = int(p_fact.get("last_alive_tick", -1))
                        if pid == t_idx or int(p_fact.get("team", 0)) != pov_team or last_tk < 0:
                            continue
                        sid = sid_by_idx.get(pid, "")
                        if not sid:
                            continue
                        k_list = self.kills[pid] if 0 <= pid < len(self.kills) else ()
                        last_k = max((int(kt) for kt in k_list if int(death_tick) <= int(kt) <= r_end), default=-1)
                        end_al = 1 if p_fact.get("end_alive") else 0
                        scored_tm.append(((end_al, last_k, last_tk), sid))
                scored_tm.sort(key=lambda item: item[0], reverse=True)
                final_info = {
                    "ri": last_ri,
                    "death_tick": int(death_tick),
                    "r_end": int(r_end),
                    "pov_team": pov_team,
                    "won": bool(winner != 0 and pov_team == winner),
                    "priority_sids": [sid for _, sid in scored_tm],
                }

        return (lock_rounds, lock_kills, lock_save_segments, final_info)

    def _build_all_lock_schedules(self):
        self._lock_schedules = {}
        for p in self.players:
            p_idx = int(p["idx"])
            self._lock_schedules[p_idx] = self._build_player_lock_schedule(p_idx)

    def _rebuild_lock_schedule(self):
        self._lock_rounds = []
        self._lock_kills = []
        self._lock_save_segments = {}
        self._lock_cancelled_save_skips = set()
        self._lock_cancelled_death_skips = set()
        self._skip_cancel_active_id = None
        self._skip_cancel_prev_down.clear()
        self._lock_last_kill_idx = None
        self._lock_jump_cooldown_until = 0.0
        self._lock_pending_target_tick = None
        self._lock_jump_sent_ts = 0.0
        self._lock_auto_jumped_target = None
        self._lock_auto_jumped_ts = 0.0
        self._lock_auto_jump_retries = 0
        self._lock_spec_attempt = 0
        self._lock_final_round_info = None
        self._lock_final_spec_sid = ""
        self._lock_final_spec_attempt = 0
        self._lock_final_pause_cancelled = False
        self._lock_final_paused = False
        self._final_pause_shown_key = None
        self._final_pause_shown_ts = 0.0
        self._lock_target_idx = self.sid_to_idx.get(self._lock_target_sid) if self._lock_target_sid else None
        if self._lock_target_idx is None:
            self._lock_target_name = ""
            self._lock_target_accid = None
            return
        pl = next((p for p in self.players if p["idx"] == self._lock_target_idx), None)
        self._lock_target_name = str(pl.get("name", "")) if pl else ""
        self._lock_target_accid = _steamid64_to_accountid(self._lock_target_sid)

        t_idx = self._lock_target_idx
        sched = self._lock_schedules.get(t_idx)
        if sched is None:
            sched = self._build_player_lock_schedule(t_idx)
            self._lock_schedules[t_idx] = sched
        rounds, kills, save_segs, final_info = sched
        self._lock_rounds = list(rounds)
        self._lock_kills = list(kills)
        self._lock_save_segments = {k: list(v) for k, v in save_segs.items()}
        if final_info is not None:
            fi_copy = dict(final_info)
            fi_copy["priority_sids"] = list(final_info.get("priority_sids", ()))
            self._lock_final_round_info = fi_copy
        else:
            self._lock_final_round_info = None

    def _infer_next_round_start_tick(self, ri: int) -> int | None:
        if ri < 0 or ri + 1 >= len(self.rounds):
            return None
        r = self.rounds[ri]
        next_r = self.rounds[ri + 1]
        raw_end = max(int(r["start_tick"]), int(r["end_tick"]) - 128)
        next_fe = int(next_r.get("freeze_end_tick", int(next_r["start_tick"]) + 192))
        if r.get("next_round_start_tick") is not None:
            nrs = int(r["next_round_start_tick"])
            if raw_end < nrs <= next_fe:
                return nrs

        i0 = bisect.bisect_left(self._frame_ticks, raw_end)
        i1 = bisect.bisect_right(self._frame_ticks, next_fe)
        prev_map: dict[int, tuple[float, float, int]] | None = None
        for fi in range(i0, min(i1, len(self.frames))):
            cur_map = {p[0]: (p[1], p[2], int(p[6])) for p in self.frames[fi][2]}
            if prev_map is not None:
                revives = 0
                teleports = 0
                for pid, (x, y, a) in cur_map.items():
                    pm = prev_map.get(pid)
                    if pm is None:
                        continue
                    px, py, pa = pm
                    if pa == 0 and a == 1:
                        revives += 1
                    elif a == 1 and pa == 1 and (x - px) ** 2 + (y - py) ** 2 > 250.0 * 250.0:
                        teleports += 1
                if revives >= 1 or teleports >= 2:
                    return int(self.frames[fi][0])
            prev_map = cur_map
        return next_fe

    def _current_round_start_tick(self, tick: int) -> int:
        if not self._round_start_ticks:
            return 0
        pos = bisect.bisect_right(self._round_start_ticks, tick) - 1
        return self._round_start_ticks[pos] if pos >= 0 else 0

    def _skip_freezetime_enabled(self) -> bool:
        return self._lock_round_lead_auto or self._lock_round_lead < float(PLAYER_LOCK_ROUND_LEAD_MAX)

    def _round_freeze_window(self, ri: int) -> tuple[int, int]:
        r = self.rounds[ri]
        freeze_end = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
        max_lead = int(round(PLAYER_LOCK_ROUND_LEAD_MAX * self.tickrate))
        freeze_start = max(1, freeze_end - max_lead)
        if ri > 0:
            prev_nrs = self._round_next_starts[ri - 1] if (ri - 1) < len(self._round_next_starts) else None
            if prev_nrs is not None and prev_nrs < freeze_end:
                freeze_start = max(freeze_start, prev_nrs)
            else:
                freeze_start = max(freeze_start, int(self.rounds[ri - 1]["end_tick"]) + 32)
        return (freeze_start, freeze_end)

    def _round_auto_voice_pidxs(self, ri: int, freeze_end: int) -> set[int]:
        mode = str(self.cfg.get("voice_mode", "team"))
        if mode == "off":
            return set()
        if self._voice_solo:
            return set(self._voice_solo)
        if mode == "all":
            return {int(p["idx"]) for p in self.players} - self._voice_muted
        ref_idx = self._lock_target_idx if (self._lock_enabled and self._lock_target_idx is not None) else self.pov_idx
        team_pidxs: set[int] = set()
        if self.frames and self._frame_ticks:
            fi = min(bisect.bisect_left(self._frame_ticks, freeze_end), len(self.frames) - 1)
            p_states = self.frames[fi][2]
            ref_st = next((p for p in p_states if int(p[0]) == ref_idx), None)
            if ref_st is not None:
                ref_team = int(ref_st[5])
                team_pidxs = {int(p[0]) for p in p_states if int(p[5]) == ref_team}
        if not team_pidxs:
            ref_pl = next((p for p in self.players if int(p.get("idx", -1)) == ref_idx), None)
            ref_team = int(ref_pl.get("init_team", 0)) if ref_pl else 0
            if ref_team in (2, 3):
                team_pidxs = {int(p["idx"]) for p in self.players if int(p.get("init_team", 0)) == ref_team}
        team_pidxs.add(ref_idx)
        return team_pidxs - self._voice_muted

    def _compute_round_entry_tick(self, ri: int) -> int:
        freeze_start, freeze_end = self._round_freeze_window(ri)
        if not self._lock_round_lead_auto:
            lead = int(round(self._lock_round_lead * self.tickrate))
            return max(freeze_start, freeze_end - lead)
        fallback_lead = int(round(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC * self.tickrate))
        fallback_entry = max(freeze_start, freeze_end - fallback_lead)
        if not self.has_voice or not self.voice_intervals or freeze_start >= freeze_end:
            return fallback_entry
        eligible = self._round_auto_voice_pidxs(ri, freeze_end)
        if not eligible:
            return fallback_entry
        carry_min_ticks = int(round(0.5 * self.tickrate))
        first_voice: int | None = None
        for p_idx in eligible:
            if not (0 <= p_idx < len(self.voice_intervals)) or p_idx >= len(self._voice_starts):
                continue
            starts = self._voice_starts[p_idx]
            if not starts:
                continue
            p_ivs = self.voice_intervals[p_idx]
            pos = bisect.bisect_left(starts, freeze_start)
            if pos > 0 and int(p_ivs[pos - 1][1]) >= freeze_start + carry_min_ticks:
                return freeze_start
            if pos < len(starts):
                v_start = int(starts[pos])
                if v_start < freeze_end and (first_voice is None or v_start < first_voice):
                    first_voice = v_start
        if first_voice is None:
            return fallback_entry
        pre_ticks = int(round(PLAYER_LOCK_ROUND_LEAD_VOICE_PRE_SEC * self.tickrate))
        return max(freeze_start, first_voice - pre_ticks)

    def _round_entry_tick(self, ri: int) -> int:
        if ri < 0 or ri >= len(self.rounds):
            return 1
        if self._lock_round_lead_auto:
            ref_idx = self._lock_target_idx if (self._lock_enabled and self._lock_target_idx is not None) else self.pov_idx
            cache_key: tuple = (
                True,
                ref_idx,
                str(self.cfg.get("voice_mode", "team")),
                frozenset(self._voice_muted),
                frozenset(self._voice_solo),
                len(self.rounds),
            )
        else:
            cache_key = (False, self._lock_round_lead, len(self.rounds))
        if self._round_entry_cache_key != cache_key or len(self._round_entry_cache) != len(self.rounds):
            self._round_entry_cache = [self._compute_round_entry_tick(i) for i in range(len(self.rounds))]
            self._round_entry_cache_key = cache_key
        return self._round_entry_cache[ri]

    def _round_lead_sec(self, ri: int) -> float:
        if not self._lock_round_lead_auto:
            return self._lock_round_lead
        if ri < 0 or ri >= len(self.rounds):
            return float(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC)
        freeze_end = int(self.rounds[ri].get("freeze_end_tick", int(self.rounds[ri]["start_tick"]) + 192))
        return max(0.0, (freeze_end - self._round_entry_tick(ri)) / max(1.0, self.tickrate))

    def _jump_locked_to(
        self,
        target_tick: int,
        now: float | None = None,
        obs_slots: dict[str, int] | None = None,
        p_names: dict[str, str] | None = None,
    ) -> bool:
        if now is None:
            now = time.monotonic()
        tick_i = max(1, int(target_tick))
        cmds = [f"demo_gototick {tick_i}", "demo_resume"]
        if self._lock_enabled and self._lock_target_idx is not None:
            if obs_slots is None or p_names is None:
                with self.sync_state.lock:
                    if obs_slots is None:
                        obs_slots = dict(self.sync_state.gsi_observer_slots)
                    if p_names is None:
                        p_names = dict(self.sync_state.gsi_player_names)
            spec_cmd = self._build_spec_player_cmd(obs_slots, p_names, 0)
            cmds.append("spec_autodirector 0")
            if self._lock_target_accid is not None:
                cmds.append(f"spec_lock_to_accountid {self._lock_target_accid}")
            if spec_cmd:
                cmds.append(spec_cmd)
            cmds.append("spec_mode 2")
        sent = bool(self.netcon.send_cmd("; ".join(cmds)))
        if not sent:
            self._last_jump_status = "disconnected"
            return False
        self._last_jump_status = "ok"
        self._lock_pending_target_tick = target_tick
        self._lock_jump_sent_ts = now
        self._lock_jump_cooldown_until = now + 3.0
        self._lock_last_enforce_ts = 0.0
        self._lock_final_spec_sid = ""
        self._lock_final_spec_attempt = 0
        self._lock_final_pause_cancelled = False
        self._lock_final_paused = False
        self._final_pause_shown_key = None
        return True

    def locked_kill_count(self) -> int:
        return len(self._lock_kills) if (self._lock_enabled and self._lock_target_idx is not None) else 0

    def _effective_display_tick(self, now: float | None = None) -> int:
        if now is None:
            now = time.monotonic()
        cur_tick = int(round(self._exact_tick))
        pending = self._lock_pending_target_tick
        if pending is not None and now < self._lock_jump_cooldown_until:
            arrived = self._pos_match_ts > self._lock_jump_sent_ts and (pending - 96) <= cur_tick <= (pending + 450)
            if not arrived:
                return pending
        return cur_tick

    def current_round_info(self) -> tuple[int, int] | None:
        if not self.rounds:
            return None
        n_rounds = len(self.rounds)
        base_tick = self._effective_display_tick()
        post_round_ticks = int(round(5.0 * self.tickrate))
        cur_ri = 0
        for i in range(1, n_rounds):
            prev_end = int(self.rounds[i - 1]["end_tick"])
            entry_i = self._round_entry_tick(i)
            next_rs = self._round_next_starts[i - 1] if (i - 1) < len(self._round_next_starts) else None
            if next_rs is not None:
                boundary = min(entry_i, next_rs)
            else:
                boundary = max(prev_end + 1, min(entry_i - 64, prev_end + post_round_ticks))
            if base_tick >= boundary:
                cur_ri = i
            else:
                break
        return (cur_ri + 1, n_rounds)

    def current_locked_kill_info(self) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None:
            return None
        kills = self._lock_kills
        total = len(kills)
        if total == 0:
            return (0, 0)
        now = time.monotonic()
        base_tick = self._effective_display_tick(now)
        lead_ticks = int(round(PLAYER_LOCK_KILL_LEAD_SEC * self.tickrate))
        ki = self._lock_last_kill_idx
        ki_in_lead = (
            ki is not None
            and 0 <= ki < total
            and base_tick < kills[ki]
            and (
                (self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until)
                or (kills[ki] - lead_ticks - 96 <= base_tick)
            )
        )
        if ki_in_lead:
            return (ki + 1, total)
        return (bisect.bisect_right(kills, base_tick), total)

    def jump_locked_round(self, delta: int) -> tuple[int, int] | None:
        if not self.rounds:
            self._last_jump_status = "no_rounds"
            return None
        if delta == 0:
            self._last_jump_status = "ok"
            return None
        n_rounds = len(self.rounds)
        now = time.monotonic()
        if self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until:
            base_tick = self._lock_pending_target_tick
        else:
            base_tick = int(round(self._exact_tick))
        if base_tick < self._round_entry_tick(0) - 32:
            cur_ri = -1
        else:
            cur_ri = 0
            for i in range(n_rounds):
                if self._round_entry_tick(i) <= base_tick + 32:
                    cur_ri = i
                else:
                    break
        if delta > 0 and cur_ri >= n_rounds - 1:
            self._last_jump_status = "at_last"
            return None
        if delta < 0 and cur_ri <= 0:
            self._last_jump_status = "at_first"
            return None
        target_ri = max(0, min(n_rounds - 1, cur_ri + delta))
        target_tick = self._round_entry_tick(target_ri)
        if not self._jump_locked_to(target_tick, now):
            return None
        self._lock_last_kill_idx = None
        self._on_manual_seek(target_tick)
        return (target_ri + 1, n_rounds)

    def _jump_to_locked_kill_index(self, target_ki: int, now: float) -> tuple[int, int] | None:
        kills = self._lock_kills
        lead_ticks = int(round(PLAYER_LOCK_KILL_LEAD_SEC * self.tickrate))
        k_tick = kills[target_ki]
        target_tick = max(1, k_tick - lead_ticks)
        for ri, r in enumerate(self.rounds):
            nrs = self._round_next_starts[ri] if ri < len(self._round_next_starts) else None
            upper = max(int(r["end_tick"]) + 192, nrs - 1) if nrs is not None else int(r["end_tick"]) + 192
            if int(r["start_tick"]) - 320 <= k_tick <= upper:
                if ri > 0:
                    target_tick = max(target_tick, int(self.rounds[ri - 1]["end_tick"]) + 32)
                break
        if not self._jump_locked_to(target_tick, now):
            return None
        self._lock_last_kill_idx = target_ki
        self._on_manual_seek(target_tick)
        return (target_ki + 1, len(kills))

    def jump_to_locked_kill(self, kill_num_1based: int) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None or not self._lock_kills:
            self._last_jump_status = "no_kill"
            return None
        target_ki = max(0, min(len(self._lock_kills) - 1, int(kill_num_1based) - 1))
        return self._jump_to_locked_kill_index(target_ki, time.monotonic())

    def jump_locked_kill(self, delta: int) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None or not self._lock_kills:
            self._last_jump_status = "no_kill"
            return None
        if delta == 0:
            self._last_jump_status = "ok"
            return None
        now = time.monotonic()
        kills = self._lock_kills
        lead_ticks = int(round(PLAYER_LOCK_KILL_LEAD_SEC * self.tickrate))
        cur_tick = int(round(self._exact_tick))
        ki = self._lock_last_kill_idx
        ki_active = (
            ki is not None
            and 0 <= ki < len(kills)
            and (
                (self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until)
                or (kills[ki] - lead_ticks - 96 <= cur_tick <= kills[ki] + 64)
            )
        )
        if ki_active:
            target_ki = ki + delta
            if target_ki < 0 or target_ki >= len(kills):
                self._last_jump_status = "no_kill"
                return None
        elif delta > 0:
            pos = bisect.bisect_right(kills, cur_tick + 32) + (delta - 1)
            if pos >= len(kills):
                self._last_jump_status = "no_kill"
                return None
            target_ki = pos
        else:
            pos = bisect.bisect_left(kills, cur_tick - 32) + delta
            if pos < 0:
                self._last_jump_status = "no_kill"
                return None
            target_ki = pos

        return self._jump_to_locked_kill_index(target_ki, now)

    def set_player_lock(
        self,
        enabled: bool,
        target_sid: str = "",
        death_delay_sec: float | None = None,
        round_lead: str | int | float | None = None,
        save_skip: bool | None = None,
        enemy_save_skip: bool | None = None,
        halftime_skip: bool | None = None,
    ):
        prev_enabled = self._lock_enabled
        prev_sid = self._lock_target_sid
        prev_lead_pair = (self._lock_round_lead_auto, self._lock_round_lead)

        want_enabled = bool(enabled)
        self._lock_target_sid = str(target_sid or "") if want_enabled else ""
        if death_delay_sec is not None:
            self._lock_death_delay = max(
                float(PLAYER_LOCK_DEATH_DELAY_MIN),
                min(float(PLAYER_LOCK_DEATH_DELAY_MAX), float(death_delay_sec)),
            )
        if save_skip is not None:
            self._lock_save_skip = bool(save_skip)
        if enemy_save_skip is not None:
            self._lock_enemy_save_skip = bool(enemy_save_skip)
        if halftime_skip is not None:
            self._halftime_skip = bool(halftime_skip)
        if round_lead is not None:
            norm_lead = _normalize_round_lead(round_lead)
            self._lock_round_lead_auto = norm_lead == PLAYER_LOCK_ROUND_LEAD_AUTO
            self._lock_round_lead = (
                float(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC)
                if self._lock_round_lead_auto
                else float(norm_lead)
            )
        if (self._lock_round_lead_auto, self._lock_round_lead) != prev_lead_pair:
            self._round_entry_cache_key = None

        target_changed = self._lock_target_sid != prev_sid
        if target_changed or (want_enabled and not prev_enabled) or (want_enabled and not self._lock_rounds and bool(self._lock_target_sid)):
            self._rebuild_lock_schedule()

        self._lock_enabled = bool(want_enabled and self._lock_target_idx is not None)
        enabled_changed = self._lock_enabled != prev_enabled

        if target_changed or enabled_changed:
            self._lock_last_enforce_ts = 0.0
            self._lock_last_mode_ts = 0.0
            if self._lock_enabled and self._lock_target_idx is not None:
                if self.pov_idx != self._lock_target_idx:
                    self.pov_idx = self._lock_target_idx
                    self._reset_trueview_live_state(clear_detected=False)
                self._last_frame_floor = -1
                if self.frames:
                    cur_floor = max(0, min(len(self.frames) - 1, int(self.exact_frame)))
                    self._update_last_seen_and_deaths(cur_floor)
                self._sync_voice_cvars(in_menu=self._last_voice_in_menu)
                self._refresh_hud_overlays(force=True)
                self.update()
                with self.sync_state.lock:
                    obs_slots = dict(self.sync_state.gsi_observer_slots)
                    p_names = dict(self.sync_state.gsi_player_names)
                spec_cmd = self._build_spec_player_cmd(obs_slots, p_names, 0)
                cmds = ["spec_autodirector 0"]
                if self._lock_target_accid is not None:
                    cmds.append(f"spec_lock_to_accountid {self._lock_target_accid}")
                if spec_cmd:
                    cmds.append(spec_cmd)
                cmds.append("spec_mode 2")
                self.netcon.send_cmd("; ".join(cmds))
            elif prev_enabled:
                self.netcon.send_cmd("spec_lock_to_accountid 0")
        elif self._lock_enabled and self._lock_target_idx is not None:
            self._refresh_hud_overlays(force=True)
            self.update()

    def _build_spec_cmd_for(
        self,
        target_sid: str,
        target_name: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        attempt: int,
    ) -> str:
        cname = self._sanitize_spec_name(p_names.get(target_sid, "")) or self._sanitize_spec_name(target_name)
        slot = obs_slots.get(target_sid)
        strat = attempt % 3
        if strat == 0 or slot is None:
            if cname:
                return f'spec_player "{cname}"'
            if slot is not None:
                return f"spec_player {10 if slot == 0 else slot}"
            return ""
        if strat == 1:
            return f"spec_player {10 if slot == 0 else slot}"
        return f"spec_player {slot}"

    def _build_spec_player_cmd(self, obs_slots: dict[str, int], p_names: dict[str, str], attempt: int) -> str:
        return self._build_spec_cmd_for(self._lock_target_sid, self._lock_target_name, obs_slots, p_names, attempt)

    def _pick_alive_teammate(
        self,
        fi: int,
        pov_team: int,
        priority_sids: list[str],
        current_sid: str = "",
    ) -> tuple[str, int | None, str] | None:
        if not self.frames or not (0 <= fi < len(self.frames)) or pov_team not in (2, 3):
            return None
        alive_by_sid: dict[str, str] = {}
        for p in self.frames[fi][2]:
            pid, tm, al = int(p[0]), int(p[5]), int(p[6])
            if pid == self._lock_target_idx or al != 1 or tm != pov_team:
                continue
            pl = next((item for item in self.players if int(item.get("idx", -1)) == pid), None)
            if pl is None:
                continue
            sid = str(pl.get("steamid", ""))
            if sid:
                alive_by_sid[sid] = str(pl.get("name", ""))
        if not alive_by_sid:
            return None
        chosen_sid = current_sid if current_sid in alive_by_sid else ""
        if not chosen_sid:
            chosen_sid = next((s for s in priority_sids if s in alive_by_sid), "")
        if not chosen_sid:
            chosen_sid = next(iter(alive_by_sid))
        accid = _steamid64_to_accountid(chosen_sid)
        return (chosen_sid, accid, alive_by_sid[chosen_sid])

    def _is_enemy_sid(self, sid: str, fi: int, pov_team: int) -> bool:
        if not sid or pov_team not in (2, 3) or not self.frames or not (0 <= fi < len(self.frames)):
            return False
        idx = self.sid_to_idx.get(sid)
        if idx is None:
            return False
        pst = next((p for p in self.frames[fi][2] if int(p[0]) == idx), None)
        return bool(pst is not None and int(pst[5]) != pov_team)

    def _enforce_teammate_spec(
        self,
        now: float,
        fi: int,
        pov_team: int,
        priority_sids: list[str],
        obs_sid: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        only_if_enemy: bool = False,
    ):
        picked = self._pick_alive_teammate(fi, pov_team, priority_sids, self._lock_final_spec_sid)
        if picked is None:
            self._lock_final_spec_sid = ""
            return
        if only_if_enemy and not self._is_enemy_sid(obs_sid, fi, pov_team):
            return
        tm_sid, tm_accid, tm_name = picked
        self._lock_final_spec_sid = tm_sid
        if obs_sid != tm_sid:
            if now - self._lock_last_enforce_ts >= 0.15:
                spec_cmd = self._build_spec_cmd_for(tm_sid, tm_name, obs_slots, p_names, self._lock_final_spec_attempt)
                cmds = ["spec_autodirector 0"]
                cmds.append(f"spec_lock_to_accountid {tm_accid if tm_accid is not None else 0}")
                if spec_cmd:
                    cmds.append(spec_cmd)
                cmds.append("spec_mode 2")
                self.netcon.send_cmd("; ".join(cmds))
                self._lock_last_enforce_ts = now
                self._lock_last_mode_ts = now
                self._lock_final_spec_attempt += 1
        else:
            self._lock_final_spec_attempt = 0
            if now - self._lock_last_mode_ts >= 0.25:
                self.netcon.send_cmd("spec_mode 2")
                self._lock_last_mode_ts = now

    def _find_lock_round_index(self, cur_tick: int) -> int:
        ri = 0
        for idx_r, item in enumerate(self._lock_rounds):
            round_floor = min(item[0], self._round_entry_tick(idx_r)) - 64
            if round_floor <= cur_tick:
                ri = idx_r
            else:
                break
        return ri

    def _clear_skip_banner(self):
        self.next_round_overlay.active_skip = None
        self._hud_paint_sigs.pop("next_round_enabled", None)
        if not self.calib_mode and self.next_round_overlay.isVisible():
            self.next_round_overlay.hide()

    def _on_manual_seek(self, new_tick: int, *, clear_pending: bool = False):
        if clear_pending:
            self._lock_pending_target_tick = None
        self._lock_auto_jumped_target = None
        self._lock_auto_jump_retries = 0
        self._death_skip_shown_key = None
        self._final_pause_shown_key = None
        self._skip_cancel_active_id = None
        self._skip_cancel_prev_down.clear()

        cur_ri = self._find_lock_round_index(new_tick) if self._lock_rounds else -1
        delay_ticks = int(round(self._lock_death_delay * self.tickrate))

        # Reconcile death skip cancellations; guard against silent skip past deadline.
        new_cancelled_death: set[tuple[int, int]] = {
            (ri, dt)
            for ri, dt in self._lock_cancelled_death_skips
            if ri == cur_ri and new_tick >= dt + delay_ticks
        }
        if 0 <= cur_ri < len(self._lock_rounds):
            _, _, d_tick, ever_alive, _ = self._lock_rounds[cur_ri]
            if ever_alive and d_tick is not None and new_tick >= int(d_tick) + delay_ticks:
                new_cancelled_death.add((cur_ri, int(d_tick)))
        self._lock_cancelled_death_skips = new_cancelled_death

        # Reconcile save/enemy save skip cancellations; guard against silent skip past exec_t.
        save_exec_by_key: dict[tuple[int, int], int] = {
            (cur_ri, trig): exec_t
            for trig, exec_t, _, _, _ in self._lock_save_segments.get(cur_ri, ())
        }
        new_cancelled_save: set[tuple[int, int]] = {
            key
            for key in self._lock_cancelled_save_skips
            if key in save_exec_by_key and new_tick >= save_exec_by_key[key]
        }
        for key, exec_t in save_exec_by_key.items():
            if new_tick >= exec_t:
                new_cancelled_save.add(key)
        self._lock_cancelled_save_skips = new_cancelled_save

        # Reconcile halftime skip cancellations; guard against silent skip past exec_t.
        new_cancelled_ht: set[int] = {
            ri
            for ri in self._cancelled_halftime_skips
            if ri in self._halftime_segments
            and self._halftime_segments[ri][1] <= new_tick < self._halftime_segments[ri][2]
        }
        for ri, (_, exec_t, next_rs) in self._halftime_segments.items():
            if exec_t <= new_tick < next_rs:
                new_cancelled_ht.add(ri)
        self._cancelled_halftime_skips = new_cancelled_ht

        # Reconcile final match-end pause state.
        fin = self._lock_final_round_info
        if fin is not None:
            fin_dt = int(fin["death_tick"])
            if cur_ri != fin["ri"] or new_tick < fin_dt + delay_ticks:
                self._lock_final_pause_cancelled = False
                self._lock_final_paused = False
            elif new_tick >= fin_dt + delay_ticks:
                self._lock_final_pause_cancelled = True

    def _advance_pending_auto_jump_state(self, cur_tick: int, now: float) -> bool:
        if self._lock_pending_target_tick is not None:
            pending = self._lock_pending_target_tick
            if (pending - 96) <= cur_tick <= (pending + 450):
                self._lock_pending_target_tick = None
                self._lock_last_enforce_ts = 0.0
                self._lock_auto_jumped_target = None
                self._lock_auto_jump_retries = 0
            elif now < self._lock_jump_cooldown_until + 2.5:
                return False
            else:
                self._lock_pending_target_tick = None

        if self._lock_auto_jumped_target is not None and (
            cur_tick >= self._lock_auto_jumped_target + 128 or cur_tick < self._lock_auto_jumped_target - 5000
        ):
            self._lock_auto_jumped_target = None
            self._lock_auto_jump_retries = 0
        return True

    def _trigger_auto_jump(
        self,
        target_tick: int,
        now: float,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        in_freeze_lead: bool = False,
    ) -> bool:
        is_retry = target_tick == self._lock_auto_jumped_target
        if is_retry:
            if (
                self._lock_pending_target_tick is not None
                or self._lock_auto_jump_retries >= 1
                or (now - self._lock_auto_jumped_ts) < max(5.0, self._lock_death_delay + 2.0)
                or in_freeze_lead
            ):
                return False
        if not self._jump_locked_to(target_tick, now, obs_slots, p_names):
            return False
        if is_retry:
            self._lock_auto_jump_retries += 1
        else:
            self._lock_auto_jumped_target = target_tick
            self._lock_auto_jump_retries = 0
        self._lock_auto_jumped_ts = now
        self._lock_last_kill_idx = None
        return True

    def _compute_smoothstep_fade(
        self, elapsed_ticks: float, total_ticks: float, shown_ts: float, now: float
    ) -> tuple[float, float, float]:
        tr = max(1.0, self.tickrate)
        progress = max(0.0, min(1.0, elapsed_ticks / total_ticks))
        rem_sec = max(0.0, (total_ticks - elapsed_ticks) / tr)
        elapsed_sec = elapsed_ticks / tr
        fade_sec = min(float(DEATH_SKIP_FADE_IN_SEC), max(0.25, float(self._lock_death_delay) * 0.45))
        wall_elapsed = max(0.0, now - shown_ts)
        vis_elapsed = min(elapsed_sec, wall_elapsed) if self._is_playing else elapsed_sec
        t_fade = max(0.0, min(1.0, vis_elapsed / max(0.05, fade_sec)))
        fade_alpha = t_fade * t_fade * (3.0 - 2.0 * t_fade)
        return (progress, rem_sec, fade_alpha)

    def _compute_fade_countdown(
        self, trig: int, exec_t: int, fade_sec: float, count_sec: float
    ) -> tuple[float, float, float]:
        tr = max(1.0, self.tickrate)
        elapsed_sec = (self._exact_tick - float(trig)) / tr
        if elapsed_sec < fade_sec:
            t_fade = max(0.0, min(1.0, elapsed_sec / max(0.05, fade_sec)))
            fade_alpha = 1.0 - (1.0 - t_fade) * (1.0 - t_fade)
            return (0.0, count_sec, fade_alpha)
        cd_elapsed = elapsed_sec - fade_sec
        progress = max(0.0, min(1.0, cd_elapsed / max(0.1, count_sec)))
        rem_sec = max(0.0, (float(exec_t) - self._exact_tick) / tr)
        return (progress, rem_sec, 1.0)

    def _update_player_lock(
        self,
        now: float,
        gsi_ok: bool,
        activity: str,
        obs_sid: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        gsi_phase: str = "",
        gsi_phase_ends_in: float = -1.0,
        gsi_phase_fresh: bool = False,
    ):
        if not self._lock_enabled or self._lock_target_idx is None or not gsi_ok or activity == "menu" or not self.frames:
            return
        fi = max(0, min(len(self.frames) - 1, int(self.exact_frame)))
        pst = next((p for p in self.frames[fi][2] if p[0] == self._lock_target_idx), None)
        target_alive_now = bool(pst and pst[6] == 1)

        if target_alive_now and not self.calib_mode:
            self._lock_final_spec_sid = ""
            if obs_sid != self._lock_target_sid:
                if now - self._lock_last_enforce_ts >= 0.12:
                    spec_cmd = self._build_spec_player_cmd(obs_slots, p_names, self._lock_spec_attempt)
                    cmds = ["spec_autodirector 0"]
                    if self._lock_spec_attempt == 0 and self._lock_target_accid is not None:
                        cmds.append(f"spec_lock_to_accountid {self._lock_target_accid}")
                    if spec_cmd:
                        cmds.append(spec_cmd)
                    cmds.append("spec_mode 2")
                    self.netcon.send_cmd("; ".join(cmds))
                    self._lock_last_enforce_ts = now
                    self._lock_last_mode_ts = now
                    self._lock_spec_attempt += 1
            else:
                self._lock_spec_attempt = 0
                if now - self._lock_last_mode_ts >= 0.25:
                    self.netcon.send_cmd("spec_mode 2")
                    self._lock_last_mode_ts = now

        if not self._is_playing or self.calib_mode or not self._lock_rounds:
            return

        cur_tick = int(round(self._exact_tick))
        if not self._advance_pending_auto_jump_state(cur_tick, now):
            return

        if now < self._lock_jump_cooldown_until:
            return

        skip_freezetime = self._skip_freezetime_enabled()

        def _in_freeze_lead(target_ri: int, pad: float = 1.5) -> bool:
            return (
                gsi_phase_fresh
                and gsi_phase == "freezetime"
                and 0.0 <= gsi_phase_ends_in <= (self._round_lead_sec(target_ri) + pad)
            )

        jump_target: int | None = None
        jump_target_ri: int | None = None
        first_entry = self._round_entry_tick(0)
        if skip_freezetime and cur_tick < first_entry - 192:
            if not _in_freeze_lead(0, 1.5):
                jump_target = first_entry
                jump_target_ri = 0
        else:
            ri = self._find_lock_round_index(cur_tick)
            r_start, r_end, death_tick, ever_alive, next_round_start = self._lock_rounds[ri]
            if ri + 1 < len(self._lock_rounds):
                next_ri = ri + 1
                next_entry = self._round_entry_tick(next_ri)
                in_next_freeze_lead = _in_freeze_lead(next_ri, 1.5)
                delay_ticks = int(round(self._lock_death_delay * self.tickrate))
                death_target, death_is_ht, death_raw_end = self._round_post_skip_target(ri)
                if not ever_alive and cur_tick >= r_start + 64:
                    if death_is_ht:
                        if cur_tick < death_raw_end and (death_target - cur_tick) > 128:
                            jump_target = death_target
                            jump_target_ri = None
                    else:
                        jump_target = next_entry
                        jump_target_ri = next_ri
                elif (
                    (death_is_ht or not in_next_freeze_lead)
                    and death_tick is not None
                    and (ri, int(death_tick)) not in self._lock_cancelled_death_skips
                    and cur_tick >= death_tick + delay_ticks
                    and (not death_is_ht or cur_tick < death_raw_end)
                    and (death_target - cur_tick) > 128
                ):
                    jump_target = death_target
                    jump_target_ri = None if death_is_ht else next_ri
                elif (
                    skip_freezetime
                    and not in_next_freeze_lead
                    and next_round_start is not None
                    and cur_tick >= next_round_start + 16
                    and (next_entry - cur_tick) > 160
                ):
                    jump_target = next_entry
                    jump_target_ri = next_ri

            if jump_target is None and (self._lock_save_skip or self._lock_enemy_save_skip) and target_alive_now:
                for trig, exec_t, raw_target, kind, source in self._lock_save_segments.get(ri, ()):
                    if (source == "self" and not self._lock_save_skip) or (
                        source == "enemy" and not self._lock_enemy_save_skip
                    ):
                        continue
                    if (ri, trig) in self._lock_cancelled_save_skips or cur_tick < exec_t:
                        continue
                    if kind == "next_round":
                        if ri + 1 >= len(self._lock_rounds):
                            continue
                        dest_t, dest_is_ht, dest_raw_end = self._round_post_skip_target(ri)
                        if dest_is_ht:
                            if cur_tick >= dest_raw_end:
                                continue
                            dest_ri = None
                        else:
                            if _in_freeze_lead(ri + 1, 1.5):
                                continue
                            dest_ri = ri + 1
                    else:
                        dest_t = raw_target
                        dest_ri = ri
                    if (dest_t - cur_tick) > 128:
                        jump_target = dest_t
                        jump_target_ri = dest_ri
                        break

            fin = self._lock_final_round_info
            if jump_target is None and fin is not None:
                if ri != fin["ri"] or cur_tick < fin["death_tick"] - 64:
                    self._lock_final_spec_sid = ""
                    self._lock_final_paused = False
                    self._lock_final_pause_cancelled = False
                elif not target_alive_now and cur_tick >= fin["death_tick"]:
                    def _enforce_final(only_if_enemy: bool):
                        self._enforce_teammate_spec(
                            now,
                            fi,
                            fin["pov_team"],
                            fin["priority_sids"],
                            obs_sid,
                            obs_slots,
                            p_names,
                            only_if_enemy=only_if_enemy,
                        )

                    elapsed_sec = (self._exact_tick - float(fin["death_tick"])) / max(1.0, self.tickrate)
                    if fin["won"]:
                        _enforce_final(only_if_enemy=(elapsed_sec < 2.5))
                    elif not self._lock_final_pause_cancelled and not self._lock_final_paused:
                        delay_ticks = int(round(self._lock_death_delay * self.tickrate))
                        _enforce_final(only_if_enemy=True)
                        if cur_tick >= fin["death_tick"] + delay_ticks:
                            if self.netcon.send_cmd("demo_pause"):
                                self._lock_final_paused = True
                                self._clear_skip_banner()
                    elif self._lock_final_pause_cancelled:
                        _enforce_final(only_if_enemy=False)

        if jump_target is not None:
            in_lead = jump_target_ri is not None and _in_freeze_lead(jump_target_ri, 2.0)
            self._trigger_auto_jump(jump_target, now, obs_slots, p_names, in_freeze_lead=in_lead)

    def _get_active_death_skip(self) -> tuple[int, int, float, float, float, str, str, tuple[int, int] | None, float] | None:
        if (
            not self._lock_enabled
            or self._lock_target_idx is None
            or not self._lock_rounds
            or not self.frames
            or self._lock_death_delay <= 0.0
        ):
            self._death_skip_shown_key = None
            return None
        if self._lock_pending_target_tick is not None:
            self._death_skip_shown_key = None
            return None
        cur_tick = int(round(self._exact_tick))
        ri = self._find_lock_round_index(cur_tick)
        if ri + 1 >= len(self._lock_rounds):
            self._death_skip_shown_key = None
            return None
        _, _, death_tick, ever_alive, _ = self._lock_rounds[ri]
        if not ever_alive or death_tick is None:
            self._death_skip_shown_key = None
            return None
        key = (ri, int(death_tick))
        if key in self._lock_cancelled_death_skips:
            self._death_skip_shown_key = None
            return None
        next_ri = ri + 1
        target_tick, is_ht, raw_end = self._round_post_skip_target(ri)
        if self._lock_auto_jumped_target == target_tick:
            self._death_skip_shown_key = None
            return None
        tr = max(1.0, self.tickrate)
        total_ticks = max(1.0, self._lock_death_delay * tr)
        elapsed_ticks = self._exact_tick - float(death_tick)
        if (
            elapsed_ticks < 0.0
            or elapsed_ticks >= total_ticks
            or (target_tick - cur_tick) <= 128
            or (is_ht and (cur_tick >= raw_end or (target_tick - int(round(death_tick + total_ticks))) <= 128))
        ):
            self._death_skip_shown_key = None
            return None
        now = time.monotonic()
        if self._death_skip_shown_key != key:
            self._death_skip_shown_key = key
            self._death_skip_shown_ts = now
        progress, rem_sec, fade_alpha = self._compute_smoothstep_fade(
            elapsed_ticks, total_ticks, self._death_skip_shown_ts, now
        )
        label = "Halftime" if is_ht else "Next Round"
        target_ri = ri if is_ht else next_ri
        return (target_ri, target_tick, progress, rem_sec, float(self._lock_death_delay), "death_skip", label, key, fade_alpha)

    def _get_active_final_pause(self) -> tuple[int, int, float, float, float, str, str, tuple[int, int] | None, float] | None:
        fin = self._lock_final_round_info
        if (
            not self._lock_enabled
            or fin is None
            or fin.get("won", True)
            or self._lock_final_pause_cancelled
            or self._lock_final_paused
            or self._lock_death_delay <= 0.0
            or not self.frames
            or self._lock_pending_target_tick is not None
        ):
            self._final_pause_shown_key = None
            return None
        cur_tick = int(round(self._exact_tick))
        ri = self._find_lock_round_index(cur_tick)
        if ri != fin["ri"]:
            self._final_pause_shown_key = None
            return None
        death_tick = int(fin["death_tick"])
        tr = max(1.0, self.tickrate)
        total_ticks = max(1.0, self._lock_death_delay * tr)
        elapsed_ticks = self._exact_tick - float(death_tick)
        if elapsed_ticks < 0.0 or elapsed_ticks >= total_ticks:
            self._final_pause_shown_key = None
            return None
        key = (ri, death_tick)
        now = time.monotonic()
        if self._final_pause_shown_key != key:
            self._final_pause_shown_key = key
            self._final_pause_shown_ts = now
        progress, rem_sec, fade_alpha = self._compute_smoothstep_fade(
            elapsed_ticks, total_ticks, self._final_pause_shown_ts, now
        )
        return (ri, death_tick, progress, rem_sec, float(self._lock_death_delay), "match_end_pause", "Pausing Demo", None, fade_alpha)

    def cancel_final_pause_now(self):
        self._lock_final_pause_cancelled = True
        self._clear_skip_banner()

    def _get_active_save_skip(self) -> tuple[int, int, float, float, float, str, str, tuple[int, int] | None, float] | None:
        if (
            not self._lock_enabled
            or not (self._lock_save_skip or self._lock_enemy_save_skip)
            or self._lock_target_idx is None
            or not self._lock_rounds
            or not self.frames
        ):
            return None
        if self._lock_pending_target_tick is not None:
            return None
        cur_tick = int(round(self._exact_tick))
        ri = self._find_lock_round_index(cur_tick)
        segs = self._lock_save_segments.get(ri)
        if not segs:
            return None
        fade_sec = float(SAVE_SKIP_FADE_IN_SEC)
        count_sec = float(SAVE_SKIP_COUNTDOWN_SEC)
        for trig, exec_t, raw_target, kind, source in segs:
            if (source == "self" and not self._lock_save_skip) or (
                source == "enemy" and not self._lock_enemy_save_skip
            ):
                continue
            if (ri, trig) in self._lock_cancelled_save_skips:
                continue
            if not (trig <= self._exact_tick < exec_t):
                continue
            if kind == "next_round":
                if ri + 1 >= len(self._lock_rounds):
                    continue
                target_tick, is_ht, raw_end = self._round_post_skip_target(ri)
                if is_ht and (cur_tick >= raw_end or (target_tick - exec_t) <= 128):
                    continue
                target_ri = ri if is_ht else ri + 1
                label = "Skip to Halftime" if is_ht else SAVE_SKIP_LABELS.get(kind, "Skip to Next Round")
            else:
                target_ri = ri
                target_tick = raw_target
                label = SAVE_SKIP_LABELS.get(kind, "Skip to Next Round")
            if self._lock_auto_jumped_target == target_tick or (target_tick - cur_tick) <= 128:
                continue
            progress, rem_sec, fade_alpha = self._compute_fade_countdown(trig, exec_t, fade_sec, count_sec)
            mode = "enemy_save_skip" if source == "enemy" else "save_skip"
            return (target_ri, target_tick, progress, rem_sec, count_sec, mode, label, (ri, trig), fade_alpha)
        return None

    def _build_halftime_scoreboard_targets(self):
        self._halftime_scoreboard_targets = {}
        if not self.rounds or not self._round_next_starts or not self.frames or not self._frame_ticks:
            return
        tr = max(1.0, self.tickrate)
        min_gap = int(round(HALFTIME_MIN_SWAP_GAP_SEC * tr))
        offset = int(round(HALFTIME_SCOREBOARD_OFFSET_SEC * tr))
        min_before_next = int(round(3.0 * tr))
        for ri in range(len(self.rounds) - 1):
            r = self.rounds[ri]
            next_r = self.rounds[ri + 1]
            raw_end = max(int(r["start_tick"]), int(r["end_tick"]) - 128)
            next_rs = self._round_next_starts[ri] if ri < len(self._round_next_starts) else None
            if next_rs is None or (int(next_rs) - raw_end) < min_gap:
                continue
            fe1 = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
            fe2 = int(next_r.get("freeze_end_tick", int(next_r["start_tick"]) + 192))
            fi1 = min(bisect.bisect_left(self._frame_ticks, fe1), len(self.frames) - 1)
            fi2 = min(bisect.bisect_left(self._frame_ticks, fe2), len(self.frames) - 1)
            t1 = {int(p[0]): int(p[5]) for p in self.frames[fi1][2] if int(p[5]) in (2, 3)}
            t2 = {int(p[0]): int(p[5]) for p in self.frames[fi2][2] if int(p[5]) in (2, 3)}
            common = [pid for pid in t1 if pid in t2]
            swapped = sum(1 for pid in common if t1[pid] != t2[pid])
            if len(common) < 2 or swapped < len(common) * 0.7:
                continue
            target = max(raw_end, min(raw_end + offset, int(next_rs) - min_before_next))
            self._halftime_scoreboard_targets[ri] = (raw_end, int(target))

    def _round_post_skip_target(self, ri: int) -> tuple[int, bool, int]:
        if ri in self._halftime_scoreboard_targets:
            raw_end, target = self._halftime_scoreboard_targets[ri]
            return (target, True, raw_end)
        return (self._round_entry_tick(ri + 1), False, 0)

    def _build_halftime_segments(self):
        self._halftime_segments = {}
        self._cancelled_halftime_skips = set()
        if not self.rounds or not self._round_next_starts:
            return
        tr = max(1.0, self.tickrate)
        min_gap = int(round(HALFTIME_MIN_GAP_SEC * tr))
        grace = int(round(HALFTIME_SKIP_GRACE_SEC * tr))
        cd = int(round((HALFTIME_SKIP_FADE_IN_SEC + HALFTIME_SKIP_COUNTDOWN_SEC) * tr))
        min_rem = int(round(HALFTIME_MIN_REMAINING_SEC * tr))
        for ri in range(len(self.rounds) - 1):
            r = self.rounds[ri]
            raw_end = max(int(r["start_tick"]), int(r["end_tick"]) - 128)
            next_rs = self._round_next_starts[ri] if ri < len(self._round_next_starts) else None
            if next_rs is None or (next_rs - raw_end) < min_gap:
                continue
            trig = raw_end + grace
            exec_t = trig + cd
            if (next_rs - exec_t) >= min_rem:
                self._halftime_segments[ri] = (trig, exec_t, int(next_rs))

    def _get_active_halftime_skip(
        self,
    ) -> tuple[int, int, float, float, float, str, str, tuple[int, int] | None, float] | None:
        if (
            not self._halftime_skip
            or not self._halftime_segments
            or not self.rounds
            or not self.frames
            or self._lock_pending_target_tick is not None
        ):
            return None
        cur_tick = int(round(self._exact_tick))
        fade_sec = float(HALFTIME_SKIP_FADE_IN_SEC)
        count_sec = float(HALFTIME_SKIP_COUNTDOWN_SEC)
        for ri, (trig, exec_t, _) in self._halftime_segments.items():
            if ri in self._cancelled_halftime_skips or ri + 1 >= len(self.rounds):
                continue
            if not (trig <= self._exact_tick < exec_t):
                continue
            target_ri = ri + 1
            target_tick = self._round_entry_tick(target_ri)
            if self._lock_auto_jumped_target == target_tick or (target_tick - cur_tick) <= 128:
                continue
            progress, rem_sec, fade_alpha = self._compute_fade_countdown(trig, exec_t, fade_sec, count_sec)
            return (target_ri, target_tick, progress, rem_sec, count_sec, "halftime_skip", "Skip to Next Round", (ri, trig), fade_alpha)
        return None

    def cancel_halftime_skip_now(self):
        info = self.next_round_overlay.active_skip or self._get_active_halftime_skip()
        if info is None or info[5] != "halftime_skip" or info[7] is None:
            return
        self._cancelled_halftime_skips.add(int(info[7][0]))
        self._clear_skip_banner()

    def _update_halftime_skip(
        self,
        now: float,
        gsi_ok: bool,
        activity: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
    ):
        if (
            not self._halftime_skip
            or not self._halftime_segments
            or not gsi_ok
            or activity == "menu"
            or not self._is_playing
            or self.calib_mode
            or not self.rounds
            or not self.frames
        ):
            return
        cur_tick = int(round(self._exact_tick))
        lock_advancing = bool(self._lock_enabled and self._lock_target_idx is not None and self._lock_rounds)
        if not lock_advancing and not self._advance_pending_auto_jump_state(cur_tick, now):
            return
        if self._lock_pending_target_tick is not None or now < self._lock_jump_cooldown_until:
            return
        for ri, (_, exec_t, next_rs) in self._halftime_segments.items():
            if ri in self._cancelled_halftime_skips or ri + 1 >= len(self.rounds):
                continue
            if not (exec_t <= cur_tick < next_rs - 64):
                continue
            dest_t = self._round_entry_tick(ri + 1)
            if (dest_t - cur_tick) <= 128:
                continue
            self._trigger_auto_jump(dest_t, now, obs_slots, p_names)
            return

    def cancel_save_skip_now(self):
        info = self.next_round_overlay.active_skip or self._get_active_save_skip()
        if info is None or info[5] not in ("save_skip", "enemy_save_skip") or info[7] is None:
            return
        self._lock_cancelled_save_skips.add(info[7])
        self._clear_skip_banner()

    def cancel_death_skip_now(self):
        info = self.next_round_overlay.active_skip or self._get_active_death_skip()
        if info is None or info[5] != "death_skip" or info[7] is None:
            return
        self._lock_cancelled_death_skips.add(info[7])
        self._death_skip_shown_key = None
        self._clear_skip_banner()

    def _excluded_hotkey_specs(self) -> list[tuple[int, int]]:
        specs: list[tuple[int, int]] = []
        for cfg_key, fallback_vk in (("key_enemies", VK_F7), ("key_settings", VK_F8)):
            parsed = parse_hotkey(str(self.cfg.get(cfg_key, "")))
            specs.append(parsed if parsed is not None else (0, fallback_vk))
        return specs

    def _poll_skip_cancel_key(self, cs_rect):
        info = self.next_round_overlay.active_skip
        if self.calib_mode or info is None:
            self._skip_cancel_active_id = None
            self._skip_cancel_prev_down.clear()
            return
        cur_id = (info[5], info[0], info[1], info[7])
        ctrl_dn = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
        alt_dn = bool(user32.GetAsyncKeyState(0x12) & 0x8000)
        shift_dn = bool(user32.GetAsyncKeyState(0x10) & 0x8000)
        cur_mods = (MOD_CONTROL if ctrl_dn else 0) | (MOD_ALT if alt_dn else 0) | (MOD_SHIFT if shift_dn else 0)
        excluded_vks = {vk for mods, vk in self._excluded_hotkey_specs() if mods == cur_mods}
        down_now = {
            vk
            for vk in _SKIP_CANCEL_BASE_VKS
            if vk not in excluded_vks and (user32.GetAsyncKeyState(vk) & 0x8000)
        }
        if cur_id != self._skip_cancel_active_id:
            self._skip_cancel_active_id = cur_id
            self._skip_cancel_prev_down = down_now
            return
        newly_pressed = down_now - self._skip_cancel_prev_down
        self._skip_cancel_prev_down = down_now
        active_win = QApplication.activeWindow()
        overlay_focused = active_win is not None and active_win in (self, self.settings_win, *self._hud_overlays())
        focused = bool(cs_rect and cs_rect[4]) or overlay_focused
        if newly_pressed and focused:
            mode = info[5]
            if mode in ("save_skip", "enemy_save_skip"):
                self.cancel_save_skip_now()
            elif mode == "halftime_skip":
                self.cancel_halftime_skip_now()
            elif mode == "match_end_pause":
                self.cancel_final_pause_now()
            elif mode == "death_skip":
                self.cancel_death_skip_now()
            self._skip_cancel_active_id = None
            self._skip_cancel_prev_down.clear()

    def skip_death_wait_now(self) -> bool:
        info = self.next_round_overlay.active_skip or self._get_active_death_skip()
        if info is None:
            return False
        if info[5] == "match_end_pause":
            if not self.netcon.send_cmd("demo_pause"):
                return False
            self._lock_final_paused = True
            self._clear_skip_banner()
            return True
        next_entry = info[1]
        now = time.monotonic()
        if not self._jump_locked_to(next_entry, now):
            return False
        self._lock_auto_jumped_target = next_entry
        self._lock_auto_jumped_ts = now
        self._lock_auto_jump_retries = 0
        self._lock_last_kill_idx = None
        self._clear_skip_banner()
        return True

    def _init_demo_state(self, data: dict, radar_pixmap: QPixmap, lower_pixmap: QPixmap | None):
        self._is_preview = bool(data.get("is_preview", False))
        self.radar_pixmap = radar_pixmap
        self.lower_pixmap = lower_pixmap
        self._radar_mipmaps = _build_radar_mipmaps(radar_pixmap)
        self._lower_mipmaps = _build_radar_mipmaps(lower_pixmap)
        self.frames = data["frames"]
        raw_tr = data.get("tickrate", 64)
        try:
            tr_val = float(raw_tr)
            self.tickrate = tr_val if (math.isfinite(tr_val) and tr_val > 0.0) else 64.0
        except (TypeError, ValueError):
            self.tickrate = 64.0
        self.overview = dict(data["overview"])
        self.players = data["players"]
        self.sid_to_idx = {str(p["steamid"]): p["idx"] for p in self.players}
        self.bomb_events = data.get("bomb_events", [])
        self.rounds = data.get("rounds", [])

        safe_map_name = _sanitize_map_name(self.overview.get("map_name", ""))
        map_meta_path = (MAPS_DIR / f"{safe_map_name}.json") if safe_map_name else None
        if map_meta_path is not None and map_meta_path.exists():
            try:
                m_meta = json.loads(map_meta_path.read_text(encoding="utf-8"))
                for k in ("bombs", "lower_max_z", "lower_image"):
                    if self.overview.get(k) in (None, "", {}) and m_meta.get(k) is not None:
                        self.overview[k] = m_meta[k]
            except Exception:
                pass

        self.pov_idx = int(data.get("default_pov_idx", 0))
        self.keystrokes = data.get("keystrokes") or []
        self.has_keystrokes = bool(data.get("has_keystrokes", False))
        self.shots = data.get("shots") or []
        self._shot_ticks = [[s[0] for s in p_shots] for p_shots in self.shots]
        self.bullet_hits = [
            [int(h[0]) if isinstance(h, (list, tuple)) else int(h) for h in p_hits]
            for p_hits in (data.get("bullet_hits") or [])
        ]
        self.footsteps = data.get("footsteps") or []
        self.smokes = data.get("smokes") or []
        self.fires = data.get("fires") or []
        self.flashes = data.get("flashes") or []
        self._flash_ticks = [[int(fl[0]) for fl in p_fl] for p_fl in self.flashes]
        self.flash_hits = data.get("flash_hits") or []
        self._flash_hit_ticks = [[int(ev[0]) for ev in p_ev] for p_ev in self.flash_hits]
        raw_util_dmg = data.get("util_damage") or []
        self._he_hits: list[list[tuple[int, int, int, int]]] = [[] for _ in range(len(self.players))]
        self._fire_hits: list[list[tuple[int, int, int, int]]] = [[] for _ in range(len(self.players))]
        for p_idx_u, p_uds in enumerate(raw_util_dmg):
            if p_idx_u >= len(self._he_hits):
                break
            for ev in p_uds:
                if not isinstance(ev, (list, tuple)) or len(ev) < 5:
                    continue
                tup = (int(ev[0]), int(ev[2]), int(ev[3]), int(ev[4]))
                if ev[1] == "he":
                    self._he_hits[p_idx_u].append(tup)
                elif ev[1] == "fire":
                    self._fire_hits[p_idx_u].append(tup)
        self._he_hit_ticks: list[list[int]] = [[ev[0] for ev in p_evs] for p_evs in self._he_hits]
        self._fire_hit_ticks: list[list[int]] = [[ev[0] for ev in p_evs] for p_evs in self._fire_hits]
        self.nade_throws = data.get("nade_throws") or []
        self._nade_throw_ticks = [int(ev[0]) for ev in self.nade_throws]
        self.kills = data.get("kills") or []
        raw_kill_events = data.get("kill_events") or []
        self.kill_events: list[list[tuple[int, int]]] = [
            [(int(ev[0]), int(ev[1])) for ev in p_evs if isinstance(ev, (list, tuple)) and len(ev) >= 2]
            for p_evs in raw_kill_events
        ]
        self._kill_event_ticks: list[list[int]] = [[ev[0] for ev in p_evs] for p_evs in self.kill_events]
        n_pl = len(self.players)
        death_sets: list[set[int]] = [set() for _ in range(n_pl)]
        for p_evs in self.kill_events:
            for tk, v_idx in p_evs:
                if 0 <= v_idx < n_pl:
                    death_sets[v_idx].add(int(tk))
        self._player_death_ticks: list[list[int]] = [sorted(s_d) for s_d in death_sets]
        if n_pl > 0 and self.frames:
            prev_alive_by_idx: dict[int, int] = {}
            for ft, _, p_states in self.frames:
                ft_i = int(ft)
                for p in p_states:
                    pid = int(p[0])
                    al = int(p[6])
                    if 0 <= pid < n_pl and prev_alive_by_idx.get(pid) == 1 and al == 0:
                        p_deaths = self._player_death_ticks[pid]
                        pos = bisect.bisect_left(p_deaths, ft_i)
                        has_near = (
                            (pos < len(p_deaths) and abs(p_deaths[pos] - ft_i) <= 24)
                            or (pos > 0 and abs(p_deaths[pos - 1] - ft_i) <= 24)
                        )
                        if not has_near:
                            bisect.insort(p_deaths, ft_i)
                    prev_alive_by_idx[pid] = al
        self.voice_intervals = data.get("voice_intervals") or []
        self.has_voice = bool(data.get("has_voice", False))
        self._voice_starts = [[int(iv[0]) for iv in p_ivs] for p_ivs in self.voice_intervals]
        self.places: list[str] = [str(p) for p in (data.get("places") or [""])]
        self.player_places: list[list[list[int]]] = data.get("player_places") or []
        self._player_place_ticks: list[list[int]] = [[int(ev[0]) for ev in p_evs] for p_evs in self.player_places]
        self._player_names = {int(p["idx"]): str(p.get("name", "Player")) for p in self.players}
        self._player_voice_slots = {
            int(p["idx"]): int(p["voice_slot"])
            for p in self.players
            if isinstance(p.get("voice_slot"), int) and 0 <= int(p["voice_slot"]) < 64
        }
        self._player_pings: dict[int, float] = {
            int(p["idx"]): float(p["ping"])
            for p in self.players
            if isinstance(p.get("ping"), (int, float)) and 0.0 <= float(p["ping"]) <= 500.0
        }
        self._voice_muted.clear()
        self._voice_solo.clear()
        self._voice_spectating_player = True
        self._last_voice_mask = None
        self._noise_circle: tuple[float, float] | None = None
        init_fi = (
            max(0, min(len(self.frames) - 1, int(data.get("default_frame_idx", 0))))
            if self.frames
            else 0
        )
        self.exact_frame = float(init_fi)
        self._frame_ticks = [f[0] for f in self.frames]
        deltas = [b - a for a, b in zip(self._frame_ticks[:256], self._frame_ticks[1:257], strict=False) if b > a]
        if deltas:
            deltas.sort()
            self._ticks_per_frame = max(1.0, float(deltas[len(deltas) // 2]))
        else:
            self._ticks_per_frame = 1.0
        init_tick = float(self.frames[init_fi][0]) if self.frames else 0.0
        self._exact_tick = init_tick
        self._demo_render_tick = init_tick
        self._demo_render_ts = 0.0
        self._anchor_tick = init_tick
        self._anchor_ts = 0.0
        self._pos_match_ts = 0.0
        self._timer_alive_ts = 0.0
        self._playback_rate = 1.0
        self._is_playing = False
        self._death_skip_shown_key = None
        self._death_skip_shown_ts = 0.0
        self._final_pause_shown_key = None
        self._final_pause_shown_ts = 0.0
        self._lock_final_round_info = None
        self._lock_final_spec_sid = ""
        self._lock_final_spec_attempt = 0
        self._lock_final_pause_cancelled = False
        self._lock_final_paused = False
        self.last_seen.clear()
        self.last_seen_c4 = None
        self.was_spotted_before_death.clear()
        self.death_ticks.clear()
        self._last_frame_floor = -1
        self._last_pos_seq = -1
        self._last_timer_seq = -1
        self._reset_trueview_live_state(clear_detected=True)
        self._hud_strafe_data_key = None
        self._hud_flash_data_key = None
        self._hud_voice_data_key = None
        self._hud_nade_data_key = None
        self._hud_paint_sigs.clear()
        self._web_overlay_layer_sigs.clear()
        self._desktop_radar_sig = None
        self._lower_floor_blend = 0.0
        self._lower_floor_initialized = False
        self._lower_floor_last_ts = 0.0
        self._lower_floor_last_pov = None
        self._lower_floor_last_tick = None
        raw_facts = data.get("round_facts")
        if isinstance(raw_facts, list) and len(raw_facts) == len(self.rounds):
            self._round_facts = raw_facts
        else:
            self._round_facts = build_round_facts(
                self.rounds,
                self.frames,
                self._frame_ticks,
                self.bomb_events,
                tickrate=self.tickrate,
            )
        self._round_next_starts = [rf.get("next_round_start") for rf in self._round_facts]
        self._round_start_ticks = sorted({t for t in self._round_next_starts if t is not None})
        self._round_entry_cache_key = None
        self._round_entry_cache = []
        self._build_halftime_scoreboard_targets()
        self._build_halftime_segments()
        self._build_c4_timeline(data.get("c4_timeline"))
        if self.frames and init_fi > 0:
            self._last_frame_floor = init_fi
            self._update_last_seen_and_deaths(init_fi)
        self._build_all_lock_schedules()
        self._rebuild_lock_schedule()
        if hasattr(self, "keystroke_overlay"):
            self._refresh_hud_overlays()

    def _build_c4_timeline(self, c4_timeline: list | None = None):
        self.c4_per_frame: list[tuple[str, float, float, float, int, tuple[int, ...]] | None] = [None] * len(self.frames)
        if c4_timeline:
            ordered = sorted(c4_timeline, key=lambda ev: int(ev[0]))
            c4_ticks = [int(ev[0]) for ev in ordered]
            c4_round_floors: list[int] = []
            for ri, r in enumerate(self.rounds[:-1]):
                next_r = self.rounds[ri + 1]
                next_fe = int(next_r.get("freeze_end_tick", int(next_r["start_tick"]) + 192))
                raw_end = max(int(r["start_tick"]), int(r["end_tick"]) - 128)
                hint_nrs = r.get("next_round_start_tick")
                if hint_nrs is not None and raw_end < int(hint_nrs) < next_fe:
                    c4_round_floors.append(int(hint_nrs))
                else:
                    c4_round_floors.append(raw_end + 1)
            c4_round_floors.sort()
            for fi, (t, _, p_states) in enumerate(self.frames):
                pos = bisect.bisect_right(c4_ticks, t) - 1
                if pos < 0:
                    continue
                ev_tick, st, bx, by, bz, c_idx, sp_idxs = ordered[pos]
                floor_pos = bisect.bisect_right(c4_round_floors, t) - 1
                floor_tick = c4_round_floors[floor_pos] if floor_pos >= 0 else 0
                if int(ev_tick) < floor_tick:
                    continue
                if st == "none":
                    continue
                if st == "carried" and c_idx >= 0:
                    cp = next((p for p in p_states if p[0] == c_idx and p[6] == 1), None)
                    if cp is not None:
                        bx, by, bz = cp[1], cp[2], cp[3]
                self.c4_per_frame[fi] = (st, float(bx), float(by), float(bz), int(c_idx), tuple(int(s) for s in sp_idxs))
            return

        plant_ticks = {
            e["tick"]: e["user_sid"]
            for e in self.bomb_events
            if e.get("type", "bomb_planted") == "bomb_planted"
        }
        last_xyz: tuple[float, float, float] | None = None
        last_state = "none"
        last_carrier = -1
        prev_round_id = -1
        prev_round_start = 0
        r_idx = 0
        n_rounds = len(self.rounds)

        for fi, f in enumerate(self.frames):
            t, is_planted, p_states = f
            cur_round_start = self._current_round_start_tick(t)
            if cur_round_start != prev_round_start:
                last_xyz = None
                last_state = "none"
                last_carrier = -1
                prev_round_start = cur_round_start
            while r_idx < n_rounds and t > self.rounds[r_idx]["end_tick"]:
                r_idx += 1
            rid = self.rounds[r_idx]["id"] if (r_idx < n_rounds and self.rounds[r_idx]["start_tick"] <= t) else -1
            if rid != prev_round_id and rid != -1:
                last_xyz = None
                last_state = "none"
                last_carrier = -1
                prev_round_id = rid

            carrier = next((p for p in p_states if p[8] == 1 and p[6] == 1), None)
            if carrier is not None:
                last_xyz = (carrier[1], carrier[2], carrier[3])
                last_state = "carried"
                last_carrier = carrier[0]
            elif is_planted:
                if last_state != "planted":
                    nearest = min(plant_ticks.keys(), key=lambda pt: abs(pt - t), default=None)
                    if nearest is not None and abs(nearest - t) <= 128:
                        p_idx = self.sid_to_idx.get(plant_ticks[nearest], -1)
                        pl = next((p for p in p_states if p[0] == p_idx), None)
                        if pl:
                            last_xyz = (pl[1], pl[2], pl[3])
                    last_state = "planted"
                    last_carrier = -1
            elif last_state == "carried":
                last_state = "dropped"
                last_carrier = -1
            elif last_state == "planted":
                last_xyz = None
                last_state = "none"
                last_carrier = -1

            if last_xyz is not None and last_state != "none":
                self.c4_per_frame[fi] = (last_state, last_xyz[0], last_xyz[1], last_xyz[2], last_carrier, ())

    def _register_hotkeys(self, refresh_status: bool = True):
        self._unregister_hotkeys()
        hwnd = int(self.winId())
        reg_ok: dict[str, bool] = {}
        for hk_id, cfg_key, fallback_vk in (
            (HOTKEY_SETTINGS, "key_settings", VK_F8),
            (HOTKEY_ENEMIES, "key_enemies", VK_F7),
        ):
            parsed = parse_hotkey(str(self.cfg.get(cfg_key, "")))
            mods, vk = parsed if parsed is not None else (0, fallback_vk)
            ok = bool(user32.RegisterHotKey(hwnd, hk_id, mods | MOD_NOREPEAT, vk))
            if not ok:
                ok = bool(user32.RegisterHotKey(hwnd, hk_id, mods, vk))
            reg_ok[cfg_key] = ok
        self._hotkey_reg_ok = reg_ok
        if refresh_status and hasattr(self, "settings_win"):
            self.settings_win.refresh_hotkey_status()

    def _unregister_hotkeys(self):
        hwnd = int(self.winId())
        for hk_id in (HOTKEY_SETTINGS, HOTKEY_ENEMIES):
            user32.UnregisterHotKey(hwnd, hk_id)

    def set_hotkey(self, cfg_key: str, new_spec: str):
        parsed = parse_hotkey(new_spec)
        if parsed is None or not _is_safe_global_hotkey(*parsed):
            return
        canonical = format_hotkey(*parsed) or new_spec
        other_key = "key_settings" if cfg_key == "key_enemies" else "key_enemies"
        old_spec = str(self.cfg.get(cfg_key, "F7" if cfg_key == "key_enemies" else "F8"))
        if _hotkeys_equal(self.cfg.get(other_key), canonical):
            self.cfg[other_key] = old_spec
        self.cfg[cfg_key] = canonical
        self._save_cfg()
        self._register_hotkeys()
        self.settings_win.refresh_labels()

    def quit_overlay(self):
        if self._quitting:
            return
        self._quitting = True
        if hasattr(self, "timer"):
            self.timer.stop()
        if self._lock_enabled:
            self.netcon.send_cmd("spec_lock_to_accountid 0")
        self._flush_cfg_if_dirty()
        self._unregister_hotkeys()
        if self.web_overlay_server is not None:
            self.web_overlay_server.clear()
            if self._owns_web_overlay_server:
                self.web_overlay_server.stop()
        self.netcon.stop_and_restore()
        if self._on_quit_callback is not None:
            try:
                self._on_quit_callback()
            except Exception:
                pass
        self.settings_win.close()
        for child in self._hud_overlays():
            child.close()
        self.close()
        QApplication.quit()

    def closeEvent(self, event):
        if not self._quitting:
            self.quit_overlay()
        event.accept()

    def _position_calib_windows(self):
        self.settings_win.position_center()

    def set_radar_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self.cfg["radar_enabled"] = enabled
        self._save_cfg()
        if not self._is_preview:
            self.netcon.sync_radar_cvar(enabled, in_menu=self._last_voice_in_menu)
        if enabled:
            if self.calib_mode:
                self._apply_saved_placement(find_cs2_client_rect())
                self.setWindowFlag(Qt.WindowTransparentForInput, False)
                self.show()
                self._apply_win32_styles(click_through=False)
                self._register_hotkeys()
                self.update()
        elif self.isVisible():
            self.hide()
        self.settings_win.refresh_labels()

    def _toggle_calib_mode(self):
        self.calib_mode = not self.calib_mode
        self.drag_mode = None
        if self.calib_mode:
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.unsetCursor()
        radar_on = bool(self.cfg.get("radar_enabled", True))
        if radar_on and (self.calib_mode or (not self._is_preview and self._cs2_foreground)):
            self.setWindowFlag(Qt.WindowTransparentForInput, not self.calib_mode)
            if self.calib_mode:
                self._apply_saved_placement(find_cs2_client_rect())
            self.show()
            self._apply_win32_styles(click_through=not self.calib_mode)
        elif self.isVisible():
            self.hide()
        self._register_hotkeys()
        for child in self._hud_overlays():
            child.sync_calib_mode(self.calib_mode)
        if self.calib_mode:
            self.settings_win.refresh_labels()
            self.settings_win.refresh_state()
            if not self.settings_win._positioned_once:
                self._position_calib_windows()
            else:
                _clamp_window_to_screens(self.settings_win)
            self.settings_win.show()
            self.settings_win.raise_()
            self.settings_win.activateWindow()
        else:
            self.settings_win.hide()
            self._save_cfg()
        self._refresh_hud_overlays()
        if not self.calib_mode and not self.has_keystrokes and self.keystroke_overlay.isVisible():
            self.keystroke_overlay.hide()
        if not self.calib_mode and not self.flash_overlay.active_hits and self.flash_overlay.isVisible():
            self.flash_overlay.hide()
        if not self.calib_mode and (not self.voice_overlay.is_enabled() or not self.voice_overlay.active_speakers) and self.voice_overlay.isVisible():
            self.voice_overlay.hide()
        if not self.calib_mode and self.next_round_overlay.active_skip is None and self.next_round_overlay.isVisible():
            self.next_round_overlay.hide()
        if not self.calib_mode and (not self.cfg.get("nade_chat_enabled", True) or not self.nade_chat_overlay.active_messages) and self.nade_chat_overlay.isVisible():
            self.nade_chat_overlay.hide()
        self.update()

    def nativeEvent(self, eventType, message):
        msg = _extract_win32_msg(eventType, message)
        if msg is not None and msg.message == WM_HOTKEY:
            hk_id = msg.wParam
            if hk_id == HOTKEY_SETTINGS:
                if self.calib_mode or _is_cs2_or_self_foreground():
                    QTimer.singleShot(0, self._toggle_calib_mode)
                return (True, 0)
            if hk_id == HOTKEY_ENEMIES:
                if self.calib_mode or _is_cs2_or_self_foreground():
                    self.pov_mode = not self.pov_mode
                    if self.calib_mode:
                        self.settings_win.refresh_labels()
                    self.update()
                return (True, 0)
        return super().nativeEvent(eventType, message)

    def _apply_win32_styles(self, click_through: bool):
        _apply_win32_overlay_styles(int(self.winId()), click_through)

    def _save_cfg(self):
        if hasattr(self, "_cfg_save_timer") and self._cfg_save_timer.isActive():
            self._cfg_save_timer.stop()
        self._cfg_dirty = False
        try:
            save_overlay_cfg_file(self.cfg)
        except OSError:
            pass

    def _save_cfg_debounced(self):
        self._cfg_dirty = True
        if hasattr(self, "_cfg_save_timer"):
            self._cfg_save_timer.start()
        else:
            self._save_cfg()

    def _flush_cfg_if_dirty(self):
        if self._cfg_dirty or (hasattr(self, "_cfg_save_timer") and self._cfg_save_timer.isActive()):
            self._save_cfg()

    def reload_demo(self, data: dict, radar_pixmap: QPixmap, lower_pixmap: QPixmap | None):
        self._init_demo_state(data, radar_pixmap, lower_pixmap)
        self.settings_win.populate_players(self.players)
        self.settings_win.refresh_state()
        if self.settings_win.isVisible():
            self.settings_win._sync_window_size()
            _clamp_window_to_screens(self.settings_win)
        self.settings_win.refresh_labels()
        self.update()

    def _reset_trueview_live_state(self, *, clear_detected: bool = False):
        self._tv_live_samples.clear()
        self._tv_step_buf.clear()
        self._tv_live_lead = None
        if clear_detected:
            self._tv_detected_on = None

    def _update_trueview_live_lead(
        self,
        world_tick: float,
        gsi_poses: dict[str, tuple[float, float, float, float]],
        obs_sid: str,
    ):
        pov_pose = gsi_poses.get(obs_sid)
        if pov_pose is None or not self._frame_ticks:
            return
        gx, gy = float(pov_pose[0]), float(pov_pose[1])
        if not (math.isfinite(gx) and math.isfinite(gy)):
            return
        lo = max(0, bisect.bisect_left(self._frame_ticks, world_tick - 2.0))
        hi = min(len(self._frame_ticks), bisect.bisect_right(self._frame_ticks, world_tick + TRUEVIEW_MAX_LEAD_TICKS + 2.0))
        samples: list[tuple[float, float, float]] = []
        for fi in range(lo, hi):
            fr = self.frames[fi]
            for p in fr[2]:
                if p[0] == self.pov_idx and p[6] == 1:
                    samples.append((float(fr[0]), float(p[1]), float(p[2])))
                    break
        if len(samples) < 2:
            return
        min_x = min(s[1] for s in samples)
        max_x = max(s[1] for s in samples)
        min_y = min(s[2] for s in samples)
        max_y = max(s[2] for s in samples)
        if math.hypot(max_x - min_x, max_y - min_y) < TRUEVIEW_LIVE_MIN_SPAN:
            return

        segs: list[tuple[float, float]] = []
        for i in range(len(samples) - 1):
            t0, x0, y0 = samples[i]
            t1, x1, y1 = samples[i + 1]
            if (t1 - t0) > 8.0:
                continue
            vx = x1 - x0
            vy = y1 - y0
            den = vx * vx + vy * vy
            if den > 250.0 * 250.0:
                continue
            u = 0.0 if den <= 1e-6 else max(0.0, min(1.0, ((gx - x0) * vx + (gy - y0) * vy) / den))
            ix = lerp(x0, x1, u)
            iy = lerp(y0, y1, u)
            dist = math.hypot(ix - gx, iy - gy)
            segs.append((dist, lerp(t0, t1, u)))
        if not segs:
            return

        best_d, best_t = min(segs, key=lambda item: item[0])
        if not (math.isfinite(best_d) and math.isfinite(best_t)) or best_d > TRUEVIEW_LIVE_MAX_ERR:
            return
        if any(d <= 4.0 and abs(st - best_t) > 1.5 for d, st in segs):
            return

        raw_delta = best_t - world_tick
        if not (-1.5 <= raw_delta <= TRUEVIEW_MAX_LEAD_TICKS):
            return
        sample = max(0.0, raw_delta)

        if self._tv_live_lead is not None and abs(sample - self._tv_live_lead) > TRUEVIEW_LIVE_SNAP_DELTA:
            self._tv_step_buf.append(sample)
            if len(self._tv_step_buf) > TRUEVIEW_LIVE_SNAP_SAMPLES:
                del self._tv_step_buf[:-TRUEVIEW_LIVE_SNAP_SAMPLES]
            if (
                len(self._tv_step_buf) >= TRUEVIEW_LIVE_SNAP_SAMPLES
                and (max(self._tv_step_buf) - min(self._tv_step_buf)) <= TRUEVIEW_LIVE_SNAP_SPREAD
            ):
                self._tv_live_samples.clear()
                self._tv_live_samples.extend(self._tv_step_buf)
                self._tv_step_buf.clear()
            else:
                return
        else:
            self._tv_step_buf.clear()
            self._tv_live_samples.append(sample)

        ordered = sorted(self._tv_live_samples)
        mid = len(ordered) // 2
        med = ordered[mid] if (len(ordered) % 2 == 1) else (ordered[mid - 1] + ordered[mid]) * 0.5
        if med < TRUEVIEW_LIVE_ZERO_SNAP:
            med = 0.0
        self._tv_live_lead = med
        self._tv_detected_on = med > 0.0

    def _match_tick_from_gsi(
        self,
        gsi_poses: dict[str, tuple[float, float, float, float]],
        gsi_phase: str = "",
        gsi_phase_ends_in: float = -1.0,
        gsi_phase_fresh: bool = False,
        exclude_idx: int | None = None,
    ) -> tuple[float | None, float, bool]:
        all_targets: dict[int, tuple[float, float, float]] = {}
        for sid, (gx, gy, _, gyaw) in gsi_poses.items():
            idx = self.sid_to_idx.get(sid)
            if idx is not None:
                all_targets[idx] = (gx, gy, gyaw)
        if not all_targets:
            return None, 1e18, False

        used_others_only = False
        if exclude_idx is not None:
            others_targets = {idx: pose for idx, pose in all_targets.items() if idx != exclude_idx}
            if len(others_targets) >= 2:
                targets_map = others_targets
                used_others_only = True
            else:
                targets_map = all_targets
        else:
            targets_map = all_targets

        req_match = max(1, min(3, len(targets_map)))
        cur = int(self.exact_frame)
        n_frames = len(self.frames)
        tpf = max(1.0, self._ticks_per_frame)
        win = lambda ticks: max(1, int(round(ticks / tpf)))
        tb_weight = 0.01 * (tpf / 2.0)

        def _frame_err(fi: int, include_yaw: bool) -> float | None:
            if fi < 0 or fi >= n_frames:
                return None
            err = 0.0
            matched = 0
            for p in self.frames[fi][2]:
                if not p[6]:
                    continue
                tgt = targets_map.get(p[0])
                if tgt is not None:
                    gx, gy, gyaw = tgt
                    err += abs(p[1] - gx) + abs(p[2] - gy)
                    if include_yaw:
                        ang_diff = abs(((p[4] - gyaw + 540.0) % 360.0) - 180.0)
                        err += ang_diff * 0.25
                    matched += 1
            return (err / matched) if matched >= req_match else None

        def frame_raw_err(fi: int) -> float | None:
            return _frame_err(fi, include_yaw=True)

        def frame_xy_err(fi: int) -> float | None:
            return _frame_err(fi, include_yaw=False)

        def best_in_range(
            start_i: int,
            end_i: int,
            step: int = 1,
            tiebreak: bool = False,
            ref_f: int | None = None,
        ) -> tuple[int, float]:
            best_i = start_i
            best_score = 1e18
            best_raw_err = 1e18
            ref = cur if ref_f is None else ref_f
            for fi in range(start_i, end_i, step):
                avg_err = frame_raw_err(fi)
                if avg_err is not None:
                    score = avg_err + (abs(fi - ref) * tb_weight if tiebreak else 0.0)
                    if score < best_score:
                        best_score = score
                        best_raw_err = avg_err
                        best_i = fi
            return best_i, best_raw_err

        def refine_freezetime_match(cand_i: int, cand_err: float) -> tuple[int, float]:
            if not (gsi_phase_fresh and gsi_phase == "freezetime" and 0.0 <= gsi_phase_ends_in <= 30.0 and self.rounds):
                return cand_i, cand_err
            cand_tick = self.frames[cand_i][0]
            for ri, r in enumerate(self.rounds):
                fe = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
                fs = (
                    int(self._round_next_starts[ri - 1])
                    if (ri > 0 and (ri - 1) < len(self._round_next_starts) and self._round_next_starts[ri - 1] is not None)
                    else max(1, fe - int(round(30.0 * self.tickrate)))
                )
                if fs - 32 <= cand_tick <= fe + 32:
                    expected_tick = fe - gsi_phase_ends_in * self.tickrate
                    if fs - 32 <= expected_tick <= fe + 32:
                        exp_f = int(round(self._tick_to_frame(expected_tick)))
                        xy_err = frame_xy_err(exp_f)
                        if xy_err is not None and xy_err < 20.0:
                            ft_i, ft_err = best_in_range(
                                max(0, exp_f - win(48)),
                                min(n_frames, exp_f + win(48) + 1),
                                1,
                                tiebreak=True,
                                ref_f=exp_f,
                            )
                            if ft_err < 40.0 and (cand_err >= 12.0 or ft_err <= 25.0):
                                return ft_i, ft_err
                    break
            return cand_i, cand_err

        def refine_subframe(best_i: int, best_err: float) -> tuple[float, float]:
            if n_frames < 2 or best_err >= 250.0:
                return float(best_i), best_err
            best_f = float(best_i)
            best_sub_err = best_err
            for i0, i1 in ((best_i - 1, best_i), (best_i, best_i + 1)):
                if i0 < 0 or i1 >= n_frames:
                    continue
                p0_map = {p[0]: p for p in self.frames[i0][2] if p[6]}
                p1_map = {p[0]: p for p in self.frames[i1][2] if p[6]}
                num = 0.0
                den = 0.0
                pairs = []
                for pid, (gx, gy, gyaw) in targets_map.items():
                    p0 = p0_map.get(pid)
                    p1 = p1_map.get(pid)
                    if p0 is not None and p1 is not None:
                        vx = p1[1] - p0[1]
                        vy = p1[2] - p0[2]
                        if vx * vx + vy * vy > 250.0 * 250.0:
                            continue
                        dx = gx - p0[1]
                        dy = gy - p0[2]
                        num += dx * vx + dy * vy
                        den += vx * vx + vy * vy
                        pairs.append((p0, p1, gx, gy, gyaw))
                if den <= 1e-4 or len(pairs) < req_match:
                    continue
                u = max(0.0, min(1.0, num / den))
                err_u = 0.0
                for p0, p1, gx, gy, gyaw in pairs:
                    ix = lerp(p0[1], p1[1], u)
                    iy = lerp(p0[2], p1[2], u)
                    iyaw = lerp_angle(p0[4], p1[4], u)
                    ang_diff = abs(((iyaw - gyaw + 540.0) % 360.0) - 180.0)
                    err_u += abs(ix - gx) + abs(iy - gy) + ang_diff * 0.25
                avg_u = err_u / len(pairs)
                if avg_u < best_sub_err:
                    best_sub_err = avg_u
                    best_f = i0 + u
            return best_f, best_sub_err

        if self._lock_pending_target_tick is not None:
            tgt_f = int(round(self._tick_to_frame(float(self._lock_pending_target_tick))))
            t_i, t_err = best_in_range(
                max(0, tgt_f - win(64)),
                min(n_frames, tgt_f + win(384)),
                1,
                tiebreak=True,
                ref_f=tgt_f,
            )
            if t_err < 25.0:
                t_i, t_err = refine_freezetime_match(t_i, t_err)
                if gsi_phase_fresh and gsi_phase == "freezetime":
                    f_m, e_m = refine_subframe(t_i, t_err)
                    return f_m, e_m, used_others_only
                _, c_err0 = best_in_range(max(0, cur - win(24)), min(n_frames, cur + win(48)), 1, tiebreak=True)
                if t_err < 12.0 and t_err + 1.0 < c_err0:
                    f_m, e_m = refine_subframe(t_i, t_err)
                    return f_m, e_m, used_others_only

        best_i, best_err = best_in_range(max(0, cur - win(24)), min(n_frames, cur + win(48)), 1, tiebreak=True)
        if best_err < 12.0:
            best_i, best_err = refine_freezetime_match(best_i, best_err)
            f_m, e_m = refine_subframe(best_i, best_err)
            return f_m, e_m, used_others_only

        best_i, best_err = best_in_range(max(0, cur - win(320)), min(n_frames, cur + win(320)), 1, tiebreak=True)
        if best_err > 55.0:
            c_i, _ = best_in_range(0, n_frames, win(8), tiebreak=False)
            g_i, g_err = best_in_range(max(0, c_i - win(16)), min(n_frames, c_i + win(16) + 1), 1, tiebreak=False)
            if g_err < best_err:
                best_i, best_err = g_i, g_err
        if best_err < 250.0:
            best_i, best_err = refine_freezetime_match(best_i, best_err)
            f_m, e_m = refine_subframe(best_i, best_err)
            return f_m, e_m, used_others_only
        return None, best_err, False

    def _frame_to_tick(self, f_idx: float) -> float:
        if not self.frames:
            return 0.0
        n = len(self.frames)
        clamped = max(0.0, min(float(n - 1), f_idx))
        i0 = int(clamped)
        i1 = min(n - 1, i0 + 1)
        u = clamped - i0
        return lerp(float(self.frames[i0][0]), float(self.frames[i1][0]), u)

    def _tick_to_frame(self, tick: float) -> float:
        if not self._frame_ticks:
            return 0.0
        n = len(self._frame_ticks)
        if n == 1 or tick <= self._frame_ticks[0]:
            return 0.0
        if tick >= self._frame_ticks[-1]:
            return float(n - 1)
        i0 = max(0, min(n - 2, bisect.bisect_right(self._frame_ticks, tick) - 1))
        t0 = float(self._frame_ticks[i0])
        t1 = float(self._frame_ticks[i0 + 1])
        if t1 <= t0:
            return float(i0)
        u = max(0.0, min(1.0, (tick - t0) / (t1 - t0)))
        return i0 + u

    def _render_tick(self) -> float:
        offset = float(self.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT))
        tick = self._demo_render_tick + offset
        if self._frame_ticks:
            tick = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), tick))
        return tick

    def _get_key_mask_at(self, p_idx: int, tick: int) -> int:
        if p_idx < 0 or p_idx >= len(self.keystrokes):
            return 0
        ticks_list, masks_list = self.keystrokes[p_idx]
        if not ticks_list:
            return 0
        pos = bisect.bisect_right(ticks_list, tick) - 1
        return masks_list[pos] if pos >= 0 else 0

    def _get_pov_weapon_state(self, render_tick: float | None = None) -> tuple[float, int, bool]:
        if not self.frames:
            return (0.0, 250, False)
        n = len(self.frames)
        rt = self._render_tick() if render_tick is None else render_tick
        clamped = max(0.0, min(float(n - 1), self._tick_to_frame(rt)))
        i0 = int(clamped)
        i1 = min(n - 1, i0 + 1)
        u = clamped - i0
        p0 = next((p for p in self.frames[i0][2] if p[0] == self.pov_idx), None)
        if p0 is None or p0[6] != 1:
            return (0.0, 250, False)
        s0 = float(p0[10]) if len(p0) > 10 else 0.0
        max_spd = int(p0[11]) if len(p0) > 11 else 250
        is_air = bool(p0[12]) if len(p0) > 12 else False
        if i1 == i0:
            return (s0, max_spd, is_air)
        p1 = next((p for p in self.frames[i1][2] if p[0] == self.pov_idx), None)
        if p1 is None or p1[6] != 1:
            return (s0, max_spd, is_air)
        s1 = float(p1[10]) if len(p1) > 10 else s0
        return (lerp(s0, s1, u), max_spd, is_air)

    def _strafe_window_ticks(self) -> int:
        sec = max(STRAFE_TIME_MIN, min(STRAFE_TIME_MAX, float(self.cfg.get("strafe_window_sec", STRAFE_TIME_DEFAULT))))
        return max(16, int(round(sec * self.tickrate)))

    def _get_recent_shots(self, p_idx: int, cur_tick: int) -> list[tuple[float, int, int, int, int, int]]:
        if p_idx < 0 or p_idx >= len(self.shots):
            return []
        p_shots = self.shots[p_idx]
        p_ticks = self._shot_ticks[p_idx]
        if not p_shots:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = bisect.bisect_left(p_ticks, tl_start)
        hi = bisect.bisect_right(p_ticks, cur_tick)
        out: list[tuple[float, int, int, int, int, int]] = []
        for idx in range(lo, hi):
            shot = p_shots[idx]
            st, s_spd, s_max, s_acc, s_air = shot[:5]
            s_outcome = int(shot[5]) if len(shot) >= 6 else 0
            u = max(0.0, min(1.0, (st - tl_start) / float(win_ticks)))
            out.append((u, s_spd, s_max, s_acc, s_air, s_outcome))
        return out

    def _get_recent_bullet_hits(self, p_idx: int, cur_tick: int) -> list[float]:
        if p_idx < 0 or p_idx >= len(self.bullet_hits):
            return []
        p_hits = self.bullet_hits[p_idx]
        if not p_hits:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = bisect.bisect_left(p_hits, tl_start)
        hi = bisect.bisect_right(p_hits, cur_tick)
        return [
            max(0.0, min(1.0, (ht - tl_start) / float(win_ticks)))
            for ht in p_hits[lo:hi]
        ]

    def _get_recent_deaths(self, p_idx: int, cur_tick: int) -> list[tuple[float, float]]:
        if p_idx < 0 or p_idx >= len(self._player_death_ticks):
            return []
        p_deaths = self._player_death_ticks[p_idx]
        if not p_deaths:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = bisect.bisect_left(p_deaths, tl_start)
        hi = bisect.bisect_right(p_deaths, cur_tick)
        out: list[tuple[float, float]] = []
        n_frames = len(self.frames)
        for dt in p_deaths[lo:hi]:
            u = max(0.0, min(1.0, (dt - tl_start) / float(win_ticks)))
            death_spd = 0.0
            if n_frames:
                fi = min(n_frames - 1, bisect.bisect_right(self._frame_ticks, dt) - 1)
                for step in range(8):
                    idx_f = fi - step
                    if idx_f < 0:
                        break
                    pst = next((p for p in self.frames[idx_f][2] if p[0] == p_idx), None)
                    if pst is not None and pst[6] == 1:
                        death_spd = float(pst[10]) if len(pst) > 10 else 0.0
                        break
            out.append((u, death_spd))
        return out

    def _get_velocity_samples(
        self, p_idx: int, cur_tick: int, render_tick: float | None = None
    ) -> list[tuple[float, float, int, bool, bool]]:
        if not self.frames:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = max(0, bisect.bisect_left(self._frame_ticks, tl_start) - 1)
        hi = bisect.bisect_right(self._frame_ticks, cur_tick)
        out: list[tuple[float, float, int, bool, bool]] = []
        for fi in range(lo, hi):
            ft, _, p_states = self.frames[fi]
            pst = next((p for p in p_states if p[0] == p_idx), None)
            if pst is None:
                continue
            u = max(0.0, min(1.0, (ft - tl_start) / float(win_ticks)))
            is_alive = bool(pst[6] == 1)
            spd = float(pst[10]) if (is_alive and len(pst) > 10) else 0.0
            max_spd = int(pst[11]) if len(pst) > 11 else 250
            is_air = bool(pst[12]) if (is_alive and len(pst) > 12) else False
            out.append((u, spd, max_spd, is_air, is_alive))
        if out and out[-1][4] and out[-1][0] < 0.999 and p_idx == self.pov_idx:
            live_spd, live_max_spd, live_is_air = self._get_pov_weapon_state(render_tick)
            out.append((1.0, live_spd, live_max_spd, live_is_air, True))
        return out

    def _get_strafe_spans(self, p_idx: int, cur_tick: int) -> list[tuple[float, float, int]]:
        if p_idx < 0 or p_idx >= len(self.keystrokes):
            return []
        ticks_list, masks_list = self.keystrokes[p_idx]
        if not ticks_list:
            return []

        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        tl_end = cur_tick + 1
        idx0 = max(0, bisect.bisect_right(ticks_list, tl_start) - 1)
        idx1 = bisect.bisect_right(ticks_list, cur_tick) - 1
        if idx1 < 0:
            return []

        merged: list[list[int]] = []
        n_rle = len(ticks_list)
        for i in range(idx0, idx1 + 1):
            s = max(tl_start, ticks_list[i])
            e = min(tl_end, ticks_list[i + 1]) if (i + 1) < n_rle else tl_end
            if e <= s:
                continue
            lat = masks_list[i] & (KEY_A | KEY_D)
            if merged and merged[-1][2] == lat and merged[-1][1] == s:
                merged[-1][1] = e
            else:
                merged.append([s, e, lat])

        return [
            (max(0.0, (s - tl_start) / float(win_ticks)), min(1.0, (e - tl_start) / float(win_ticks)), lat)
            for s, e, lat in merged
            if e > s
        ]

    def _get_active_flash_card(
        self, p_idx: int, cur_tick: int
    ) -> tuple[str, int, int, float, float, float, int, bool] | None:
        tr = max(1.0, self.tickrate)
        events: list[tuple[int, int, float]] = []
        if 0 <= p_idx < len(self.flash_hits) and self.flash_hits[p_idx]:
            p_fh = self.flash_hits[p_idx]
            p_fht = self._flash_hit_ticks[p_idx]
            pos = bisect.bisect_right(p_fht, cur_tick) - 1
            if pos < 0:
                return None
            max_lookback_ticks = int(round(16.0 * tr))
            i = pos
            while i >= 0 and (cur_tick - p_fht[i]) <= max_lookback_ticks:
                ev = p_fh[i]
                events.append((int(ev[0]), int(ev[1]), float(ev[2])))
                i -= 1
            events.reverse()
        elif 0 <= p_idx < len(self.flashes) and self.flashes[p_idx]:
            p_fl = self.flashes[p_idx]
            p_ft = self._flash_ticks[p_idx]
            pos = bisect.bisect_right(p_ft, cur_tick) - 1
            if pos < 0:
                return None
            max_lookback_ticks = int(round(16.0 * tr))
            i = pos
            while i >= 0 and (cur_tick - p_ft[i]) <= max_lookback_ticks:
                fl_tick, count, total_dur = p_fl[i]
                for k in range(max(1, int(count))):
                    events.append((int(fl_tick), -(i * 16 + k + 1), float(total_dur)))
                i -= 1
            events.sort(key=lambda e: e[0])
        else:
            return None

        if not events:
            return None

        cur_sec = cur_tick / tr
        fade_sec = 0.5
        bursts: list[tuple[int, list[tuple[int, int, float]], float, float, float]] = []
        cur_start = events[0][0]
        cur_evs: list[tuple[int, int, float]] = [events[0]]
        cur_max_end = events[0][0] / tr + events[0][2]

        for ev in events[1:]:
            ev_sec = ev[0] / tr
            if ev_sec <= cur_max_end + 0.1:
                cur_evs.append(ev)
                ev_end = ev_sec + ev[2]
                if ev_end > cur_max_end:
                    cur_max_end = ev_end
            else:
                vis_end = max(cur_max_end, cur_start / tr + 1.8)
                bursts.append((cur_start, cur_evs, cur_max_end, vis_end, vis_end + fade_sec))
                cur_start = ev[0]
                cur_evs = [ev]
                cur_max_end = ev_sec + ev[2]
        vis_end = max(cur_max_end, cur_start / tr + 1.8)
        bursts.append((cur_start, cur_evs, cur_max_end, vis_end, vis_end + fade_sec))

        live = [b for b in bursts if cur_sec <= b[4]]
        if not live:
            return None

        blinding_bursts = [b for b in live if b[2] > cur_sec]
        if blinding_bursts:
            burst_start, burst_evs, _, vis_end, _ = max(blinding_bursts, key=lambda b: (b[2], b[0]))
        else:
            burst_start, burst_evs, _, vis_end, _ = max(live, key=lambda b: (b[3], b[0]))

        count = len({ev[1] for ev in burst_evs})
        blinding_evs = [ev for ev in burst_evs if (ev[0] / tr + ev[2]) > cur_sec]
        if blinding_evs:
            gov = max(blinding_evs, key=lambda e: (e[0] / tr + e[2], e[2]))
            display_dur = float(gov[2])
            rem_sec = max(0.0, (gov[0] / tr + gov[2]) - cur_sec)
            bar_frac = max(0.0, min(1.0, rem_sec / max(0.1, display_dur)))
        else:
            gov = max(burst_evs, key=lambda e: (e[0] / tr + e[2], e[2]))
            display_dur = float(gov[2])
            bar_frac = 0.0
        fade_alpha = 1.0 if cur_sec <= vis_end else max(0.0, 1.0 - (cur_sec - vis_end) / fade_sec)
        if fade_alpha <= 0.01:
            return None
        return ("flash", burst_start, count, display_dur, bar_frac, fade_alpha, 0, False)

    def _get_active_damage_card(
        self,
        kind: str,
        hits_by_player: list,
        ticks_by_player: list,
        p_idx: int,
        cur_tick: int,
        *,
        gap_sec: float,
        hold_sec: float,
        fade_sec: float,
        max_span_sec: float | None = None,
        burning_win_sec: float = 0.0,
    ) -> tuple[str, int, int, float, float, float, int, bool] | None:
        if p_idx < 0 or p_idx >= len(hits_by_player):
            return None
        evs = hits_by_player[p_idx]
        ticks = ticks_by_player[p_idx]
        if not evs:
            return None
        pos = bisect.bisect_right(ticks, cur_tick) - 1
        if pos < 0:
            return None

        tr = max(1.0, self.tickrate)
        last_tick = ticks[pos]
        age_last = (cur_tick - last_tick) / tr
        if age_last < 0.0 or age_last > hold_sec + fade_sec:
            return None

        gap_ticks = int(round(gap_sec * tr))
        max_span_ticks = int(round(max_span_sec * tr)) if max_span_sec is not None else None
        start_idx = pos
        while start_idx > 0:
            prev_tick = ticks[start_idx - 1]
            if (ticks[start_idx] - prev_tick) > gap_ticks:
                break
            if max_span_ticks is not None and (last_tick - prev_tick) > max_span_ticks:
                break
            start_idx -= 1

        start_tick = ticks[start_idx]
        victims: set[int] = set()
        killed_victims: set[int] = set()
        total_dmg = 0
        for _, v_idx, dmg, killed in evs[start_idx : pos + 1]:
            victims.add(v_idx)
            total_dmg += dmg
            if killed:
                killed_victims.add(v_idx)

        is_burning = burning_win_sec > 0.0 and age_last <= burning_win_sec
        if is_burning:
            bar_frac = 1.0
        elif burning_win_sec > 0.0:
            bar_frac = max(0.0, min(1.0, 1.0 - (age_last - burning_win_sec) / max(0.1, hold_sec - burning_win_sec)))
        else:
            bar_frac = max(0.0, min(1.0, 1.0 - age_last / hold_sec))
        fade_alpha = 1.0 if age_last <= hold_sec else max(0.0, 1.0 - (age_last - hold_sec) / fade_sec)
        if fade_alpha <= 0.01:
            return None
        return (kind, start_tick, len(victims), float(total_dmg), bar_frac, fade_alpha, len(killed_victims), is_burning)

    def _get_active_he_card(
        self, p_idx: int, cur_tick: int
    ) -> tuple[str, int, int, float, float, float, int, bool] | None:
        return self._get_active_damage_card(
            "he", self._he_hits, self._he_hit_ticks, p_idx, cur_tick, gap_sec=0.6, hold_sec=2.6, fade_sec=0.5
        )

    def _get_active_fire_card(
        self, p_idx: int, cur_tick: int
    ) -> tuple[str, int, int, float, float, float, int, bool] | None:
        return self._get_active_damage_card(
            "fire",
            self._fire_hits,
            self._fire_hit_ticks,
            p_idx,
            cur_tick,
            gap_sec=2.2,
            hold_sec=2.2,
            fade_sec=0.5,
            max_span_sec=10.0,
            burning_win_sec=0.45,
        )

    def _get_active_utility_hits(
        self, p_idx: int, cur_tick: int
    ) -> list[tuple[str, int, int, float, float, float, int, bool]]:
        cards: list[tuple[str, int, int, float, float, float, int, bool]] = []
        for fn in (self._get_active_flash_card, self._get_active_he_card, self._get_active_fire_card):
            card = fn(p_idx, cur_tick)
            if card is not None:
                cards.append(card)
        kind_order = {"flash": 0, "he": 1, "fire": 2}
        cards.sort(key=lambda c: (c[1], kind_order.get(c[0], 9)))
        return cards

    def _compute_noise_circle(self, display_tick: int) -> tuple[float, float] | None:
        pov_alive = False
        if self.frames:
            fi = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(float(display_tick)))))
            pov_st = next((p for p in self.frames[fi][2] if p[0] == self.pov_idx), None)
            pov_alive = bool(pov_st and pov_st[6] == 1)

        if not pov_alive or not (0 <= self.pov_idx < len(self.footsteps)):
            return None

        fs_ticks = self.footsteps[self.pov_idx]
        if not fs_ticks:
            return None
        fpos = bisect.bisect_right(fs_ticks, display_tick) - 1
        if fpos < 0:
            return None
        fs_age = (display_tick - fs_ticks[fpos]) / max(1.0, self.tickrate)
        if 0.0 <= fs_age <= 0.35:
            return (1100.0, 1.0)
        if 0.35 < fs_age <= 0.60:
            alpha = max(0.0, 1.0 - (fs_age - 0.35) / 0.25)
            if alpha > 0.02:
                return (1100.0, alpha)
        return None

    def _refresh_hud_overlays(
        self,
        *,
        force: bool = True,
        now: float | None = None,
        tab_held: bool | None = None,
    ):
        t_now = time.monotonic() if now is None else now
        if tab_held is None:
            tab_h = bool(self._cs2_foreground and not self.calib_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        else:
            tab_h = bool(tab_held)
        anim_bucket = int(t_now * 60.0)

        render_tick = self._render_tick()
        display_tick = int(round(render_tick))
        tv_lead, _, _ = self._trueview_pov_lead_ticks()
        pov_render_tick = render_tick + tv_lead
        if self._frame_ticks:
            pov_render_tick = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), pov_render_tick))
        pov_display_tick = int(round(pov_render_tick))
        mask = self._get_key_mask_at(self.pov_idx, pov_display_tick)
        spd, max_spd, is_air = self._get_pov_weapon_state(pov_render_tick)
        self._noise_circle = self._compute_noise_circle(pov_display_tick)

        if self.cfg.get("keys_enabled", True):
            self.keystroke_overlay.display_mask = mask
            keys_sig = (
                mask,
                self.cfg.get("keys_style"),
                self.cfg.get("hud_alpha"),
                self.cfg.get("keys_scale"),
                self.cfg.get("strafe_enabled"),
                self.has_keystrokes,
                self.calib_mode,
                tab_h,
            )
            if force or keys_sig != self._hud_paint_sigs.get("keys_enabled"):
                self._hud_paint_sigs["keys_enabled"] = keys_sig
                if self.keystroke_overlay.isVisible():
                    self.keystroke_overlay.update()

        if self.cfg.get("strafe_enabled", True):
            win_ticks = self._strafe_window_ticks()
            strafe_style = self.cfg.get("strafe_style")
            strafe_data_key = (self.pov_idx, pov_display_tick, win_ticks, strafe_style, self.calib_mode)
            spd_int = int(round(spd))
            self.strafe_overlay.display_speed = spd
            self.strafe_overlay.weapon_max_speed = max_spd
            self.strafe_overlay.is_airborne = is_air
            if force or strafe_data_key != self._hud_strafe_data_key:
                self._hud_strafe_data_key = strafe_data_key
                self.strafe_overlay.spans = self._get_strafe_spans(self.pov_idx, pov_display_tick)
                self.strafe_overlay.recent_shots = self._get_recent_shots(self.pov_idx, pov_display_tick)
                self.strafe_overlay.recent_hits = self._get_recent_bullet_hits(self.pov_idx, pov_display_tick)
                self.strafe_overlay.recent_deaths = self._get_recent_deaths(self.pov_idx, pov_display_tick)
                if self.strafe_overlay._is_graph_style():
                    self.strafe_overlay.vel_samples = self._get_velocity_samples(
                        self.pov_idx, pov_display_tick, pov_render_tick
                    )
                else:
                    self.strafe_overlay.vel_samples = []
            elif (
                self.strafe_overlay._is_graph_style()
                and self.strafe_overlay.vel_samples
                and self.strafe_overlay.vel_samples[-1][4]
                and self.strafe_overlay.vel_samples[-1][0] >= 0.999
                and int(round(self.strafe_overlay.vel_samples[-1][1])) != spd_int
            ):
                last_s = self.strafe_overlay.vel_samples[-1]
                self.strafe_overlay.vel_samples[-1] = (last_s[0], spd, max_spd, is_air, last_s[4])

            strafe_sig = (
                pov_display_tick,
                spd_int,
                max_spd,
                is_air,
                strafe_style,
                self.cfg.get("hud_alpha"),
                self.cfg.get("strafe_width"),
                self.cfg.get("strafe_window_sec"),
                self.cfg.get("strafe_scale"),
                self.calib_mode,
                tab_h,
                self.pov_idx,
            )
            if force or strafe_sig != self._hud_paint_sigs.get("strafe_enabled"):
                self._hud_paint_sigs["strafe_enabled"] = strafe_sig
                if self.strafe_overlay.isVisible():
                    self.strafe_overlay.update()

        if self.cfg.get("flash_enabled", True):
            flash_data_key = (self.pov_idx, display_tick)
            if force or flash_data_key != self._hud_flash_data_key:
                self._hud_flash_data_key = flash_data_key
                self.flash_overlay.active_hits = self._get_active_utility_hits(self.pov_idx, display_tick)
            has_burn_pulse = (
                self._is_playing
                and not self.calib_mode
                and any(h[7] for h in self.flash_overlay.active_hits)
            )
            flash_sig = (
                tuple(
                    (h[0], h[1], h[2], round(h[3], 1), round(h[4], 2), round(h[5], 2), h[6], h[7])
                    for h in self.flash_overlay.active_hits
                ),
                self.cfg.get("hud_alpha"),
                self.cfg.get("flash_scale"),
                self.calib_mode,
                tab_h,
                anim_bucket if has_burn_pulse else 0,
            )
            if force or flash_sig != self._hud_paint_sigs.get("flash_enabled"):
                self._hud_paint_sigs["flash_enabled"] = flash_sig
                if self.flash_overlay.isVisible():
                    self.flash_overlay.update()
        else:
            self._hud_flash_data_key = None
            self.flash_overlay.active_hits = []
            self._hud_paint_sigs.pop("flash_enabled", None)

        if self.voice_overlay.is_enabled():
            voice_data_key = (
                self.pov_idx,
                display_tick,
                self.cfg.get("voice_mode"),
                self.cfg.get("voice_enemy_reaction"),
                self.cfg.get("voice_enemy_reaction_sec"),
                frozenset(self._voice_muted),
                frozenset(self._voice_solo),
                self._voice_spectating_player,
            )
            if force or voice_data_key != self._hud_voice_data_key:
                self._hud_voice_data_key = voice_data_key
                self.voice_overlay.active_speakers = self._get_active_speakers(display_tick)
            has_voice_pulse = (
                self._is_playing
                and not self.calib_mode
                and bool(self.voice_overlay.active_speakers)
            )
            voice_sig = (
                tuple(
                    (s[0], s[1], s[2], s[3].rgba(), s[4], s[5], round(s[6], 2), s[7], round(s[8], 2), s[9])
                    for s in self.voice_overlay.active_speakers
                ),
                self.cfg.get("hud_alpha"),
                self.cfg.get("voice_scale"),
                self.calib_mode,
                tab_h,
                anim_bucket if has_voice_pulse else 0,
            )
            if force or voice_sig != self._hud_paint_sigs.get("voice_hud_enabled"):
                self._hud_paint_sigs["voice_hud_enabled"] = voice_sig
                if self.voice_overlay.isVisible():
                    self.voice_overlay.update()
        else:
            self._hud_voice_data_key = None
            self.voice_overlay.active_speakers = []
            self._hud_paint_sigs.pop("voice_hud_enabled", None)

        if self.cfg.get("next_round_enabled", True):
            skip_info = (
                self._get_active_death_skip()
                or self._get_active_final_pause()
                or self._get_active_halftime_skip()
                or self._get_active_save_skip()
            )
            self.next_round_overlay.active_skip = skip_info
            skip_norm = (
                tuple(round(v, 2) if isinstance(v, float) else v for v in skip_info)
                if skip_info is not None
                else None
            )
            nr_sig = (
                skip_norm,
                self.cfg.get("hud_alpha"),
                self.cfg.get("next_round_scale"),
                self.calib_mode,
                tab_h,
            )
            if force or nr_sig != self._hud_paint_sigs.get("next_round_enabled"):
                self._hud_paint_sigs["next_round_enabled"] = nr_sig
                if self.next_round_overlay.isVisible():
                    self.next_round_overlay.update()
        else:
            self.next_round_overlay.active_skip = None
            self._hud_paint_sigs.pop("next_round_enabled", None)

        if self.cfg.get("nade_chat_enabled", True):
            nade_data_key = (display_tick, round(render_tick, 1), self.pov_idx)
            if force or nade_data_key != self._hud_nade_data_key:
                self._hud_nade_data_key = nade_data_key
                self.nade_chat_overlay.active_messages = self._get_active_nade_chat(display_tick, render_tick)
            nade_sig = (
                tuple(
                    (m[0], m[1].rgba(), m[2], m[3], round(m[4], 2), m[5])
                    for m in self.nade_chat_overlay.active_messages
                ),
                self.cfg.get("hud_alpha"),
                self.cfg.get("nade_chat_scale"),
                self.calib_mode,
                tab_h,
            )
            if force or nade_sig != self._hud_paint_sigs.get("nade_chat_enabled"):
                self._hud_paint_sigs["nade_chat_enabled"] = nade_sig
                if self.nade_chat_overlay.isVisible():
                    self.nade_chat_overlay.update()
        else:
            self._hud_nade_data_key = None
            self.nade_chat_overlay.active_messages = []
            self._hud_paint_sigs.pop("nade_chat_enabled", None)

    def _get_player_frame_meta(self, tick: float | None = None) -> dict[int, tuple[int, bool, str]]:
        if not self.frames:
            return {}
        if tick is not None:
            fi = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(tick))))
        else:
            fi = max(0, min(len(self.frames) - 1, int(self.exact_frame)))
        return {int(p[0]): (int(p[5]), bool(p[6]), str(p[7])) for p in self.frames[fi][2]}

    def _pov_team_pidxs(self, meta: dict[int, tuple[int, bool, str]] | None = None) -> tuple[int, set[int]]:
        if meta is None:
            meta = self._get_player_frame_meta()
        if self.pov_idx in meta:
            pov_team = meta[self.pov_idx][0]
            team_pidxs = {pid for pid, (tm, _, _) in meta.items() if tm == pov_team}
        else:
            pov_pl = next((p for p in self.players if int(p.get("idx", -1)) == self.pov_idx), None)
            pov_team = int(pov_pl.get("init_team", 0)) if pov_pl else 0
            if pov_team in (2, 3):
                team_pidxs = {int(p["idx"]) for p in self.players if int(p.get("init_team", 0)) == pov_team}
            else:
                team_pidxs = {self.pov_idx}
        team_pidxs.add(self.pov_idx)
        return (pov_team, team_pidxs)

    def _get_place_at(self, p_idx: int, tick: int) -> str:
        if not (0 <= p_idx < len(self.player_places)):
            return ""
        ticks = self._player_place_ticks[p_idx]
        if not ticks:
            return ""
        pos = bisect.bisect_right(ticks, tick) - 1
        if pos < 0:
            return ""
        pid = int(self.player_places[p_idx][pos][1])
        if 0 <= pid < len(self.places):
            return self.places[pid]
        return ""

    def _get_active_nade_chat(
        self, cur_tick: int, cur_tick_f: float | None = None
    ) -> list[tuple[int, QColor, str, str, float, str]]:
        if not self.nade_throws or not self.frames:
            return []
        meta = self._get_player_frame_meta(float(cur_tick))
        pov_team, _ = self._pov_team_pidxs(meta)
        if pov_team not in (2, 3):
            return []
        rate = max(1.0, self.tickrate)
        tick_f = float(cur_tick) if cur_tick_f is None else cur_tick_f
        max_age_ticks = int(math.ceil(NADE_CHAT_FADE_OUT_END_SEC * rate))
        lo = bisect.bisect_left(self._nade_throw_ticks, cur_tick - max_age_ticks)
        hi = bisect.bisect_right(self._nade_throw_ticks, cur_tick)
        active: list[tuple[int, QColor, str, str, float, str]] = []
        for ev in self.nade_throws[lo:hi]:
            ev_tick, p_idx, nade_code, ev_team = int(ev[0]), int(ev[1]), str(ev[2]), int(ev[3])
            if ev_team != pov_team:
                continue
            age_sec = (tick_f - float(ev_tick)) / rate
            if age_sec < 0.0 or age_sec > NADE_CHAT_FADE_OUT_END_SEC:
                continue
            if age_sec < NADE_CHAT_FADE_IN_SEC:
                alpha = max(0.0, age_sec / NADE_CHAT_FADE_IN_SEC)
            elif age_sec <= NADE_CHAT_HOLD_SEC:
                alpha = 1.0
            else:
                alpha = max(
                    0.0,
                    1.0 - (age_sec - NADE_CHAT_HOLD_SEC) / max(0.01, NADE_CHAT_FADE_OUT_END_SEC - NADE_CHAT_HOLD_SEC),
                )
            if alpha <= 0.01:
                continue
            name = self._player_names.get(p_idx, "Player")
            p_color = meta[p_idx][2] if p_idx in meta else "gray"
            dot_col = VOICE_PLAYER_COLORS.get(p_color, VOICE_PLAYER_COLORS["gray"])
            place = self._get_place_at(p_idx, ev_tick)
            active.append((ev_team, dot_col, name, nade_code, alpha, place))
        return active[-NADE_CHAT_MAX_ROWS:]

    def _active_enemy_reaction_map(
        self,
        cur_tick: int | None = None,
        team_pidxs: set[int] | None = None,
    ) -> dict[int, float]:
        if not bool(self.cfg.get("voice_enemy_reaction", False)):
            return {}
        if str(self.cfg.get("voice_mode", "team")) != "team":
            return {}
        if self._voice_solo or not self._voice_spectating_player:
            return {}
        if not (0 <= self.pov_idx < len(self.kill_events)):
            return {}
        p_kills = self.kill_events[self.pov_idx]
        if not p_kills:
            return {}

        tick = int(round(self._exact_tick)) if cur_tick is None else int(cur_tick)
        dur_sec = max(
            VOICE_REACTION_SEC_MIN,
            min(VOICE_REACTION_SEC_MAX, int(self.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT))),
        )
        dur_ticks = max(1, int(round(dur_sec * self.tickrate)))

        starts = self._kill_event_ticks[self.pov_idx]
        lo = bisect.bisect_left(starts, tick - dur_ticks)
        hi = bisect.bisect_right(starts, tick)
        if lo >= hi:
            return {}

        if team_pidxs is None:
            _, team_pidxs = self._pov_team_pidxs()

        result: dict[int, float] = {}
        for k_tick, v_idx in p_kills[lo:hi]:
            if v_idx == self.pov_idx or v_idx in self._voice_muted or v_idx in team_pidxs:
                continue
            end_tick = k_tick + dur_ticks
            if tick >= end_tick:
                continue
            rem = max(0.0, min(1.0, (end_tick - tick) / float(dur_ticks)))
            if v_idx not in result or rem > result[v_idx]:
                result[v_idx] = rem
        return result

    def _effective_voice_pidxs(self, cur_tick: int | None = None) -> tuple[set[int], bool]:
        mode = str(self.cfg.get("voice_mode", "team"))
        if mode == "off":
            return (set(), False)
        if self._voice_solo:
            return (set(self._voice_solo), False)
        if mode == "all":
            all_idxs = {int(p["idx"]) for p in self.players}
            if not self._voice_muted:
                return (all_idxs, True)
            return (all_idxs - self._voice_muted, False)

        _, team_pidxs = self._pov_team_pidxs()
        reaction_map = self._active_enemy_reaction_map(cur_tick=cur_tick, team_pidxs=team_pidxs)
        return ((team_pidxs | set(reaction_map.keys())) - self._voice_muted, False)

    def _compute_voice_mask(self) -> tuple[int, int]:
        allowed, use_all = self._effective_voice_pidxs()
        if use_all:
            return (-1, -1)
        if not allowed:
            return (0, 0)

        mask = 0
        for p_idx in allowed:
            slot = self._player_voice_slots.get(p_idx)
            if slot is not None and 0 <= slot < 64:
                mask |= 1 << slot
        return (_u32_to_i32(mask & 0xFFFFFFFF), _u32_to_i32((mask >> 32) & 0xFFFFFFFF))

    def _sync_voice_cvars(self, force: bool = False, netcon_ok: bool | None = None, in_menu: bool = False):
        if self._is_preview:
            self._last_voice_mask = None
            return
        if netcon_ok is None:
            with self.sync_state.lock:
                netcon_ok = self.sync_state.netcon_connected
        if not netcon_ok or in_menu:
            self._last_voice_mask = None
            return
        mask = self._compute_voice_mask()
        if (force or mask != self._last_voice_mask) and self.netcon.set_voice_indices(mask[0], mask[1]):
            self._last_voice_mask = mask

    def _apply_voice_change(self, sync_calib: bool = False):
        self._sync_voice_cvars(force=True, in_menu=self._last_voice_in_menu)
        if sync_calib:
            self.voice_overlay.sync_calib_mode(self.calib_mode)
        self._refresh_hud_overlays()
        self.update()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_voice_ui()

    def set_voice_mode(self, mode: str):
        if mode not in VOICE_MODES:
            return
        self.cfg["voice_mode"] = mode
        if mode in ("team", "all"):
            self._voice_solo.clear()
        self._save_cfg()
        self._apply_voice_change(sync_calib=True)

    def set_voice_hud_enabled(self, enabled: bool):
        self.cfg["voice_hud_enabled"] = bool(enabled)
        self._save_cfg()
        self.voice_overlay.sync_calib_mode(self.calib_mode)
        self._refresh_hud_overlays()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_voice_ui()

    def set_voice_enemy_reaction(self, enabled: bool):
        self.cfg["voice_enemy_reaction"] = bool(enabled)
        self._save_cfg()
        self._apply_voice_change()
        if self.calib_mode:
            self.voice_overlay.update()

    def set_voice_enemy_reaction_sec(self, sec: int):
        clamped = max(VOICE_REACTION_SEC_MIN, min(VOICE_REACTION_SEC_MAX, int(sec)))
        self.cfg["voice_enemy_reaction_sec"] = clamped
        self._save_cfg()
        self._apply_voice_change()

    def toggle_voice_mute(self, p_idx: int):
        p_idx = int(p_idx)
        if p_idx in self._voice_muted:
            self._voice_muted.discard(p_idx)
        else:
            self._voice_muted.add(p_idx)
            self._voice_solo.discard(p_idx)
        self._apply_voice_change()

    def toggle_voice_solo(self, p_idx: int):
        p_idx = int(p_idx)
        sync_calib = False
        if p_idx in self._voice_solo:
            self._voice_solo.discard(p_idx)
        else:
            self._voice_solo.add(p_idx)
            self._voice_muted.discard(p_idx)
            if str(self.cfg.get("voice_mode", "team")) == "off":
                self.cfg["voice_mode"] = "team"
                self._save_cfg()
                sync_calib = True
        self._apply_voice_change(sync_calib=sync_calib)

    def clear_voice_mixer(self):
        self._voice_muted.clear()
        self._voice_solo.clear()
        self._apply_voice_change()

    def resolve_player(self, query: str) -> dict | None:
        q = str(query or "").strip()
        if not q or not self.players:
            return None
        for p in self.players:
            if str(p.get("steamid", "")) == q:
                return p
        ql = q.lower()
        for p in self.players:
            if str(p.get("name", "")).strip().lower() == ql:
                return p
        partial = [p for p in self.players if ql in str(p.get("name", "")).lower()]
        if len(partial) == 1:
            return partial[0]
        return None

    def spectate_player(self, player_query: str) -> tuple[dict | None, str]:
        pl = self.resolve_player(player_query)
        if pl is None:
            return (None, "not_found")
        if self._lock_enabled:
            self.set_player_lock(False)
            if hasattr(self, "settings_win"):
                self.settings_win.refresh_state()
        with self.sync_state.lock:
            obs_slots = dict(self.sync_state.gsi_observer_slots)
            p_names = dict(self.sync_state.gsi_player_names)
        cmd = self._build_spec_cmd_for(
            str(pl.get("steamid", "")),
            str(pl.get("name", "")),
            obs_slots,
            p_names,
            0,
        )
        if not cmd or not self.netcon.send_cmd(cmd):
            return (None, "disconnected")
        self.pov_idx = int(pl["idx"])
        self._refresh_hud_overlays(force=True)
        self.update()
        return (pl, "")

    def jump_to_round(self, round_num_1based: int) -> tuple[int, int] | None:
        if not self.rounds:
            self._last_jump_status = "no_rounds"
            return None
        n_rounds = len(self.rounds)
        target_ri = max(0, min(n_rounds - 1, int(round_num_1based) - 1))
        target_tick = self._round_entry_tick(target_ri)
        now = time.monotonic()
        if not self._jump_locked_to(target_tick, now):
            return None
        self._lock_last_kill_idx = None
        self._on_manual_seek(target_tick)
        return (target_ri + 1, n_rounds)

    def set_voice_player_state(
        self,
        player_query: str,
        mute: bool | None = None,
        solo: bool | None = None,
    ) -> dict | None:
        pl = self.resolve_player(player_query)
        if pl is None:
            return None
        p_idx = int(pl["idx"])
        sync_calib = False
        if mute is True:
            self._voice_muted.add(p_idx)
            self._voice_solo.discard(p_idx)
        elif mute is False:
            self._voice_muted.discard(p_idx)
        if solo is True:
            self._voice_solo.add(p_idx)
            self._voice_muted.discard(p_idx)
            if str(self.cfg.get("voice_mode", "team")) == "off":
                self.cfg["voice_mode"] = "team"
                self._save_cfg()
                sync_calib = True
        elif solo is False:
            self._voice_solo.discard(p_idx)
        self._apply_voice_change(sync_calib=sync_calib)
        return pl

    def apply_settings(self, updates: dict) -> tuple[dict[str, object], list[str]]:
        clean, errors = validate_overlay_cfg_updates(updates)
        if errors:
            return ({}, errors)
        if not clean:
            return ({}, [])

        for k, val in clean.items():
            if k == "radar_enabled":
                self.set_radar_enabled(bool(val))
            elif k == "voice_mode":
                self.set_voice_mode(str(val))
            elif k == "voice_hud_enabled":
                self.set_voice_hud_enabled(bool(val))
            elif k == "voice_enemy_reaction":
                self.set_voice_enemy_reaction(bool(val))
            elif k == "voice_enemy_reaction_sec":
                self.set_voice_enemy_reaction_sec(int(val))
            else:
                self.cfg[k] = val

        if "player_lock_delay" in clean:
            self._lock_death_delay = float(self.cfg["player_lock_delay"])
        if "player_lock_round_lead" in clean:
            norm_lead = self.cfg["player_lock_round_lead"]
            self._lock_round_lead_auto = norm_lead == PLAYER_LOCK_ROUND_LEAD_AUTO
            self._lock_round_lead = (
                float(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC)
                if self._lock_round_lead_auto
                else float(norm_lead)
            )
            self._round_entry_cache_key = None
        if "player_lock_save_skip" in clean:
            self._lock_save_skip = bool(self.cfg["player_lock_save_skip"])
        if "player_lock_enemy_save_skip" in clean:
            self._lock_enemy_save_skip = bool(self.cfg["player_lock_enemy_save_skip"])
        if "halftime_skip" in clean:
            self._halftime_skip = bool(self.cfg["halftime_skip"])
        if "sync_offset_ticks" in clean:
            self._last_frame_floor = -1
        if "trueview_sync" in clean:
            self._desktop_radar_sig = None

        if "key_enemies" in clean or "key_settings" in clean:
            if _hotkeys_equal(self.cfg.get("key_enemies"), self.cfg.get("key_settings")):
                self.cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_enemies"])
                if _hotkeys_equal(self.cfg.get("key_enemies"), self.cfg.get("key_settings")):
                    self.cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_settings"])
            self._register_hotkeys()

        if "keys_enabled" in clean:
            self.keystroke_overlay.sync_calib_mode(self.calib_mode)
        if "strafe_enabled" in clean:
            self.strafe_overlay.sync_calib_mode(self.calib_mode)
        if "flash_enabled" in clean:
            self.flash_overlay.sync_calib_mode(self.calib_mode)
        if "next_round_enabled" in clean:
            self.next_round_overlay.sync_calib_mode(self.calib_mode)
        if "nade_chat_enabled" in clean:
            self.nade_chat_overlay.sync_calib_mode(self.calib_mode)

        if "keys_style" in clean or "keys_scale" in clean:
            self.keystroke_overlay.apply_scale()
        if "strafe_style" in clean or "strafe_scale" in clean or "strafe_width" in clean:
            self.strafe_overlay.apply_scale()
        if "flash_scale" in clean:
            self.flash_overlay.apply_scale()
        if "next_round_scale" in clean:
            self.next_round_overlay.apply_scale()
        if "nade_chat_scale" in clean:
            self.nade_chat_overlay.apply_scale()
        if "voice_scale" in clean:
            self.voice_overlay.apply_scale()

        placement_keys = {
            "rel_x",
            "rel_y",
            "rel_size",
            "stretch_43",
            "keys_rel_x",
            "keys_rel_y",
            "strafe_rel_x",
            "strafe_rel_y",
            "flash_rel_x",
            "flash_rel_y",
            "next_round_rel_x",
            "next_round_rel_y",
            "nade_chat_rel_x",
            "nade_chat_rel_y",
            "voice_rel_x",
            "voice_rel_y",
        }
        if placement_keys.intersection(clean.keys()):
            self._reposition_all_overlays()

        self._save_cfg()
        self._refresh_hud_overlays()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_labels()
            self.settings_win.refresh_state()
            self.settings_win.refresh_voice_ui()
        self.update()
        return (clean, [])

    def get_status_snapshot(self) -> dict:
        round_info = self.current_round_info()
        kill_info = self.current_locked_kill_info()
        pov_pl = next((p for p in self.players if int(p.get("idx", -1)) == self.pov_idx), None)
        cur_tick = int(round(self._exact_tick))
        start_tick = int(self._frame_ticks[0]) if self._frame_ticks else 0
        total_ticks = (
            int(self._frame_ticks[-1])
            if self._frame_ticks
            else (int(self.rounds[-1]["end_tick"]) if self.rounds else 0)
        )
        progress = (
            round(max(0.0, min(1.0, (cur_tick - start_tick) / float(total_ticks - start_tick))), 4)
            if total_ticks > start_tick
            else 0.0
        )
        if round_info is not None and 0 <= (round_info[0] - 1) < len(self.rounds):
            cur_round_obj = self.rounds[round_info[0] - 1]
            round_start_tick: int | None = int(cur_round_obj.get("start_tick", 0))
            round_end_tick: int | None = int(cur_round_obj.get("end_tick", 0))
        else:
            round_start_tick = None
            round_end_tick = None
        meta = self._get_player_frame_meta(float(cur_tick))
        if self.pov_idx in meta:
            pov_team = int(meta[self.pov_idx][0])
            pov_alive: bool | None = bool(meta[self.pov_idx][1])
        else:
            pov_team = int(pov_pl.get("init_team", 0)) if pov_pl else 0
            pov_alive = None
        match_ended = bool(
            self._lock_final_paused
            or (self.rounds and cur_tick >= int(self.rounds[-1]["end_tick"]) - 32)
        )
        skip_info = self.next_round_overlay.active_skip
        active_skip = (
            {
                "mode": skip_info[5],
                "label": skip_info[6],
                "target_round": int(skip_info[0]) + 1,
                "target_tick": int(skip_info[1]),
                "remaining_sec": round(float(skip_info[3]), 2),
            }
            if skip_info is not None
            else None
        )
        sid_by_idx = {int(p["idx"]): str(p.get("steamid", "")) for p in self.players}
        if self.has_voice and str(self.cfg.get("voice_mode", "team")) != "off":
            active_speakers = [
                {
                    "idx": int(s[0]),
                    "name": str(s[1]),
                    "steamid": sid_by_idx.get(int(s[0]), ""),
                    "team": int(s[2]),
                    "alive": bool(s[4]),
                    "is_pov": bool(s[5]),
                    "is_enemy_reaction": bool(s[7]),
                    "place": str(s[9]),
                }
                for s in self._get_active_speakers(cur_tick)
            ]
        else:
            active_speakers = []
        return {
            "demo": {
                "is_preview": bool(self._is_preview),
                "map_name": str(self.overview.get("map_name", "")),
                "tickrate": self.tickrate,
                "total_rounds": len(self.rounds),
                "has_voice": bool(self.has_voice),
                "has_keystrokes": bool(self.has_keystrokes),
                "players": [
                    {
                        "idx": int(p.get("idx", 0)),
                        "name": str(p.get("name", "")),
                        "steamid": str(p.get("steamid", "")),
                        "init_team": int(p.get("init_team", 0)),
                    }
                    for p in self.players
                ],
            },
            "playback": {
                "tick": cur_tick,
                "total_ticks": total_ticks,
                "progress": progress,
                "round": round_info[0] if round_info else None,
                "total_rounds": round_info[1] if round_info else len(self.rounds),
                "round_start_tick": round_start_tick,
                "round_end_tick": round_end_tick,
                "is_playing": bool(self._is_playing),
                "playback_rate": round(float(self._playback_rate), 3),
                "pov_idx": int(self.pov_idx),
                "pov_steamid": str(pov_pl.get("steamid", "")) if pov_pl else "",
                "pov_name": str(pov_pl.get("name", "")) if pov_pl else "",
                "pov_team": pov_team,
                "pov_alive": pov_alive,
                "enemies_visible": not bool(self.pov_mode),
                "calib_mode": bool(self.calib_mode),
                "active_skip": active_skip,
                "final_round_paused": bool(self._lock_final_paused),
                "match_ended": match_ended,
            },
            "player_lock": {
                "enabled": bool(self._lock_enabled),
                "target_steamid": self._lock_target_sid,
                "target_name": self._lock_target_name,
                "death_delay": int(self.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)),
                "round_lead": self.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT),
                "save_skip": bool(self._lock_save_skip),
                "enemy_save_skip": bool(self._lock_enemy_save_skip),
                "halftime_skip": bool(self._halftime_skip),
                "kill_current": kill_info[0] if kill_info else None,
                "kill_total": kill_info[1] if kill_info else 0,
            },
            "voice": {
                "mode": str(self.cfg.get("voice_mode", "team")),
                "hud_enabled": bool(self.cfg.get("voice_hud_enabled", True)),
                "enemy_reaction": bool(self.cfg.get("voice_enemy_reaction", False)),
                "enemy_reaction_sec": int(self.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT)),
                "muted_steamids": [sid_by_idx[i] for i in sorted(self._voice_muted) if i in sid_by_idx],
                "solo_steamids": [sid_by_idx[i] for i in sorted(self._voice_solo) if i in sid_by_idx],
                "active_speakers": active_speakers,
            },
        }

    def _voice_interval_state(
        self, p_idx: int, cur_tick: int, hold_ticks: int, fade_ticks: int
    ) -> tuple[int, float] | None:
        starts = self._voice_starts[p_idx]
        pos = bisect.bisect_right(starts, cur_tick) - 1
        if pos < 0:
            return None
        iv_start, iv_end = self.voice_intervals[p_idx][pos]
        if cur_tick < iv_start or cur_tick > iv_end + hold_ticks + fade_ticks:
            return None
        if cur_tick <= iv_end + hold_ticks:
            alpha = 1.0
        else:
            alpha = max(0.0, 1.0 - (cur_tick - (iv_end + hold_ticks)) / float(fade_ticks))
        return (int(iv_start), alpha) if alpha > 0.02 else None

    def _get_active_speakers(self, cur_tick: int) -> list[tuple[int, str, int, QColor, bool, bool, float, bool, float, str]]:
        allowed, use_all = self._effective_voice_pidxs(cur_tick=cur_tick)
        if (not use_all and not allowed) or not self.voice_intervals or not self.frames:
            return []

        state_by_idx = self._get_player_frame_meta(float(cur_tick))
        pov_team, team_pidxs = self._pov_team_pidxs(state_by_idx)
        reaction_map = self._active_enemy_reaction_map(cur_tick=cur_tick, team_pidxs=team_pidxs)

        hold_ticks = int(round(VOICE_HOLD_SEC * self.tickrate))
        fade_ticks = max(1, int(round(VOICE_FADE_SEC * self.tickrate)))

        active: list[tuple[int, int, str, int, QColor, bool, bool, bool, float, bool, float, str]] = []
        for p_idx, p_ivs in enumerate(self.voice_intervals):
            if not p_ivs or p_idx >= len(self._voice_starts):
                continue
            if not use_all and p_idx not in allowed:
                continue
            if p_idx in state_by_idx:
                p_team, is_alive, p_color = state_by_idx[p_idx]
            else:
                pl = next((p for p in self.players if int(p.get("idx", -1)) == p_idx), None)
                p_team = int(pl.get("init_team", 0)) if pl else 0
                is_alive = False
                p_color = "gray"
            is_enemy = pov_team in (2, 3) and p_team in (2, 3) and p_team != pov_team
            is_pov = bool(self._voice_spectating_player and p_idx == self.pov_idx)
            is_reaction = p_idx in reaction_map
            reaction_frac = reaction_map.get(p_idx, 0.0)

            iv_state = self._voice_interval_state(p_idx, cur_tick, hold_ticks, fade_ticks)
            if iv_state is None:
                continue
            iv_start, alpha = iv_state
            dot_col = VOICE_PLAYER_COLORS.get(p_color, VOICE_PLAYER_COLORS["gray"])
            name = self._player_names.get(p_idx, "Player")
            place = self._get_place_at(p_idx, cur_tick) if (is_alive and not is_reaction) else ""
            active.append(
                (iv_start, p_idx, name, p_team, dot_col, is_alive, is_pov, is_enemy, alpha, is_reaction, reaction_frac, place)
            )

        active.sort(key=lambda item: (item[0], item[1]))
        if len(active) > VOICE_MAX_ROWS:
            active.sort(key=lambda item: (0 if (item[9] or item[6]) else (2 if item[7] else 1), item[0], item[1]))
            active = active[:VOICE_MAX_ROWS]
            active.sort(key=lambda item: (item[0], item[1]))
        return [
            (p_idx, name, p_team, dot_col, is_alive, is_pov, alpha, is_reaction, reaction_frac, place)
            for _, p_idx, name, p_team, dot_col, is_alive, is_pov, _, alpha, is_reaction, reaction_frac, place in active
        ]

    def _get_radar_speaking_alphas(self, cur_tick: int) -> dict[int, float]:
        allowed, use_all = self._effective_voice_pidxs(cur_tick=cur_tick)
        if (not use_all and not allowed) or not self.voice_intervals:
            return {}

        hold_ticks = int(round(VOICE_HOLD_SEC * self.tickrate))
        fade_ticks = max(1, int(round(VOICE_FADE_SEC * self.tickrate)))
        out: dict[int, float] = {}
        for p_idx, p_ivs in enumerate(self.voice_intervals):
            if p_idx == self.pov_idx or not p_ivs or p_idx >= len(self._voice_starts):
                continue
            if not use_all and p_idx not in allowed:
                continue
            iv_state = self._voice_interval_state(p_idx, cur_tick, hold_ticks, fade_ticks)
            if iv_state is not None:
                out[p_idx] = iv_state[1]
        return out

    def _update_last_seen_and_deaths(self, f_idx: int):
        if not self.frames:
            return
        cur_tick = self.frames[f_idx][0]
        round_start_tick = self._current_round_start_tick(cur_tick)
        max_win = int(max(Q_DECAY_SEC, DEATH_X_DECAY_SEC) * self.tickrate)
        self.last_seen.clear()
        self.last_seen_c4 = None
        self.was_spotted_before_death.clear()
        self.death_ticks.clear()

        start_i = f_idx
        while (
            start_i > 0
            and cur_tick - self.frames[start_i - 1][0] <= max_win
            and self.frames[start_i - 1][0] >= round_start_tick
        ):
            start_i -= 1

        prev_alive: dict[int, int] = {}
        for i in range(start_i, f_idx + 1):
            t, _, p_states = self.frames[i]
            pov_st = next((p for p in p_states if p[0] == self.pov_idx), None)
            if not pov_st:
                continue
            pov_team = pov_st[5]
            teammates = {p[0] for p in p_states if p[5] == pov_team}
            for p in p_states:
                p_id, px, py, _, _, p_team, p_alive, _, _, spot_idxs = p[:10]
                was_alive = prev_alive.get(p_id, p_alive)
                if was_alive == 1 and p_alive == 0:
                    self.death_ticks[p_id] = t
                    if p_team != pov_team:
                        spotted_at_death = any(s in teammates for s in spot_idxs)
                        if not spotted_at_death and self.c4_per_frame and i < len(self.c4_per_frame):
                            c4_f = self.c4_per_frame[i]
                            if c4_f is not None and c4_f[0] == "carried" and c4_f[4] == p_id:
                                spotted_at_death = any(s in teammates for s in c4_f[5])
                        if spotted_at_death:
                            self.was_spotted_before_death.add(p_id)
                        else:
                            self.was_spotted_before_death.discard(p_id)
                elif was_alive == 0 and p_alive == 1:
                    self.death_ticks.pop(p_id, None)
                    self.was_spotted_before_death.discard(p_id)
                prev_alive[p_id] = p_alive

                if p_team == pov_team:
                    continue

                if not p_alive:
                    self.last_seen.pop(p_id, None)
                    continue

                spotted = any(s in teammates for s in spot_idxs)
                if spotted and (cur_tick - t) <= max_win:
                    self.last_seen[p_id] = {"x": px, "y": py, "tick": t, "active": i == f_idx}
                elif p_id in self.last_seen and i == f_idx:
                    self.last_seen[p_id]["active"] = False

        cur_p_states = self.frames[f_idx][2]
        pov_st_now = next((p for p in cur_p_states if p[0] == self.pov_idx), None)
        if pov_st_now is not None and pov_st_now[5] == 3 and self.c4_per_frame:
            c4_win = int(C4_DECAY_SEC * self.tickrate)
            for i in range(f_idx, -1, -1):
                t_i, _, p_states_i = self.frames[i]
                if t_i < round_start_tick or cur_tick - t_i > c4_win:
                    break
                c4_f = self.c4_per_frame[i]
                if c4_f is None:
                    break
                st_i, bx_i, by_i, bz_i, carrier_i, spot_idxs_i = c4_f
                ct_ids = {p[0] for p in p_states_i if p[5] == 3}
                if st_i == "carried" and carrier_i >= 0:
                    cp = next((p for p in p_states_i if p[0] == carrier_i), None)
                    if (
                        cp is not None
                        and cp[6] == 1
                        and cp[5] != 3
                        and (any(s in ct_ids for s in cp[9]) or any(s in ct_ids for s in spot_idxs_i))
                    ):
                        self.last_seen_c4 = {
                            "x": cp[1],
                            "y": cp[2],
                            "z": cp[3],
                            "tick": t_i,
                            "style": "carried_enemy",
                            "carrier_id": carrier_i,
                            "active": (i == f_idx),
                        }
                        break
                elif st_i in ("dropped", "planted") and any(s in ct_ids for s in spot_idxs_i):
                    self.last_seen_c4 = {
                        "x": bx_i,
                        "y": by_i,
                        "z": bz_i,
                        "tick": t_i,
                        "style": "planted" if st_i == "planted" else "dropped_ct",
                        "carrier_id": -1,
                        "active": (i == f_idx),
                    }
                    break

    def _sync_tick_from_gsi(
        self,
        now: float,
        gsi_live: dict,
        pos_seq: int,
        timer_seq: int,
        timer_delta_sec: float,
        timer_wall_dt: float,
        gsi_phase: str = "",
        gsi_phase_ends_in: float = -1.0,
        gsi_phase_fresh: bool = False,
        pos_change_ts: float = 0.0,
        obs_sid: str = "",
    ):
        pos_updated = False
        if pos_seq != self._last_pos_seq:
            self._last_pos_seq = pos_seq
            obs_idx = self.sid_to_idx.get(obs_sid) if obs_sid else self.pov_idx
            matched, match_err, used_others_only = self._match_tick_from_gsi(
                gsi_live,
                gsi_phase,
                gsi_phase_ends_in,
                gsi_phase_fresh,
                exclude_idx=obs_idx,
            )
            if matched is not None:
                anchor_ts = (
                    pos_change_ts
                    if (pos_change_ts > 0.0 and -0.05 <= (now - pos_change_ts) <= 0.25)
                    else now
                )
                new_tick = self._frame_to_tick(matched)
                if used_others_only and match_err < 12.0 and obs_idx == self.pov_idx and obs_sid:
                    self._update_trueview_live_lead(new_tick, gsi_live, obs_sid)
                dt_wall = (anchor_ts - self._pos_match_ts) if self._pos_match_ts > 0.0 else 0.0
                tick_diff = new_tick - self._anchor_tick
                if 0.0 < tick_diff <= 32.0:
                    self._is_playing = True
                    if 0.02 <= dt_wall <= 0.5:
                        est_rate = max(0.15, min(4.0, tick_diff / (self.tickrate * dt_wall)))
                        self._playback_rate = 0.8 * self._playback_rate + 0.2 * est_rate
                elif tick_diff < -16.0 or tick_diff > 64.0:
                    self._is_playing = False
                    pending = self._lock_pending_target_tick
                    is_auto_landing = pending is not None and (pending - 96) <= new_tick <= (pending + 450)
                    if self._pos_match_ts > 0.0 and not is_auto_landing:
                        self._on_manual_seek(int(round(new_tick)), clear_pending=True)
                self.exact_frame = matched
                self._anchor_tick = new_tick
                self._anchor_ts = anchor_ts
                self._pos_match_ts = anchor_ts
                pos_updated = True

        if timer_seq != self._last_timer_seq:
            self._last_timer_seq = timer_seq
            self._timer_alive_ts = now
            if 0.03 <= timer_wall_dt <= 1.0 and timer_delta_sec > 0.0:
                est_rate = max(0.15, min(4.0, timer_delta_sec / timer_wall_dt))
                self._playback_rate = 0.75 * self._playback_rate + 0.25 * est_rate
            if not pos_updated and (now - self._pos_match_ts) >= 0.08:
                max_tick = float(self._frame_ticks[-1]) if self._frame_ticks else self._anchor_tick
                self._anchor_tick = min(max_tick, self._anchor_tick + min(32.0, timer_delta_sec * self.tickrate))
                self._anchor_ts = now
                self._is_playing = True
                self.exact_frame = self._tick_to_frame(self._anchor_tick)

        pause_timeout = max(0.32, 0.22 / max(0.25, self._playback_rate))
        pos_active = (now - self._pos_match_ts) < 0.20
        timer_active = (now - self._timer_alive_ts) < pause_timeout
        if self._is_playing and (pos_active or timer_active):
            max_extrap = (
                max(6.0, 0.16 * self.tickrate * self._playback_rate)
                if pos_active
                else max(10.0, 0.18 * self.tickrate * self._playback_rate)
            )
            self._exact_tick = self._anchor_tick + min(
                max_extrap, max(0.0, now - self._anchor_ts) * self.tickrate * self._playback_rate
            )
            if self._frame_ticks:
                self._exact_tick = min(float(self._frame_ticks[-1]), self._exact_tick)
            if not pos_active:
                self.exact_frame = self._tick_to_frame(self._exact_tick)
        elif pos_updated:
            self._exact_tick = self._anchor_tick
        elif self._is_playing:
            self._anchor_tick = self._exact_tick
            self._is_playing = False

    def _clear_web_overlay_state(self, has_web_clients: bool):
        if has_web_clients and self.web_overlay_server is not None:
            self.web_overlay_server.clear()
        self._web_overlay_last_vmask = 0
        self._web_overlay_next_push_ts = 0.0
        self._radar_web_capture_pending = False
        self._radar_web_captured_rgba = None

    def _update_pov_from_lock_or_obs(self, obs_sid: str):
        if self._lock_enabled and self._lock_target_idx is not None:
            desired_pov = (
                self.sid_to_idx[self._lock_final_spec_sid]
                if (self._lock_final_spec_sid and self._lock_final_spec_sid in self.sid_to_idx)
                else self._lock_target_idx
            )
            if self.pov_idx != desired_pov:
                self.pov_idx = desired_pov
                self._last_frame_floor = -1
                self._reset_trueview_live_state(clear_detected=False)
        elif obs_sid and obs_sid in self.sid_to_idx:
            new_pov = self.sid_to_idx[obs_sid]
            if new_pov != self.pov_idx:
                self.pov_idx = new_pov
                self._last_frame_floor = -1
                self._reset_trueview_live_state(clear_detected=False)

    @staticmethod
    def _sync_desktop_child(
        child: _DraggableHudOverlay,
        active: bool,
        cs_rect: tuple[int, int, int, int, bool],
        should_show_desktop: bool,
        *,
        click_through: bool = True,
        no_activate: bool | None = None,
    ):
        if active:
            child.update_placement(cs_rect)
            if should_show_desktop and not child.isVisible():
                child.overlay._hud_paint_sigs.pop(child.ENABLED_KEY, None)
                child.show()
                _apply_win32_overlay_styles(int(child.winId()), click_through=click_through, no_activate=no_activate)
        elif child.isVisible():
            child.hide()
            child.overlay._hud_paint_sigs.pop(child.ENABLED_KEY, None)

    def _on_tick(self):
        now = time.monotonic()
        cs_rect = find_cs2_client_rect()
        self._sync_refresh_rate(now, cs_rect=cs_rect)

        with self.sync_state.lock:
            gsi_ok = self.sync_state.gsi_connected and (now - self.sync_state.gsi_last_ts < 5.0)
            activity = self.sync_state.activity
            obs_sid = self.sync_state.observed_steamid
            gsi_live = self.sync_state.gsi_live_poses
            pos_seq = self.sync_state.gsi_pos_seq
            pos_change_ts = self.sync_state.gsi_last_change_ts
            timer_seq = self.sync_state.gsi_timer_seq
            timer_delta_sec = self.sync_state.gsi_timer_delta_sec
            timer_wall_dt = self.sync_state.gsi_timer_wall_dt
            gsi_phase = self.sync_state.gsi_phase
            gsi_phase_ends_in = self.sync_state.gsi_phase_ends_in
            gsi_phase_ts = self.sync_state.gsi_phase_ts
            obs_slots = dict(self.sync_state.gsi_observer_slots)
            p_names = dict(self.sync_state.gsi_player_names)
            netcon_ok = self.sync_state.netcon_connected
        gsi_phase_fresh = bool(gsi_ok and gsi_phase_ts > 0.0 and (now - gsi_phase_ts) < 1.5)
        in_menu = gsi_ok and (activity == "menu")
        just_connected = netcon_ok and not self._last_voice_netcon
        just_entered_demo = (gsi_ok and not in_menu) and self._last_voice_in_menu
        self._last_voice_netcon = netcon_ok
        self._last_voice_in_menu = in_menu or not gsi_ok
        self._voice_spectating_player = bool(self._lock_enabled or not gsi_ok or (obs_sid and obs_sid in self.sid_to_idx))

        self._cs2_foreground = bool(cs_rect and cs_rect[4])
        has_web_clients = bool(self.web_overlay_server is not None and self.web_overlay_server.has_clients())

        if not self.calib_mode:
            if self._is_preview:
                self._hide_all_overlays()
                self._clear_web_overlay_state(has_web_clients)
                return
            if in_menu:
                self._menu_clear_streak = 0
            else:
                self._menu_clear_streak = min(10, self._menu_clear_streak + 1)

            in_game = bool(cs_rect and not in_menu and self._menu_clear_streak >= 2)
            should_show_desktop = bool(in_game and cs_rect[4])
            should_show_web = bool(has_web_clients and in_game)
            if not should_show_desktop:
                self._hide_all_overlays()
            if not should_show_desktop and not should_show_web:
                self._clear_web_overlay_state(has_web_clients)
                if gsi_ok and not in_menu:
                    self._update_pov_from_lock_or_obs(obs_sid)
                    if gsi_live:
                        self._sync_tick_from_gsi(
                            now,
                            gsi_live,
                            pos_seq,
                            timer_seq,
                            timer_delta_sec,
                            timer_wall_dt,
                            gsi_phase,
                            gsi_phase_ends_in,
                            gsi_phase_fresh,
                            pos_change_ts,
                            obs_sid,
                        )
                    self._sync_voice_cvars(force=just_connected or just_entered_demo, netcon_ok=netcon_ok, in_menu=in_menu)
                else:
                    self._sync_voice_cvars(netcon_ok=netcon_ok, in_menu=True)
                return

            if self.cfg.get("radar_enabled", True):
                self._apply_saved_placement(cs_rect)
                if should_show_desktop and not self.isVisible():
                    self.show()
                    self._apply_win32_styles(click_through=True)
            elif self.isVisible():
                self.hide()

            self._sync_desktop_child(
                self.keystroke_overlay,
                bool(self.cfg.get("keys_enabled", True) and self.has_keystrokes),
                cs_rect,
                should_show_desktop,
            )
            self._sync_desktop_child(
                self.strafe_overlay,
                bool(self.cfg.get("strafe_enabled", True)),
                cs_rect,
                should_show_desktop,
            )
        else:
            fg_ok = _is_cs2_or_self_foreground()
            should_show_desktop = fg_ok
            should_show_web = has_web_clients
            if not fg_ok:
                self._hide_all_overlays()
            else:
                if self.cfg.get("radar_enabled", True):
                    if not self.isVisible():
                        self._apply_saved_placement(cs_rect)
                        self.show()
                        self._apply_win32_styles(click_through=False)
                elif self.isVisible():
                    self.hide()
                for child in self._hud_overlays():
                    if child.is_enabled() and not child.isVisible():
                        child.sync_calib_mode(True)
                    elif not child.is_enabled() and child.isVisible():
                        child.hide()

        self._update_pov_from_lock_or_obs(obs_sid)

        if gsi_ok and gsi_live:
            self._sync_tick_from_gsi(
                now,
                gsi_live,
                pos_seq,
                timer_seq,
                timer_delta_sec,
                timer_wall_dt,
                gsi_phase,
                gsi_phase_ends_in,
                gsi_phase_fresh,
                pos_change_ts,
                obs_sid,
            )

        prev_rt = self._demo_render_ts
        dt_render = min(0.1, max(0.0, now - prev_rt)) if prev_rt > 0.0 else 0.0
        self._demo_render_ts = now
        if self._is_playing and dt_render > 0.0:
            self._demo_render_tick += dt_render * self.tickrate * self._playback_rate
            err = self._exact_tick - self._demo_render_tick
            if abs(err) > 6.0:
                self._demo_render_tick = self._exact_tick
            else:
                self._demo_render_tick += err * min(1.0, dt_render * 10.0)
        else:
            self._demo_render_tick = self._exact_tick
        if self._frame_ticks:
            self._demo_render_tick = max(
                float(self._frame_ticks[0]),
                min(float(self._frame_ticks[-1]), self._demo_render_tick),
            )

        rt = self._render_tick()
        cur_floor = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(rt)))) if self.frames else 0
        if cur_floor != self._last_frame_floor:
            self._last_frame_floor = cur_floor
            self._update_last_seen_and_deaths(cur_floor)

        tab_held = bool(self._cs2_foreground and not self.calib_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        self._refresh_hud_overlays(force=False, now=now, tab_held=tab_held)
        self._poll_skip_cancel_key(cs_rect)
        self._sync_voice_cvars(force=just_connected or just_entered_demo, netcon_ok=netcon_ok, in_menu=in_menu)
        self._update_player_lock(
            now,
            gsi_ok,
            activity,
            obs_sid,
            obs_slots,
            p_names,
            gsi_phase,
            gsi_phase_ends_in,
            gsi_phase_fresh,
        )
        self._update_halftime_skip(now, gsi_ok, activity, obs_slots, p_names)
        if self.calib_mode:
            self.settings_win.refresh_info()
            self.settings_win.refresh_voice_ui()
        if not self.calib_mode and cs_rect:
            self._sync_desktop_child(
                self.flash_overlay,
                bool(self.cfg.get("flash_enabled", True) and self.flash_overlay.active_hits),
                cs_rect,
                should_show_desktop,
            )
            self._sync_desktop_child(
                self.voice_overlay,
                bool(self.voice_overlay.is_enabled() and self.voice_overlay.active_speakers),
                cs_rect,
                should_show_desktop,
            )
            self._sync_desktop_child(
                self.next_round_overlay,
                bool(self.cfg.get("next_round_enabled", True) and self.next_round_overlay.active_skip is not None),
                cs_rect,
                should_show_desktop,
                click_through=False,
                no_activate=True,
            )
            self._sync_desktop_child(
                self.nade_chat_overlay,
                bool(self.cfg.get("nade_chat_enabled", True) and self.nade_chat_overlay.active_messages),
                cs_rect,
                should_show_desktop,
            )
        if should_show_web:
            ref_rect = cs_rect[:4] if cs_rect else self._ref_rect()
            self._push_web_overlay_frame(now, ref_rect)
        if should_show_web and self.isVisible() and self.cfg.get("radar_enabled", True):
            if self._web_overlay_last_vmask == 0 or now >= (self._web_overlay_next_push_ts - 0.006):
                self._radar_web_capture_pending = True
        else:
            self._radar_web_capture_pending = False
            self._radar_web_captured_rgba = None
        if self.isVisible():
            radar_sig = (
                self.width(),
                self.height(),
                round(rt, 4),
                self.pov_idx,
                self.pov_mode,
                self.calib_mode,
                tab_held,
                self.cfg.get("rotate"),
                self.cfg.get("always_centered"),
                self.cfg.get("square"),
                self.cfg.get("stretch_43"),
                self.cfg.get("radar_scale"),
                self.cfg.get("icon_scale"),
                self.cfg.get("bg_alpha"),
                self.cfg.get("hud_color"),
                self.cfg.get("radar_utility"),
                self.cfg.get("radar_elev_arrows"),
                round(self._trueview_pov_lead_ticks()[0], 2),
                self._noise_circle,
                round(self._lower_floor_blend, 3),
            )
            if self._radar_web_capture_pending or radar_sig != self._desktop_radar_sig:
                self._desktop_radar_sig = radar_sig
                self.update()
        else:
            self._desktop_radar_sig = None

    def _render_widget_rgba(self, layer_id: int, widget: QWidget) -> tuple[int, int, bytes] | None:
        w = widget.width()
        h = widget.height()
        if w <= 0 or h <= 0:
            return None
        buf = self._web_overlay_img_bufs.get(layer_id)
        if buf is None or buf.width() != w or buf.height() != h:
            buf = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
            self._web_overlay_img_bufs[layer_id] = buf
        buf.fill(0)
        if layer_id == 0:
            bp = QPainter(buf)
            self._paint_radar(bp)
            bp.end()
        else:
            widget.render(buf, QPoint(0, 0), QRegion(), QWidget.DrawWindowBackground | QWidget.DrawChildren)
        rgba = buf.convertToFormat(QImage.Format_RGBA8888)
        nbytes = w * h * 4
        return (w, h, bytes(rgba.constBits())[:nbytes])

    def _push_web_overlay_frame(self, now: float, ref_rect: tuple[int, int, int, int]):
        if self.web_overlay_server is None:
            return
        period = 1.0 / WEB_OVERLAY_FPS
        if self._web_overlay_last_vmask != 0 and now < self._web_overlay_next_push_ts:
            return
        if self._web_overlay_next_push_ts <= 0.0 or (now - self._web_overlay_next_push_ts) > period * 2.0:
            self._web_overlay_next_push_ts = now + period
        else:
            self._web_overlay_next_push_ts += period

        cx, cy, cw, ch = ref_rect
        cw = max(1, min(65535, int(cw)))
        ch = max(1, min(65535, int(ch)))
        rt = self._render_tick()
        tab_hidden = bool(self._cs2_foreground and not self.calib_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))

        layer_specs: list[tuple[int, QWidget, bool, object]] = [
            (
                0,
                self,
                bool(self.cfg.get("radar_enabled", True) and not tab_hidden),
                (
                    self.width(),
                    self.height(),
                    round(rt, 3),
                    self.pov_idx,
                    self.pov_mode,
                    self.calib_mode,
                    self.cfg.get("rotate"),
                    self.cfg.get("always_centered"),
                    self.cfg.get("square"),
                    self.cfg.get("stretch_43"),
                    self.cfg.get("radar_scale"),
                    self.cfg.get("icon_scale"),
                    self.cfg.get("bg_alpha"),
                    self.cfg.get("hud_color"),
                    self.cfg.get("radar_utility"),
                    self.cfg.get("radar_elev_arrows"),
                    round(self._trueview_pov_lead_ticks()[0], 2),
                    self._noise_circle,
                    round(self._lower_floor_blend, 3),
                ),
            ),
            (
                1,
                self.keystroke_overlay,
                bool(self.cfg.get("keys_enabled", True) and (self.calib_mode or self.has_keystrokes)),
                (
                    self.keystroke_overlay.width(),
                    self.keystroke_overlay.height(),
                    self.keystroke_overlay.display_mask,
                    self.cfg.get("keys_style"),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("keys_scale"),
                    self.calib_mode,
                ),
            ),
            (
                2,
                self.strafe_overlay,
                bool(self.cfg.get("strafe_enabled", True)),
                (
                    self.strafe_overlay.width(),
                    self.strafe_overlay.height(),
                    round(self.strafe_overlay.display_speed, 1),
                    self.strafe_overlay.weapon_max_speed,
                    self.strafe_overlay.is_airborne,
                    int(round(rt)),
                    len(self.strafe_overlay.spans),
                    len(self.strafe_overlay.recent_shots),
                    len(self.strafe_overlay.vel_samples),
                    self.cfg.get("strafe_style"),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("strafe_width"),
                    self.cfg.get("strafe_window_sec"),
                    self.cfg.get("strafe_scale"),
                    self.calib_mode,
                ),
            ),
            (
                3,
                self.flash_overlay,
                bool(self.cfg.get("flash_enabled", True) and (self.calib_mode or bool(self.flash_overlay.active_hits))),
                (
                    self.flash_overlay.width(),
                    self.flash_overlay.height(),
                    tuple(self.flash_overlay.active_hits),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("flash_scale"),
                    self.calib_mode,
                ),
            ),
            (
                4,
                self.voice_overlay,
                bool(self.voice_overlay.is_enabled() and (self.calib_mode or bool(self.voice_overlay.active_speakers))),
                (
                    self.voice_overlay.width(),
                    self.voice_overlay.height(),
                    tuple(
                        (s[0], s[1], s[2], s[3].rgba(), s[4], s[5], round(s[6], 2), s[7], round(s[8], 2), s[9])
                        for s in self.voice_overlay.active_speakers
                    ),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("voice_scale"),
                    self.calib_mode,
                ),
            ),
            (
                5,
                self.next_round_overlay,
                bool(
                    self.cfg.get("next_round_enabled", True)
                    and (self.calib_mode or self.next_round_overlay.active_skip is not None)
                ),
                (
                    self.next_round_overlay.width(),
                    self.next_round_overlay.height(),
                    self.next_round_overlay.active_skip,
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("next_round_scale"),
                    self.calib_mode,
                ),
            ),
            (
                6,
                self.nade_chat_overlay,
                bool(
                    self.cfg.get("nade_chat_enabled", True)
                    and (self.calib_mode or bool(self.nade_chat_overlay.active_messages))
                ),
                (
                    self.nade_chat_overlay.width(),
                    self.nade_chat_overlay.height(),
                    tuple(
                        (m[0], m[1].rgba(), m[2], m[3], round(m[4], 2), m[5])
                        for m in self.nade_chat_overlay.active_messages
                    ),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("nade_chat_scale"),
                    self.calib_mode,
                ),
            ),
        ]

        vmask = 0
        updated: dict[int, tuple[int, int, int, int, bytes | None]] = {}
        for lid, widget, active, sig in layer_specs:
            if not active or tab_hidden:
                continue
            rx = widget.x() - cx
            ry = widget.y() - cy
            w = widget.width()
            h = widget.height()
            if w <= 0 or h <= 0:
                continue
            vmask |= 1 << lid
            prev = self._web_overlay_layer_sigs.get(lid)
            if prev is None or prev[0] != sig:
                if lid == 0 and self._radar_web_captured_rgba is not None and self._radar_web_captured_rgba[:2] == (w, h):
                    rendered = self._radar_web_captured_rgba
                    self._radar_web_captured_rgba = None
                else:
                    rendered = self._render_widget_rgba(lid, widget)
                if rendered is not None:
                    rw, rh, rgba = rendered
                    updated[lid] = (rx, ry, rw, rh, rgba)
                    self._web_overlay_layer_sigs[lid] = (sig, rx, ry)
            elif prev[1] != rx or prev[2] != ry:
                updated[lid] = (rx, ry, w, h, None)
                self._web_overlay_layer_sigs[lid] = (sig, rx, ry)
        self._radar_web_captured_rgba = None

        if updated or self._web_overlay_last_canvas != (cw, ch) or self._web_overlay_last_vmask != vmask:
            self._web_overlay_last_canvas = (cw, ch)
            self._web_overlay_last_vmask = vmask
            self.web_overlay_server.publish_frame(cw, ch, vmask, updated)

    def _clear_drag_state(self):
        self.drag_mode = None
        self.drag_origin = None
        self._drag_ref_rect = None
        self.resize_start_pos = None

    def _is_in_resize_zone(self, pos: QPointF) -> bool:
        w, h = float(self.width()), float(self.height())
        return pos.x() >= w - 34 and pos.y() >= h - 34

    def _update_calib_cursor(self, pos: QPointF):
        if not self.calib_mode:
            return
        self.setCursor(Qt.SizeFDiagCursor if self._is_in_resize_zone(pos) else Qt.SizeAllCursor)

    def enterEvent(self, event):
        if self.calib_mode:
            self._update_calib_cursor(event.position())
        super().enterEvent(event)

    def mousePressEvent(self, event):
        if self.calib_mode and event.button() == Qt.LeftButton:
            pos = event.position()
            self._drag_ref_rect = self._ref_rect()
            if self._is_in_resize_zone(pos):
                self.drag_mode = "resize"
                self.resize_start_pos = event.globalPosition().toPoint()
                self.resize_start_size = self.radar_size()
            else:
                self.drag_mode = "move"
                self.drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if not self.calib_mode:
            self._clear_drag_state()
            return
        if self.drag_mode is not None and not (event.buttons() & Qt.LeftButton):
            self._clear_drag_state()
            self._update_calib_cursor(event.position())
            return
        if self.drag_mode == "move" and self.drag_origin is not None:
            cx, cy, cw, ch = self._drag_ref_rect or self._ref_rect()
            raw_pos = event.globalPosition().toPoint() - self.drag_origin
            nx = max(cx, min(raw_pos.x(), cx + max(0, cw - self.width())))
            ny = max(cy, min(raw_pos.y(), cy + max(0, ch - self.height())))
            self.move(nx, ny)
            self.cfg["rel_x"] = (nx - cx) / max(1, cw)
            self.cfg["rel_y"] = (ny - cy) / max(1, ch)
        elif self.drag_mode == "resize" and self.resize_start_pos is not None:
            gp = event.globalPosition().toPoint()
            dx_s = (gp.x() - self.resize_start_pos.x()) / max(0.01, self._x_stretch())
            dy_s = gp.y() - self.resize_start_pos.y()
            delta = int(round(dx_s if abs(dx_s) >= abs(dy_s) else dy_s))
            new_h = max(160, min(720, self.resize_start_size + delta))
            self._resize_by_height(new_h)
            self.settings_win.refresh_labels()
            _, _, _, ch = self._drag_ref_rect or self._ref_rect()
            self.cfg["rel_size"] = new_h / max(1, ch)
        else:
            self._update_calib_cursor(event.position())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            had_drag = self.drag_mode is not None
            self._clear_drag_state()
            if had_drag:
                self._save_cfg_debounced()
        if self.calib_mode:
            self._update_calib_cursor(event.position())

    def focusOutEvent(self, event):
        self._clear_drag_state()
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._clear_drag_state()
        super().hideEvent(event)

    def wheelEvent(self, event):
        if not self.calib_mode:
            return
        dy = event.angleDelta().y()
        if dy == 0:
            return
        accum = getattr(self, "_wheel_accum", 0.0) + dy / 120.0
        delta = int(round(accum * 16.0))
        if delta == 0:
            self._wheel_accum = accum
            return
        self._wheel_accum = 0.0
        new_h = max(160, min(720, self.radar_size() + delta))
        self._resize_by_height(new_h)
        self.settings_win.refresh_labels()
        _, _, _, ch = self._ref_rect()
        self.cfg["rel_size"] = new_h / max(1, ch)
        self._save_cfg_debounced()
        self.update()

    def _trueview_pov_lead_ticks(self) -> tuple[float, float | None, str]:
        if self._is_preview or not bool(self.cfg.get("trueview_sync", TRUEVIEW_SYNC_DEFAULT)):
            return (0.0, None, "off")
        ping = self._player_pings.get(self.pov_idx)
        if self._tv_live_lead is not None:
            return (self._tv_live_lead, ping, "live")
        if self._tv_detected_on is False:
            return (0.0, ping, "live")
        eff_ping = ping if ping is not None else TRUEVIEW_FALLBACK_PING_MS
        est = max(0.0, min(TRUEVIEW_MAX_LEAD_TICKS, eff_ping * self.tickrate / 1000.0 + TRUEVIEW_INTERP_BASE_TICKS))
        return (est, ping, "est")

    def _interp_player_pose_at(self, tick: float, p_idx: int) -> tuple[float, float, float, float] | None:
        if not self.frames:
            return None
        n = len(self.frames)
        rf = max(0.0, min(float(n - 1), self._tick_to_frame(tick)))
        idx1 = int(rf)
        idx2 = min(n - 1, idx1 + 1)
        u = rf - idx1
        f1 = self.frames[idx1]
        p1 = next((p for p in f1[2] if p[0] == p_idx), None)
        if p1 is None or p1[6] != 1:
            return None
        if idx2 == idx1 or u <= 1e-4:
            return (p1[1], p1[2], p1[3], p1[4])
        p2 = next((p for p in self.frames[idx2][2] if p[0] == p_idx), None)
        if p2 is None or p2[6] != 1 or (p2[1] - p1[1]) ** 2 + (p2[2] - p1[2]) ** 2 > 250.0 * 250.0:
            return (p1[1], p1[2], p1[3], p1[4])
        idx0 = idx1 - 1 if (idx1 > 0 and (f1[0] - self.frames[idx1 - 1][0]) <= 4) else idx1
        idx3 = idx2 + 1 if (idx2 + 1 < n and (self.frames[idx2 + 1][0] - self.frames[idx2][0]) <= 4) else idx2
        p0 = next((p for p in self.frames[idx0][2] if p[0] == p_idx), None) if idx0 != idx1 else None
        if p0 is None or p0[6] != 1 or (p1[1] - p0[1]) ** 2 + (p1[2] - p0[2]) ** 2 > 250.0 * 250.0:
            p0 = p1
        p3 = next((p for p in self.frames[idx3][2] if p[0] == p_idx), None) if idx3 != idx2 else None
        if p3 is None or p3[6] != 1 or (p3[1] - p2[1]) ** 2 + (p3[2] - p2[2]) ** 2 > 250.0 * 250.0:
            p3 = p2
        return (
            catmull_rom(p0[1], p1[1], p2[1], p3[1], u),
            catmull_rom(p0[2], p1[2], p2[2], p3[2], u),
            catmull_rom(p0[3], p1[3], p2[3], p3[3], u),
            catmull_rom_angle(p0[4], p1[4], p2[4], p3[4], u),
        )

    def _get_interp_frame(self):
        if not self.frames:
            return 0.0, []
        rt = self._render_tick()
        n = len(self.frames)
        rf = max(0.0, min(float(n - 1), self._tick_to_frame(rt)))
        idx1 = int(rf)
        idx2 = min(n - 1, idx1 + 1)
        u = rf - idx1
        f1 = self.frames[idx1]
        if idx2 == idx1 or u <= 1e-4:
            out = f1[2]
            copied = False
        else:
            idx0 = idx1 - 1 if (idx1 > 0 and (f1[0] - self.frames[idx1 - 1][0]) <= 4) else idx1
            idx3 = idx2 + 1 if (idx2 + 1 < n and (self.frames[idx2 + 1][0] - self.frames[idx2][0]) <= 4) else idx2
            p2_map = {p[0]: p for p in self.frames[idx2][2]}
            p0_map = {p[0]: p for p in self.frames[idx0][2]} if idx0 != idx1 else None
            p3_map = {p[0]: p for p in self.frames[idx3][2]} if idx3 != idx2 else None
            out = []
            for p1 in f1[2]:
                if p1[6] == 1:
                    p2 = p2_map.get(p1[0])
                    if p2 is not None and p2[6] == 1 and (p2[1] - p1[1]) ** 2 + (p2[2] - p1[2]) ** 2 <= 250.0 * 250.0:
                        p0 = p0_map.get(p1[0]) if p0_map is not None else None
                        if p0 is None or p0[6] != 1 or (p1[1] - p0[1]) ** 2 + (p1[2] - p0[2]) ** 2 > 250.0 * 250.0:
                            p0 = p1
                        p3 = p3_map.get(p1[0]) if p3_map is not None else None
                        if p3 is None or p3[6] != 1 or (p3[1] - p2[1]) ** 2 + (p3[2] - p2[2]) ** 2 > 250.0 * 250.0:
                            p3 = p2
                        row = list(p1)
                        row[1] = catmull_rom(p0[1], p1[1], p2[1], p3[1], u)
                        row[2] = catmull_rom(p0[2], p1[2], p2[2], p3[2], u)
                        row[3] = catmull_rom(p0[3], p1[3], p2[3], p3[3], u)
                        row[4] = catmull_rom_angle(p0[4], p1[4], p2[4], p3[4], u)
                        out.append(row)
                        continue
                out.append(p1)
            copied = True

        tv_lead, _, _ = self._trueview_pov_lead_ticks()
        if tv_lead > 1e-4 and self._frame_ticks:
            pov_rt = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), rt + tv_lead))
            pov_pose = self._interp_player_pose_at(pov_rt, self.pov_idx)
            if pov_pose is not None:
                for i, p in enumerate(out):
                    if p[0] == self.pov_idx:
                        if p[6] == 1 and (pov_pose[0] - p[1]) ** 2 + (pov_pose[1] - p[2]) ** 2 <= 250.0 * 250.0:
                            if not copied:
                                out = list(out)
                            row = list(p)
                            row[1], row[2], row[3], row[4] = pov_pose
                            out[i] = row
                        break
        return rt, out

    def _world_to_map_px(self, x: float, y: float) -> tuple[float, float]:
        pos_x = self.overview["pos_x"]
        pos_y = self.overview["pos_y"]
        scale = self.overview["scale"]
        return (x - pos_x) / scale, (pos_y - y) / scale

    def _draw_chevron(self, painter: QPainter, x: float, y: float, yaw: float, dist: float, size: float, color: QColor):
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

    def _draw_voice_ring(self, painter: QPainter, mx: float, my: float, dot_r: float, alpha: float):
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

    def _draw_c4_pack(
        self,
        painter: QPainter,
        x: float,
        y: float,
        size: float,
        style: str,
        tick: float,
        carrier_color: QColor | None = None,
        alpha: float = 1.0,
        show_pulse: bool = True,
    ):
        alpha = max(0.0, min(1.0, float(alpha)))
        if alpha <= 0.005:
            return
        painter.save()
        if alpha < 0.999:
            painter.setOpacity(painter.opacity() * alpha)
        painter.translate(x, y)

        period = max(1.0, 0.75 * self.tickrate)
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

    def _draw_elev_arrow(self, painter: QPainter, mx: float, my: float, pz: float, pov_z: float, dot_r: float, rot_deg: float, ref_zoom: float):
        if not self.cfg.get("radar_elev_arrows", False):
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

    def _get_glyph_path(self, text: str, pt_size: int) -> QPainterPath:
        key = (text, pt_size)
        cached = self._glyph_path_cache.get(key)
        if cached is not None:
            return cached
        f = QFont("Segoe UI", pt_size, QFont.Bold)
        f.setHintingPreference(QFont.PreferNoHinting)
        path = QPainterPath()
        path.addText(0.0, 0.0, f, text)
        br = path.boundingRect()
        if not br.isEmpty():
            path.translate(-br.center().x(), -br.center().y())
        self._glyph_path_cache[key] = path
        return path

    def _draw_site_label(self, painter: QPainter, x: float, y: float, label: str, pt_size: int, clamped: bool):
        path = self._get_glyph_path(label, pt_size)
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

    def paintEvent(self, event):
        if not self.cfg.get("radar_enabled", True):
            return
        tab_held = bool(self._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.calib_mode:
            return
        if self._radar_web_capture_pending:
            self._radar_web_capture_pending = False
            w = self.width()
            h = self.height()
            if w > 0 and h > 0:
                buf = self._web_overlay_img_bufs.get(0)
                if buf is None or buf.width() != w or buf.height() != h:
                    buf = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
                    self._web_overlay_img_bufs[0] = buf
                buf.fill(0)
                bp = QPainter(buf)
                self._paint_radar(bp)
                bp.end()
                rgba = buf.convertToFormat(QImage.Format_RGBA8888)
                self._radar_web_captured_rgba = (w, h, bytes(rgba.constBits())[: w * h * 4])
                if self.devicePixelRatioF() <= 1.01:
                    sp = QPainter(self)
                    sp.drawImage(0, 0, buf)
                    sp.end()
                    return
        painter = QPainter(self)
        self._paint_radar(painter)
        painter.end()

    def _paint_radar(self, painter: QPainter):
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        sx = self._x_stretch()
        H = float(self.radar_size())
        W = H
        radius = H * 0.44

        painter.save()
        if sx != 1.0:
            painter.scale(sx, 1.0)

        raw_alpha = int(255 * self.cfg["bg_alpha"])
        alpha_val = max(12, raw_alpha) if self.calib_mode else raw_alpha
        bg_key = (int(round(H)), bool(self.cfg["square"]), alpha_val)
        if bg_key != self._radar_bg_cache_key or self._radar_bg_clip is None or self._radar_bg_brush is None:
            clip = QPainterPath()
            if self.cfg["square"]:
                clip.addRoundedRect(QRectF(W * 0.06, H * 0.06, W * 0.88, H * 0.88), 8, 8)
            else:
                clip.addEllipse(QPointF(W / 2, H / 2), radius, radius)
            bg_grad = QRadialGradient(W / 2, H / 2, radius * 1.05)
            bg_grad.setColorAt(0.0, QColor(16, 19, 23, alpha_val))
            bg_grad.setColorAt(0.70, QColor(11, 14, 18, alpha_val))
            bg_grad.setColorAt(1.0, QColor(6, 8, 11, min(255, alpha_val + 25)))
            self._radar_bg_cache_key = bg_key
            self._radar_bg_clip = clip
            self._radar_bg_brush = bg_grad
        painter.setClipPath(self._radar_bg_clip)
        painter.fillRect(QRectF(0, 0, W, H), self._radar_bg_brush)

        tick, p_states = self._get_interp_frame()
        if not p_states:
            painter.restore()
            if self.calib_mode:
                painter.setPen(QPen(QColor(72, 123, 176, 200), 1.2))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(QRectF(0.5, 0.5, float(self.width()) - 1.0, float(self.height()) - 1.0), 6, 6)
                grip = QRectF(float(self.width()) - 26, float(self.height()) - 26, 22, 22)
                painter.setBrush(QColor(30, 34, 40, 220))
                painter.setPen(QPen(QColor(220, 226, 234, 210), 1.2))
                painter.drawRoundedRect(grip, 4, 4)
                painter.setFont(QFont("Segoe UI", 10, QFont.Bold))
                painter.drawText(grip, Qt.AlignCenter, "↘")
            return
        pov_st = next((p for p in p_states if p[0] == self.pov_idx), p_states[0])
        pov_id, pov_x, pov_y, pov_z, pov_yaw, pov_team = pov_st[:6]

        pov_mx, pov_my = self._world_to_map_px(pov_x, pov_y)
        if self.cfg["square"]:
            zoom = (min(W, H) * 0.88) / 1024.0
            rot_deg = 0.0
            cam_mx, cam_my = 512.0, 512.0
        else:
            zoom = self.cfg["radar_scale"] * ((radius * 2.0) / 1024.0) * 2.15
            rot_deg = (pov_yaw - 90.0) if self.cfg["rotate"] else 0.0
            cam_mx, cam_my = pov_mx, pov_my
            if not self.cfg["always_centered"]:
                half_view = radius / max(0.01, zoom)
                if half_view >= 460:
                    cam_mx, cam_my = 512.0, 512.0
                else:
                    cam_mx = max(half_view, min(1024.0 - half_view, pov_mx))
                    cam_my = max(half_view, min(1024.0 - half_view, pov_my))

        lower_max_z = self.overview.get("lower_max_z")
        has_lower = self.lower_pixmap is not None and lower_max_z is not None
        if has_lower:
            target_lower = 1.0 if pov_z < float(lower_max_z) else 0.0
            now_fade = time.perf_counter()
            cur_tick_f = tick
            snap = (
                not self._lower_floor_initialized
                or self._lower_floor_last_pov != pov_id
                or self._lower_floor_last_tick is None
                or abs(cur_tick_f - self._lower_floor_last_tick) > self.tickrate * 2.0
                or (now_fade - self._lower_floor_last_ts) > 0.5
            )
            if snap:
                self._lower_floor_blend = target_lower
                self._lower_floor_initialized = True
            else:
                dt_fade = max(0.0, now_fade - self._lower_floor_last_ts)
                step = dt_fade / max(1e-3, RADAR_FLOOR_FADE_SEC)
                if target_lower > self._lower_floor_blend:
                    self._lower_floor_blend = min(1.0, self._lower_floor_blend + step)
                elif target_lower < self._lower_floor_blend:
                    self._lower_floor_blend = max(0.0, self._lower_floor_blend - step)
            self._lower_floor_last_ts = now_fade
            self._lower_floor_last_pov = pov_id
            self._lower_floor_last_tick = cur_tick_f
        else:
            self._lower_floor_blend = 0.0
            self._lower_floor_initialized = False

        b = self._lower_floor_blend
        lower_alpha = b * b * (3.0 - 2.0 * b)

        dpr = max(1.0, float(self.devicePixelRatioF()))
        target_px = 1024.0 * zoom * dpr * min(1.0, sx)

        painter.save()
        painter.translate(W / 2, H / 2)
        painter.rotate(rot_deg)
        painter.scale(zoom, zoom)
        painter.translate(-cam_mx, -cam_my)
        if lower_alpha <= 0.001 or not has_lower:
            upper_pm = _pick_radar_mipmap(self._radar_mipmaps, self.radar_pixmap, target_px)
            painter.drawPixmap(
                QRectF(0.0, 0.0, 1024.0, 1024.0),
                upper_pm,
                QRectF(0.0, 0.0, float(upper_pm.width()), float(upper_pm.height())),
            )
        elif lower_alpha >= 0.999:
            lower_pm = _pick_radar_mipmap(self._lower_mipmaps, self.lower_pixmap, target_px)
            painter.drawPixmap(
                QRectF(0.0, 0.0, 1024.0, 1024.0),
                lower_pm,
                QRectF(0.0, 0.0, float(lower_pm.width()), float(lower_pm.height())),
            )
        else:
            upper_pm = _pick_radar_mipmap(self._radar_mipmaps, self.radar_pixmap, target_px)
            lower_pm = _pick_radar_mipmap(self._lower_mipmaps, self.lower_pixmap, target_px)
            painter.setOpacity(1.0 - lower_alpha)
            painter.drawPixmap(
                QRectF(0.0, 0.0, 1024.0, 1024.0),
                upper_pm,
                QRectF(0.0, 0.0, float(upper_pm.width()), float(upper_pm.height())),
            )
            painter.setOpacity(lower_alpha)
            painter.drawPixmap(
                QRectF(0.0, 0.0, 1024.0, 1024.0),
                lower_pm,
                QRectF(0.0, 0.0, float(lower_pm.width()), float(lower_pm.height())),
            )
        painter.restore()

        rot_rad = math.radians(rot_deg)
        cos_r, sin_r = math.cos(rot_rad), math.sin(rot_rad)

        clamped_sites: list[tuple[str, float, float]] = []
        bombs = self.overview.get("bombs") or {}
        map_scale = max(0.1, float(self.overview.get("scale", 5.0)))
        zoom_ref = 368.0 * 0.45 * (0.88 / 1024.0) * 2.15
        world_px_scale = (zoom / max(1e-6, zoom_ref)) * (5.0 / map_scale)
        base_pt = max(7, min(max(12, int(round(H * 0.10))), int(round(16.0 * world_px_scale))))
        out_pt = max(10, int(round(16.0 * (H / 368.0) * 1.15 * max(0.75, min(1.10, 5.0 / map_scale)))))
        if bombs:
            for site_label, norm_xy in bombs.items():
                bx, by = norm_xy[0] * 1024.0, norm_xy[1] * 1024.0
                dx_m = (bx - cam_mx) * zoom
                dy_m = (by - cam_my) * zoom
                sx_b = dx_m * cos_r - dy_m * sin_r
                sy_b = dx_m * sin_r + dy_m * cos_r
                clamped = False
                if not self.cfg["square"]:
                    dist_b = math.hypot(sx_b, sy_b)
                    max_r = radius * 0.96
                    if dist_b > max_r:
                        sx_b *= max_r / dist_b
                        sy_b *= max_r / dist_b
                        clamped = True
                else:
                    sx_b = max(-W * 0.42, min(W * 0.42, sx_b))
                    sy_b = max(-H * 0.42, min(H * 0.42, sy_b))
                if clamped:
                    clamped_sites.append((site_label, W / 2 + sx_b, H / 2 + sy_b))
                else:
                    self._draw_site_label(painter, W / 2 + sx_b, H / 2 + sy_b, site_label, base_pt, False)

        painter.save()
        painter.translate(W / 2, H / 2)
        painter.rotate(rot_deg)
        painter.scale(zoom, zoom)
        painter.translate(-cam_mx, -cam_my)

        ui_scale = H / 372.0
        icon_ref_zoom = max(1e-6, zoom) / max(1e-6, ui_scale)
        icon_mul = self.cfg["icon_scale"]
        dot_r = (5.76 * icon_mul) / icon_ref_zoom

        teammates = {p[0] for p in p_states if p[5] == pov_team}
        dead_clamps: list[tuple[float, float, QColor]] = []
        fading_clamps: list[tuple[float, float, QColor]] = []
        player_clamps: list[tuple[float, float, QColor]] = []
        c4_clamps: list[tuple[float, float, str, QColor | None, float, bool]] = []

        def is_outside_circle(mx_v: float, my_v: float) -> tuple[bool, float, float]:
            if self.cfg["square"]:
                return False, 0.0, 0.0
            dx_m = (mx_v - cam_mx) * zoom
            dy_m = (my_v - cam_my) * zoom
            sx_c = dx_m * cos_r - dy_m * sin_r
            sy_c = dx_m * sin_r + dy_m * cos_r
            return math.hypot(sx_c, sy_c) > radius, sx_c, sy_c

        cur_fi = (
            max(0, min(len(self.c4_per_frame) - 1, int(round(self._tick_to_frame(tick)))))
            if self.c4_per_frame
            else -1
        )
        demo_c4 = self.c4_per_frame[cur_fi] if cur_fi >= 0 else None
        c4_spot_idxs = demo_c4[5] if demo_c4 is not None else ()

        c4_info = demo_c4[:5] if demo_c4 is not None else None
        c4_state = c4_info[0] if c4_info is not None else "none"
        c4_carrier_id = c4_info[4] if c4_info is not None else -1

        fade_tick = tick
        fade_round_start = self._current_round_start_tick(int(fade_tick))
        ground_c4_visible_now = False
        enemy_carrier_spotted_now = False
        if c4_info is not None and self.pov_mode and pov_team == 3:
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
            self.pov_mode
            and pov_team == 3
            and c4_info is not None
            and not ground_c4_visible_now
            and not enemy_carrier_spotted_now
            and self.last_seen_c4 is not None
            and self.last_seen_c4["tick"] >= fade_round_start
            and self.last_seen_c4["tick"] <= fade_tick + 4.0
        ):
            age_c4 = max(0.0, (fade_tick - self.last_seen_c4["tick"]) / self.tickrate)
            if age_c4 < C4_DECAY_SEC:
                c4_alpha = max(0.0, 1.0 - age_c4 / C4_DECAY_SEC)
                if c4_alpha > 0.01:
                    fading_c4 = (self.last_seen_c4, c4_alpha)

        dead_list: list[tuple[float, float, QColor, int]] = []
        unspotted_q_list: list[tuple[float, float, int]] = []
        teammate_list: list[tuple[int, float, float, float, float, QColor]] = []
        pov_draw: tuple[int, float, float, float, float, QColor] | None = None
        enemy_list: list[tuple[int, float, float, float, QColor]] = []
        carried_c4_player: tuple[bool, int, float, float, float, float, QColor] | None = None

        for p in p_states:
            p_id, px, py, pz, pyaw, p_team, p_alive, p_color, has_c4, spot_idxs = p[:10]
            is_teammate = p_team == pov_team
            is_carrier = c4_state == "carried" and p_id == c4_carrier_id
            is_spotted = any(s in teammates for s in spot_idxs) or (
                is_carrier and any(s in teammates for s in c4_spot_idxs)
            )
            mx, my = self._world_to_map_px(px, py)
            color = CS_COLORS.get(p_color, CS_COLORS["gray"]) if is_teammate else QColor(242, 48, 48)

            if not p_alive:
                life_state = p[13] if len(p) > 13 else None
                if life_state is not None and life_state != 1:
                    continue
                dtick = self.death_ticks.get(p_id)
                if dtick is None or dtick < fade_round_start:
                    continue
                if not is_teammate and self.pov_mode and p_id not in self.was_spotted_before_death:
                    continue
                age_s = max(0.0, (fade_tick - dtick) / self.tickrate)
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

            if not is_teammate and self.pov_mode and not is_spotted:
                info = self.last_seen.get(p_id)
                if info is not None and not info["active"] and info["tick"] >= fade_round_start:
                    if (
                        fading_c4 is not None
                        and fading_c4[0].get("carrier_id") == p_id
                        and abs(fading_c4[0]["tick"] - info["tick"]) <= 4.0
                    ):
                        continue
                    age = max(0.0, (fade_tick - info["tick"]) / self.tickrate)
                    if age < Q_DECAY_SEC:
                        alpha = int(255 * max(0.0, 1.0 - age / Q_DECAY_SEC))
                        if alpha > 0:
                            ex, ey = self._world_to_map_px(info["x"], info["y"])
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

        if self.cfg.get("radar_utility", False):
            cur_tick = int(round(tick))
            map_scale = max(0.1, float(self.overview.get("scale", 5.5)))
            for st_f, et_f, fx, fy, fz in self.fires:
                if st_f <= cur_tick <= et_f:
                    rem = et_f - cur_tick
                    a = min(1.0, rem / 50.0) if rem < 50 else 1.0
                    if abs(fz - pov_z) > ELEV_ARROW_THRESHOLD:
                        a *= 0.35
                    ux, uy = self._world_to_map_px(fx, fy)
                    r_u = 135.0 / map_scale
                    painter.setBrush(QColor(232, 118, 46, int(115 * a)))
                    painter.setPen(QPen(QColor(246, 152, 68, int(185 * a)), 1.2 / icon_ref_zoom))
                    painter.drawEllipse(QPointF(ux, uy), r_u, r_u)
            for st_s, et_s, sx_w, sy_w, sz_w in self.smokes:
                if st_s <= cur_tick <= et_s:
                    rem = et_s - cur_tick
                    a = min(1.0, rem / 96.0) if rem < 96 else 1.0
                    if abs(sz_w - pov_z) > ELEV_ARROW_THRESHOLD:
                        a *= 0.35
                    ux, uy = self._world_to_map_px(sx_w, sy_w)
                    r_u = 144.0 / map_scale
                    painter.setBrush(QColor(214, 222, 232, int(125 * a)))
                    painter.setPen(QPen(QColor(238, 242, 248, int(185 * a)), 1.2 / icon_ref_zoom))
                    painter.drawEllipse(QPointF(ux, uy), r_u, r_u)

        hud_col, is_white_hud = self._resolve_hud_color(pov_team, pov_st[7])

        if pov_st[6] == 1 and self._noise_circle is not None:
            world_r, n_alpha = self._noise_circle
            r_map = world_r / max(0.1, float(self.overview.get("scale", 5.5)))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(hud_col.red(), hud_col.green(), hud_col.blue(), int(105 * n_alpha)), 1.2 / icon_ref_zoom))
            painter.drawEllipse(QPointF(pov_mx, pov_my), r_map, r_map)

        if pov_st[6] == 1 and not is_outside_circle(pov_mx, pov_my)[0]:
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
        q_path = self._get_glyph_path("?", 24) if unspotted_q_list else None
        for ex, ey, alpha in unspotted_q_list:
            painter.save()
            painter.translate(ex, ey)
            painter.rotate(-rot_deg)
            painter.scale(q_scale, q_scale)
            painter.setPen(Qt.NoPen)
            painter.fillPath(q_path, QColor(255, 70, 70, alpha))
            painter.restore()

        speaking_alphas = self._get_radar_speaking_alphas(int(round(fade_tick)))

        for p_id, mx, my, pyaw, pz, color in teammate_list:
            spk_a = speaking_alphas.get(p_id, 0.0)
            if spk_a > 0.02:
                self._draw_voice_ring(painter, mx, my, dot_r, spk_a)
            self._draw_chevron(painter, mx, my, pyaw, dot_r, dot_r, QColor(255, 255, 255, 240))
            painter.setBrush(color)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(mx, my), dot_r, dot_r)
            self._draw_elev_arrow(painter, mx, my, pz, pov_z, dot_r, rot_deg, icon_ref_zoom)

        if pov_draw is not None:
            _, mx, my, pyaw, _, color = pov_draw
            self._draw_chevron(painter, mx, my, pyaw, dot_r, dot_r, QColor(255, 255, 255, 255))
            painter.setBrush(color)
            painter.setPen(QPen(QColor(255, 255, 255, 200), 1.1 / icon_ref_zoom))
            painter.drawEllipse(QPointF(mx, my), dot_r, dot_r)

        for p_id, mx, my, pz, color in enemy_list:
            if not self.pov_mode:
                spk_a = speaking_alphas.get(p_id, 0.0)
                if spk_a > 0.02:
                    self._draw_voice_ring(painter, mx, my, dot_r, spk_a)
            painter.save()
            painter.translate(mx, my)
            painter.rotate(-rot_deg)
            dr = dot_r * 1.18
            diamond = QPolygonF([QPointF(0, -dr), QPointF(dr, 0), QPointF(0, dr), QPointF(-dr, 0)])
            painter.setBrush(color)
            painter.setPen(QPen(QColor(15, 18, 22, 160), 1.0 / icon_ref_zoom))
            painter.drawPolygon(diamond)
            painter.restore()
            self._draw_elev_arrow(painter, mx, my, pz, pov_z, dot_r, rot_deg, icon_ref_zoom)

        if carried_c4_player is not None:
            is_teammate, p_id, mx, my, pyaw, pz, color = carried_c4_player
            if p_id != pov_id and (is_teammate or not self.pov_mode):
                spk_a = speaking_alphas.get(p_id, 0.0)
                if spk_a > 0.02:
                    self._draw_voice_ring(painter, mx, my, dot_r, spk_a)
            if is_teammate:
                self._draw_chevron(
                    painter, mx, my, pyaw, dot_r, dot_r, QColor(255, 255, 255, 255 if p_id == pov_id else 240)
                )
                painter.save()
                painter.translate(mx, my)
                painter.rotate(-rot_deg)
                self._draw_c4_pack(painter, 0.0, 0.0, dot_r * 1.45, "carried_t", tick, carrier_color=color)
                painter.restore()
            else:
                painter.save()
                painter.translate(mx, my)
                painter.rotate(-rot_deg)
                self._draw_c4_pack(painter, 0.0, 0.0, dot_r * 1.45, "carried_enemy", tick)
                painter.restore()
            if p_id != pov_id:
                self._draw_elev_arrow(painter, mx, my, pz, pov_z, dot_r, rot_deg, icon_ref_zoom)

        if c4_info is not None and c4_state in ("dropped", "planted"):
            _, c4_x, c4_y, c4_z, _ = c4_info
            c4_visible = True
            if self.pov_mode and pov_team == 3 and c4_state in ("dropped", "planted"):
                c4_visible = ground_c4_visible_now
            if c4_visible:
                bx, by = self._world_to_map_px(c4_x, c4_y)
                outside, sx_c, sy_c = is_outside_circle(bx, by)
                if outside:
                    c4_style = "planted" if c4_state == "planted" else ("dropped_ct" if pov_team == 3 else "dropped_t")
                    c4_clamps.append((sx_c, sy_c, c4_style, None, 1.0, True))
                else:
                    painter.save()
                    painter.translate(bx, by)
                    painter.rotate(-rot_deg)
                    c4_style = "planted" if c4_state == "planted" else ("dropped_ct" if pov_team == 3 else "dropped_t")
                    self._draw_c4_pack(painter, 0.0, 0.0, dot_r * 1.45, c4_style, fade_tick)
                    painter.restore()

        if fading_c4 is not None:
            c4_rec, c4_alpha = fading_c4
            bx, by = self._world_to_map_px(c4_rec["x"], c4_rec["y"])
            outside, sx_c, sy_c = is_outside_circle(bx, by)
            if outside:
                c4_clamps.append((sx_c, sy_c, c4_rec["style"], None, c4_alpha, False))
            else:
                painter.save()
                painter.translate(bx, by)
                painter.rotate(-rot_deg)
                self._draw_c4_pack(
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

        border_alpha = 95 if is_white_hud else 185
        painter.setPen(QPen(QColor(hud_col.red(), hud_col.green(), hud_col.blue(), border_alpha), 1.5))
        painter.setBrush(Qt.NoBrush)
        if self.cfg["square"]:
            painter.drawRoundedRect(QRectF(W * 0.06, H * 0.06, W * 0.88, H * 0.88), 8, 8)
        else:
            painter.drawEllipse(QPointF(W / 2, H / 2), radius, radius)

        for site_label, sx_pos, sy_pos in clamped_sites:
            self._draw_site_label(painter, sx_pos, sy_pos, site_label, out_pt, True)

        rim_x_s = max(4.0, dot_r * 0.88 * zoom)
        rim_x_pen = max(2.0, (2.6 / icon_ref_zoom) * zoom)
        for sx_c, sy_c, x_color in dead_clamps:
            ang = math.atan2(sy_c, sx_c)
            ex = W / 2 + math.cos(ang) * (radius * 0.98)
            ey = H / 2 + math.sin(ang) * (radius * 0.98)
            painter.save()
            painter.translate(ex, ey)
            painter.setPen(QPen(x_color, rim_x_pen, Qt.SolidLine, Qt.FlatCap))
            painter.drawLine(QPointF(-rim_x_s, -rim_x_s), QPointF(rim_x_s, rim_x_s))
            painter.drawLine(QPointF(rim_x_s, -rim_x_s), QPointF(-rim_x_s, rim_x_s))
            painter.restore()

        for sx_c, sy_c, c_color in fading_clamps + player_clamps:
            ang = math.atan2(sy_c, sx_c)
            ex = W / 2 + math.cos(ang) * (radius * 0.98)
            ey = H / 2 + math.sin(ang) * (radius * 0.98)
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
            ex = W / 2 + math.cos(ang) * (radius * 0.96)
            ey = H / 2 + math.sin(ang) * (radius * 0.96)
            self._draw_c4_pack(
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

        if not self.cfg["square"]:
            north_rad = math.radians(rot_deg - 90.0)
            nx = W / 2 + math.cos(north_rad) * (radius + 10.5)
            ny = H / 2 + math.sin(north_rad) * (radius + 10.5)
            painter.save()
            painter.translate(nx, ny)
            painter.rotate(rot_deg - 90.0)
            n_tri = QPolygonF([QPointF(8.0, 0.0), QPointF(-5.5, -5.0), QPointF(-5.5, 5.0)])
            painter.setBrush(QColor(255, 255, 255, 240))
            painter.setPen(QPen(QColor(15, 18, 22, 220), 1.1))
            painter.drawPolygon(n_tri)
            painter.restore()

        painter.restore()

        place_txt = self._get_place_at(pov_id, int(round(tick))) if pov_st[6] == 1 else ""
        if not place_txt and self.calib_mode:
            place_txt = "Middle"
        if place_txt:
            lbl_top = H * 0.995
            lbl_h = max(20.0, float(self.height()) - lbl_top - 1.0)
            lbl_max_w = max(10.0, float(self.width()) - (34.0 if self.calib_mode else 8.0))
            lbl_rect = QRectF(4.0, lbl_top, lbl_max_w, lbl_h)
            pf = QFont()
            pf.setFamilies(HUD_FONT_FAMILIES)
            pf.setWeight(QFont.Bold)
            pf.setPixelSize(max(14, int(round(H * 0.068))))
            pf.setStyleStrategy(QFont.PreferAntialias)
            painter.setFont(pf)
            elided_place = QFontMetricsF(pf).elidedText(place_txt, Qt.ElideRight, lbl_max_w)
            painter.setPen(QColor(0, 0, 0, 65))
            painter.drawText(lbl_rect.translated(1.2, 1.2), Qt.AlignHCenter | Qt.AlignVCenter, elided_place)
            painter.setPen(QColor(hud_col.red(), hud_col.green(), hud_col.blue(), 180))
            painter.drawText(lbl_rect, Qt.AlignHCenter | Qt.AlignVCenter, elided_place)

        if self.calib_mode:
            painter.setPen(QPen(QColor(72, 123, 176, 175), 1.2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(QRectF(0.5, 0.5, float(self.width()) - 1.0, float(self.height()) - 1.0), 6, 6)
            grip = QRectF(float(self.width()) - 26, float(self.height()) - 26, 22, 22)
            painter.setBrush(QColor(30, 34, 40, 220))
            painter.setPen(QPen(QColor(220, 226, 234, 210), 1.2))
            painter.drawRoundedRect(grip, 4, 4)
            painter.setFont(QFont("Segoe UI", 10, QFont.Bold))
            painter.drawText(grip, Qt.AlignCenter, "↘")


def _resolve_safe_map_asset(rel_path: object, fallback_name: str) -> Path:
    maps_root = MAPS_DIR.resolve()
    if isinstance(rel_path, str) and rel_path.strip():
        cand = (BASE_DIR / rel_path).resolve()
        try:
            cand.relative_to(maps_root)
            if cand.exists():
                return cand
        except ValueError:
            pass
    return MAPS_DIR / fallback_name


def _load_map_pixmaps(ov: dict, map_name: str) -> tuple[QPixmap, QPixmap | None, Path]:
    safe_name = _sanitize_map_name(map_name) or "unknown"
    img_path = _resolve_safe_map_asset(ov.get("image"), f"{safe_name}_radar.png")
    pixmap = QPixmap(str(img_path))

    lower_pixmap = None
    lower_path = _resolve_safe_map_asset(ov.get("lower_image"), f"{safe_name}_lower_radar.png")
    if lower_path.exists():
        lp = QPixmap(str(lower_path))
        if not lp.isNull():
            lower_pixmap = lp
    return pixmap, lower_pixmap, img_path


def load_overlay_assets(source: Path | dict):
    data = source if isinstance(source, dict) else json.loads(source.read_text(encoding="utf-8"))
    ov = data["overview"]
    map_name = ov.get("map_name", "de_cache")
    pixmap, lower_pixmap, img_path = _load_map_pixmaps(ov, map_name)
    if pixmap.isNull():
        raise RuntimeError(f"Failed to load radar image: {img_path}")
    return data, pixmap, lower_pixmap


def load_preview_overlay_assets() -> tuple[dict, QPixmap, QPixmap | None]:
    ov: dict | None = None
    pixmap: QPixmap | None = None
    lower_pixmap: QPixmap | None = None

    candidates: list[Path] = []
    mirage_json = MAPS_DIR / "de_mirage.json"
    if mirage_json.exists():
        candidates.append(mirage_json)
    if MAPS_DIR.exists():
        for p in sorted(MAPS_DIR.glob("*.json")):
            if p != mirage_json:
                candidates.append(p)

    for meta_path in candidates:
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            map_name = loaded.get("map_name") or meta_path.stem
            pm, lpm, _ = _load_map_pixmaps(loaded, map_name)
            if pm.isNull():
                continue
            ov = dict(loaded)
            ov.setdefault("map_name", map_name)
            pixmap = pm
            lower_pixmap = lpm
            break
        except Exception:
            continue

    if ov is None or pixmap is None:
        ov = {
            "map_name": "preview",
            "pos_x": -2560.0,
            "pos_y": 2560.0,
            "scale": 5.0,
            "bombs": {"A": [0.35, 0.35], "B": [0.70, 0.65]},
        }
        pixmap = QPixmap(1024, 1024)
        pixmap.fill(QColor(22, 26, 32))

    pos_x = float(ov.get("pos_x", -2560.0))
    pos_y = float(ov.get("pos_y", 2560.0))
    scale = float(ov.get("scale", 5.0))
    bombs = ov.get("bombs") or {}
    a_frac = bombs.get("A") or [0.54, 0.76]
    ax = float(a_frac[0]) * 1024.0
    ay = float(a_frac[1]) * 1024.0

    def to_world(rx: float, ry: float) -> tuple[float, float]:
        return pos_x + rx * scale, pos_y - ry * scale

    pov_wx, pov_wy = to_world(ax - 88.0, ay + 16.0)
    mate_elev_wx, mate_elev_wy = to_world(ax - 35.0, ay - 96.0)
    mate_dead_wx, mate_dead_wy = to_world(ax + 24.0, ay - 48.0)
    enemy_spot_wx, enemy_spot_wy = to_world(ax + 58.0, ay + 14.0)
    enemy_q0_wx, enemy_q0_wy = to_world(ax + 68.0, ay - 62.0)
    enemy_q1_wx, enemy_q1_wy = to_world(ax + 86.0, ay - 56.0)
    c4_wx, c4_wy = to_world(ax, ay - 4.0)
    smoke_wx, smoke_wy = to_world(ax - 56.0, ay - 44.0)
    fire_wx, fire_wy = to_world(ax + 12.0, ay + 30.0)

    frame0_players = [
        [0, pov_wx, pov_wy, 0.0, 20.0, 3, 1, "yellow", 0, []],
        [1, mate_elev_wx, mate_elev_wy, 220.0, 285.0, 3, 1, "blue", 0, []],
        [2, mate_dead_wx, mate_dead_wy, 0.0, 190.0, 3, 1, "green", 0, []],
        [3, enemy_spot_wx, enemy_spot_wy, 0.0, 205.0, 2, 1, "red", 0, [0]],
        [4, enemy_q0_wx, enemy_q0_wy, 0.0, 175.0, 2, 1, "orange", 0, [0]],
    ]
    frame1_players = [
        [0, pov_wx, pov_wy, 0.0, 20.0, 3, 1, "yellow", 0, []],
        [1, mate_elev_wx, mate_elev_wy, 220.0, 285.0, 3, 1, "blue", 0, []],
        [2, mate_dead_wx, mate_dead_wy, 0.0, 190.0, 3, 0, "green", 0, []],
        [3, enemy_spot_wx, enemy_spot_wy, 0.0, 205.0, 2, 1, "red", 0, [0]],
        [4, enemy_q1_wx, enemy_q1_wy, 0.0, 170.0, 2, 1, "orange", 0, []],
    ]
    data = {
        "demo": "Preview",
        "is_preview": True,
        "tickrate": 64,
        "overview": ov,
        "players": [],
        "frames": [
            [20, 0, frame0_players],
            [52, 0, frame1_players],
        ],
        "c4_timeline": [
            [20, "planted", c4_wx, c4_wy, 0.0, -1, [0]],
            [52, "planted", c4_wx, c4_wy, 0.0, -1, [0]],
        ],
        "smokes": [[0, 600, smoke_wx, smoke_wy, 0.0]],
        "fires": [[0, 600, fire_wx, fire_wy, 0.0]],
        "places": ["", "Bombsite A"],
        "player_places": [[[0, 1]]],
        "rounds": [],
        "bomb_events": [],
        "default_pov_idx": 0,
        "default_frame_idx": 1,
        "has_keystrokes": False,
        "has_voice": False,
    }
    return data, pixmap, lower_pixmap


def main():
    configure_runtime_stability()
    if len(sys.argv) < 2:
        print("Usage: python truepov_overlay.py <demo.dem|cached.json>")
        sys.exit(1)
    arg = Path(sys.argv[1])
    app = QApplication(sys.argv)
    roots = [BASE_DIR, *((Path(sys._MEIPASS),) if getattr(sys, "_MEIPASS", None) else ())]
    for root in roots:
        found = False
        for name in ("icon.ico", "icon.png"):
            candidate = root / name
            if candidate.exists():
                icon = QIcon(str(candidate))
                if not icon.isNull():
                    app.setWindowIcon(icon)
                    found = True
                    break
        if found:
            break
    if arg.suffix.lower() in (".dem", ".zst", ".zip"):
        from tools.demo_extractor import parse_demo

        print(f"Parsing demo: {arg} ...")
        source, _ = parse_demo(arg, async_cache=True)
    else:
        source = arg

    data, pixmap, lower_pixmap = load_overlay_assets(source)

    sync_state = SyncState()
    start_gsi_server(sync_state)
    netcon = NetconWorker(sync_state, auto_cvars=True)
    netcon.start()

    overlay = TruePovOverlay(data, pixmap, lower_pixmap, sync_state, netcon)

    def _log_status():
        with sync_state.lock:
            gsi = sync_state.gsi_connected
            nc = sync_state.netcon_connected
            obs = sync_state.observed_steamid
            rd = sync_state.round_num
        f_cur = int(overlay.exact_frame)
        t_cur = overlay.frames[f_cur][0] if overlay.frames else 0
        state_tup = (gsi, nc, obs, rd)
        if getattr(_log_status, "prev", None) != state_tup:
            _log_status.prev = state_tup
            print(f"[Sync] GSI={gsi} | Netcon={nc} | Round={rd} | Tick={t_cur} | POV={obs or '-'}")

    status_timer = QTimer()
    status_timer.timeout.connect(_log_status)
    status_timer.start(500)

    print(
        f"Overlay ready ({data['overview'].get('map_name')}) | "
        f"{overlay.cfg['key_enemies']}: enemies, {overlay.cfg['key_settings']}: settings"
    )
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
