from __future__ import annotations

import json
import math
import os
import re
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict, assert_never
import urllib.parse


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = get_app_dir()
MAPS_DIR = BASE_DIR / "maps"
LOCAL_HTTP_PORT = 8766
WEB_OVERLAY_FPS = 60.0
NETCON_HOST = "127.0.0.1"
NETCON_PORT = 2121
CONFIG_PATH = BASE_DIR / "overlay_config.json"

KEY_W = 1 << 0
KEY_A = 1 << 1
KEY_S = 1 << 2
KEY_D = 1 << 3
KEY_SHIFT = 1 << 4
KEY_CTRL = 1 << 5
KEY_SPACE = 1 << 6
KEY_LMB = 1 << 7
KEY_RMB = 1 << 8
ACCURATE_SPEED_RATIO = 0.34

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
PLAYER_LOCK_KILL_LEAD_MIN = 0
PLAYER_LOCK_KILL_LEAD_MAX = 10
PLAYER_LOCK_KILL_LEAD_DEFAULT = 3
PLAYER_LOCK_DEATH_LEAD_MIN = 0
PLAYER_LOCK_DEATH_LEAD_MAX = 10
PLAYER_LOCK_DEATH_LEAD_DEFAULT = 3
PLAYER_LOCK_SAVE_SKIP_DEFAULT = True
PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT = True
SAVE_SKIP_GRACE_SEC = 4.0
SAVE_SKIP_FADE_IN_SEC = 0.8
SAVE_SKIP_COUNTDOWN_SEC = 4.0
DEATH_SKIP_FADE_IN_SEC = 0.8
SAVE_SKIP_MIN_END_SEC = 13.0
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
WEB_OVERLAY_PORT_MIN = 1024
WEB_OVERLAY_PORT_MAX = 65535
WEB_OVERLAY_PORT_DEFAULT = 8767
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
VOICE_HOLD_SEC = 1.0
VOICE_FADE_SEC = 0.25
VOICE_MAX_ROWS = 10
VOICE_REACTION_SEC_MIN = 1
VOICE_REACTION_SEC_MAX = 15
VOICE_REACTION_SEC_DEFAULT = 3
VOICE_PLAYER_RGB: dict[str, tuple[int, int, int]] = {
    "yellow": (246, 238, 72),
    "purple": (186, 128, 245),
    "green": (42, 206, 148),
    "blue": (126, 206, 252),
    "orange": (255, 166, 62),
    "gray": (218, 224, 232),
}
UTILITY_CHAT_FADE_IN_SEC = 0.5
UTILITY_CHAT_HOLD_SEC = 14.0
UTILITY_CHAT_FADE_OUT_END_SEC = 15.0
UTILITY_CHAT_MAX_ROWS = 8
UTILITY_CHAT_STYLE_SPECS: dict[str, tuple[str, tuple[int, int, int]]] = {
    "he": ("HE Grenade!", (235, 78, 78)),
    "flash": ("Flashbang!", (118, 168, 232)),
    "smoke": ("Smoke!", (206, 224, 198)),
    "inc": ("Incendiary!", (228, 168, 72)),
    "molly": ("Molotov!", (228, 168, 72)),
    "decoy": ("Decoy!", (218, 222, 228)),
    "plant": ("PLANTING!", (232, 174, 68)),
    "defuse": ("DEFUSING!", (232, 174, 68)),
}
CS_COLOR_RGB: dict[str, tuple[int, int, int]] = {
    "green": (14, 158, 118),
    "blue": (108, 198, 250),
    "yellow": (242, 232, 68),
    "purple": (186, 48, 154),
    "orange": (238, 132, 42),
    "gray": (154, 164, 178),
}
HUD_COLOR_PRESET_SPECS: list[tuple[int, str, tuple[int, int, int] | None]] = [
    (0, "Team Color", None),
    (12, "Player Color", None),
    (1, "White", (232, 232, 232)),
    (2, "Bright White", (255, 255, 255)),
    (3, "Light Blue", (150, 200, 255)),
    (4, "Blue", (36, 120, 255)),
    (5, "Purple", (200, 100, 255)),
    (6, "Red", (255, 41, 36)),
    (7, "Orange", (255, 113, 36)),
    (8, "Yellow", (255, 247, 36)),
    (9, "Green", (62, 255, 36)),
    (10, "Aqua", (112, 255, 219)),
    (11, "Pink", (255, 156, 205)),
]
HUD_COLOR_IDS: frozenset[int] = frozenset(cid for cid, _, _ in HUD_COLOR_PRESET_SPECS)
HUD_TEAM_RGB: dict[int, tuple[int, int, int]] = {
    3: (150, 200, 250),
    2: (234, 190, 84),
}
HUD_PLAYER_RGB: dict[str, tuple[int, int, int]] = {
    "yellow": (248, 246, 45),
    "purple": (192, 54, 153),
    "green": (29, 162, 132),
    "blue": (136, 206, 245),
    "orange": (255, 155, 37),
}


def _u32_to_i32(val: int) -> int:
    val &= 0xFFFFFFFF
    return val - 0x100000000 if val >= 0x80000000 else val


def _normalize_round_lead(val) -> str | int:
    if isinstance(val, str) and val.strip().lower() == PLAYER_LOCK_ROUND_LEAD_AUTO:
        return PLAYER_LOCK_ROUND_LEAD_AUTO
    if isinstance(val, bool):
        return PLAYER_LOCK_ROUND_LEAD_DEFAULT
    try:
        f = float(val)
        if not math.isfinite(f):
            return PLAYER_LOCK_ROUND_LEAD_DEFAULT
        return max(PLAYER_LOCK_ROUND_LEAD_MIN, min(PLAYER_LOCK_ROUND_LEAD_MAX, int(round(f))))
    except (ValueError, TypeError, OverflowError):
        return PLAYER_LOCK_ROUND_LEAD_DEFAULT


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


SettingKind = Literal["bool", "float", "int", "enum", "hud_color", "round_lead", "hotkey"]


@dataclass(frozen=True, slots=True)
class SettingSpec:
    key: str
    kind: SettingKind
    default: object
    description: str
    min_val: float | int | None = None
    max_val: float | int | None = None
    decimals: int | None = None
    enum_values: tuple[str, ...] | None = None
    is_layout: bool = False


class LauncherSettingsDict(TypedDict):
    insecure: bool
    extra_args: str
    last_demo_dir: str
    language: str


class OverlaySettingsDict(TypedDict):
    rel_x: float
    rel_y: float
    rel_size: float
    keys_rel_x: float
    keys_rel_y: float
    keys_scale: float
    strafe_rel_x: float
    strafe_rel_y: float
    strafe_scale: float
    strafe_width: int
    utility_hit_rel_x: float
    utility_hit_rel_y: float
    utility_hit_scale: float
    skip_banner_rel_x: float
    skip_banner_rel_y: float
    skip_banner_scale: float
    utility_chat_rel_x: float
    utility_chat_rel_y: float
    utility_chat_scale: float
    voice_rel_x: float
    voice_rel_y: float
    voice_scale: float
    radar_scale: float
    icon_scale: float
    radar_enabled: bool
    rotate: bool
    always_centered: bool
    square: bool
    stretch_43: bool
    bg_alpha: float
    sync_offset_ticks: int
    trueview_sync: bool
    web_overlay_port: int
    key_enemies: str
    key_settings: str
    keys_enabled: bool
    keys_style: str
    strafe_enabled: bool
    strafe_style: str
    hud_alpha: float
    strafe_window_sec: float
    radar_utility: bool
    radar_elev_arrows: bool
    utility_hit_enabled: bool
    skip_banner_enabled: bool
    utility_chat_enabled: bool
    voice_mode: str
    voice_hud_enabled: bool
    voice_enemy_reaction: bool
    voice_enemy_reaction_sec: int
    hud_color: int
    player_lock_delay: int
    player_lock_round_lead: str | int
    player_lock_kill_lead: int
    player_lock_death_lead: int
    player_lock_save_skip: bool
    player_lock_enemy_save_skip: bool
    halftime_skip: bool


OVERLAY_SETTING_SPECS: tuple[SettingSpec, ...] = (
    SettingSpec("rel_x", "float", 0.022, "Radar X position as fraction of CS2 client width.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("rel_y", "float", 0.030, "Radar Y position as fraction of CS2 client height.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("rel_size", "float", 350.0 / 1080.0, "Radar size as fraction of CS2 client height.", 0.10, 0.90, None, is_layout=True),
    SettingSpec("keys_rel_x", "float", 0.770, "Keystrokes X position as fraction of CS2 client width.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("keys_rel_y", "float", 0.745, "Keystrokes Y position as fraction of CS2 client height.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("keys_scale", "float", 1.00, "Keystrokes widget scale multiplier.", 0.50, 1.80, 2, is_layout=True),
    SettingSpec("strafe_rel_x", "float", 0.435, "Velocity/strafe X position as fraction of CS2 client width.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("strafe_rel_y", "float", 0.855, "Velocity/strafe Y position as fraction of CS2 client height.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("strafe_scale", "float", 1.00, "Velocity/strafe widget scale multiplier.", 0.50, 1.80, 2, is_layout=True),
    SettingSpec("strafe_width", "int", STRAFE_WIDTH_DEFAULT, "Velocity/strafe widget width in pixels.", STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX, is_layout=True),
    SettingSpec("utility_hit_rel_x", "float", 0.450, "Utility hit X position as fraction of CS2 client width.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("utility_hit_rel_y", "float", 0.695, "Utility hit Y position as fraction of CS2 client height.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("utility_hit_scale", "float", 1.00, "Utility hit widget scale multiplier.", 0.50, 1.80, 2, is_layout=True),
    SettingSpec("skip_banner_rel_x", "float", 0.830, "Skip banner X position as fraction of CS2 client width.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("skip_banner_rel_y", "float", 0.875, "Skip banner Y position as fraction of CS2 client height.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("skip_banner_scale", "float", 1.00, "Skip banner scale multiplier.", 0.50, 1.80, 2, is_layout=True),
    SettingSpec("utility_chat_rel_x", "float", 0.014, "Utility chat X position as fraction of CS2 client width.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("utility_chat_rel_y", "float", 0.835, "Utility chat Y position as fraction of CS2 client height.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("utility_chat_scale", "float", 1.00, "Utility chat widget scale multiplier.", 0.50, 1.80, 2, is_layout=True),
    SettingSpec("voice_rel_x", "float", 0.014, "Voice HUD X position as fraction of CS2 client width.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("voice_rel_y", "float", 0.690, "Voice HUD Y position as fraction of CS2 client height.", -0.5, 1.5, None, is_layout=True),
    SettingSpec("voice_scale", "float", 1.00, "Voice HUD scale multiplier.", 0.50, 1.80, 2, is_layout=True),
    SettingSpec("radar_scale", "float", 0.40, "Radar map zoom scale.", 0.25, 1.00, 2),
    SettingSpec("icon_scale", "float", 1.00, "Radar player and utility icon scale.", 0.40, 1.40, 2),
    SettingSpec("radar_enabled", "bool", True, "Enable POV radar overlay."),
    SettingSpec("rotate", "bool", True, "Rotate radar with player view angle."),
    SettingSpec("always_centered", "bool", True, "Keep active POV player centered on the radar."),
    SettingSpec("square", "bool", False, "Use square radar background shape."),
    SettingSpec("stretch_43", "bool", False, "Match 4:3 stretched aspect ratio."),
    SettingSpec("bg_alpha", "float", 0.50, "Radar background opacity.", 0.10, 0.95, 2),
    SettingSpec("sync_offset_ticks", "int", SYNC_OFFSET_TICKS_DEFAULT, "Manual tick sync offset.", SYNC_OFFSET_TICKS_MIN, SYNC_OFFSET_TICKS_MAX),
    SettingSpec("trueview_sync", "bool", TRUEVIEW_SYNC_DEFAULT, "Sync overlay POV data with CS2 TrueView lead compensation."),
    SettingSpec("web_overlay_port", "int", WEB_OVERLAY_PORT_DEFAULT, "Local TCP port for the browser-source web overlay server.", WEB_OVERLAY_PORT_MIN, WEB_OVERLAY_PORT_MAX),
    SettingSpec("key_enemies", "hotkey", "F7", "Hotkey to toggle enemy visibility on radar."),
    SettingSpec("key_settings", "hotkey", "F8", "Hotkey to toggle settings, demo remote, and layout edit mode."),
    SettingSpec("keys_enabled", "bool", True, "Show keystrokes overlay."),
    SettingSpec("keys_style", "enum", KEYSTROKE_STYLE_DEFAULT, "Keystrokes widget layout style.", enum_values=KEYSTROKE_STYLE_KEYS),
    SettingSpec("strafe_enabled", "bool", True, "Show velocity/strafe overlay."),
    SettingSpec("strafe_style", "enum", "gauge", "Velocity/strafe widget display mode.", enum_values=STRAFE_STYLES),
    SettingSpec("hud_alpha", "float", 0.60, "Shared HUD widget background opacity.", 0.15, 0.95, 2),
    SettingSpec("strafe_window_sec", "float", STRAFE_TIME_DEFAULT, "History window in seconds for the strafe graph.", STRAFE_TIME_MIN, STRAFE_TIME_MAX, 1),
    SettingSpec("radar_utility", "bool", False, "Show smokes, molotovs, and grenades on radar."),
    SettingSpec("radar_elev_arrows", "bool", False, "Show elevation indicator arrows on radar icons."),
    SettingSpec("utility_hit_enabled", "bool", True, "Show enemy utility hit indicator."),
    SettingSpec("skip_banner_enabled", "bool", True, "Show auto-skip / next round countdown banner."),
    SettingSpec("utility_chat_enabled", "bool", True, "Show simulated team utility radio chat."),
    SettingSpec("voice_mode", "enum", "team", "Demo voice chat playback filter.", enum_values=VOICE_MODES),
    SettingSpec("voice_hud_enabled", "bool", True, "Show active voice speakers HUD."),
    SettingSpec("voice_enemy_reaction", "bool", False, "Briefly unmute enemies killed by the active POV player."),
    SettingSpec("voice_enemy_reaction_sec", "int", VOICE_REACTION_SEC_DEFAULT, "Enemy reaction unmute duration in seconds.", VOICE_REACTION_SEC_MIN, VOICE_REACTION_SEC_MAX),
    SettingSpec("hud_color", "hud_color", 1, "HUD color preset ID."),
    SettingSpec("player_lock_delay", "int", PLAYER_LOCK_DEATH_DELAY_DEFAULT, "Seconds to wait after the locked player dies before skipping.", PLAYER_LOCK_DEATH_DELAY_MIN, PLAYER_LOCK_DEATH_DELAY_MAX),
    SettingSpec("player_lock_round_lead", "round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT, "Seconds before round start to jump to ('auto' jumps 1s before first voice comm, else 3s).", PLAYER_LOCK_ROUND_LEAD_MIN, PLAYER_LOCK_ROUND_LEAD_MAX),
    SettingSpec("player_lock_kill_lead", "int", PLAYER_LOCK_KILL_LEAD_DEFAULT, "Seconds before kill to jump to when using Prev/Next Kill.", PLAYER_LOCK_KILL_LEAD_MIN, PLAYER_LOCK_KILL_LEAD_MAX),
    SettingSpec("player_lock_death_lead", "int", PLAYER_LOCK_DEATH_LEAD_DEFAULT, "Seconds before death to jump to when using Prev/Next Death.", PLAYER_LOCK_DEATH_LEAD_MIN, PLAYER_LOCK_DEATH_LEAD_MAX),
    SettingSpec("player_lock_save_skip", "bool", PLAYER_LOCK_SAVE_SKIP_DEFAULT, "Auto-skip save rounds for the locked player's team."),
    SettingSpec("player_lock_enemy_save_skip", "bool", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT, "Auto-skip enemy save rounds."),
    SettingSpec("halftime_skip", "bool", HALFTIME_SKIP_DEFAULT, "Auto-skip halftime intermission."),
)
OVERLAY_SPECS_BY_KEY: dict[str, SettingSpec] = {s.key: s for s in OVERLAY_SETTING_SPECS}
DEFAULT_HUD_LAYOUT_CFG: dict[str, float | int] = {
    s.key: s.default for s in OVERLAY_SETTING_SPECS if s.is_layout  # type: ignore[misc]
}
DEFAULT_OVERLAY_CFG: dict[str, object] = {s.key: s.default for s in OVERLAY_SETTING_SPECS}
_OVERLAY_FLOAT_BOUNDS: dict[str, tuple[float, float, int | None]] = {
    s.key: (float(s.min_val), float(s.max_val), s.decimals)  # type: ignore[arg-type]
    for s in OVERLAY_SETTING_SPECS
    if s.kind == "float"
}
_OVERLAY_INT_BOUNDS: dict[str, tuple[int, int]] = {
    s.key: (int(s.min_val), int(s.max_val))  # type: ignore[arg-type]
    for s in OVERLAY_SETTING_SPECS
    if s.kind == "int"
}
_OVERLAY_BOOL_KEYS: tuple[str, ...] = tuple(s.key for s in OVERLAY_SETTING_SPECS if s.kind == "bool")
_OVERLAY_STR_ENUMS: dict[str, tuple[str, ...]] = {
    s.key: s.enum_values or () for s in OVERLAY_SETTING_SPECS if s.kind == "enum"
}
_OVERLAY_HOTKEY_KEYS: tuple[str, ...] = tuple(s.key for s in OVERLAY_SETTING_SPECS if s.kind == "hotkey")

_OVERLAY_KEY_MIGRATIONS: dict[str, str] = {
    "flash_enabled": "utility_hit_enabled",
    "flash_rel_x": "utility_hit_rel_x",
    "flash_rel_y": "utility_hit_rel_y",
    "flash_scale": "utility_hit_scale",
    "next_round_enabled": "skip_banner_enabled",
    "next_round_rel_x": "skip_banner_rel_x",
    "next_round_rel_y": "skip_banner_rel_y",
    "next_round_scale": "skip_banner_scale",
    "nade_chat_enabled": "utility_chat_enabled",
    "nade_chat_rel_x": "utility_chat_rel_x",
    "nade_chat_rel_y": "utility_chat_rel_y",
    "nade_chat_scale": "utility_chat_scale",
}


def migrate_overlay_cfg_keys(raw: dict) -> tuple[dict, bool]:
    if not isinstance(raw, dict):
        return ({}, False)
    migrated = dict(raw)
    changed = False
    for old_key, new_key in _OVERLAY_KEY_MIGRATIONS.items():
        if old_key in migrated:
            old_val = migrated.pop(old_key)
            if new_key not in migrated:
                migrated[new_key] = old_val
            changed = True
    return (migrated, changed)

_MAX_API_BODY_BYTES = 1 * 1024 * 1024
_MAX_GSI_BODY_BYTES = 4 * 1024 * 1024
_SAFE_MAP_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _sanitize_map_name(map_name: object) -> str:
    s = str(map_name or "").strip()
    return s if _SAFE_MAP_NAME_RE.match(s) else ""


def _resolve_safe_map_asset(rel_path: object, fallback_name: str) -> Path:
    maps_root = MAPS_DIR.resolve()
    if isinstance(rel_path, str) and rel_path.strip():
        try:
            cand = (BASE_DIR / rel_path).resolve()
            cand.relative_to(maps_root)
            if cand.is_file():
                return cand
        except (OSError, ValueError):
            pass
    try:
        fb_cand = (MAPS_DIR / str(fallback_name)).resolve()
        fb_cand.relative_to(maps_root)
        return fb_cand
    except (OSError, ValueError):
        return MAPS_DIR / Path(str(fallback_name)).name


def _steamid64_to_accountid(sid: str) -> int | None:
    if not isinstance(sid, str) or not sid or len(sid) > 20 or not sid.isascii() or not sid.isdigit():
        return None
    accid = int(sid) - STEAMID64_BASE
    return accid if 0 < accid <= 0xFFFFFFFF else None


def is_loopback_http_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return False
    if parsed.scheme.lower() != "http":
        return False
    host = (parsed.hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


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
    if mods & (MOD_CONTROL | MOD_ALT):
        return True
    if 0x70 <= vk <= 0x87:  # F1-F24
        return True
    if vk in (0x13, 0x21, 0x22, 0x23, 0x24, 0x2D, 0x2E):  # Pause, PgUp/Dn, End, Home, Ins, Del
        return True
    if 0x60 <= vk <= 0x69:  # Numpad 0-9
        return True
    return False


def _coerce_bool(val: object, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
        return default
    if isinstance(val, int) and val in (0, 1):
        return bool(val)
    return default


def normalize_overlay_cfg(raw: dict | None = None) -> dict[str, object]:
    cfg: dict[str, object] = dict(DEFAULT_OVERLAY_CFG)
    if isinstance(raw, dict):
        migrated, _ = migrate_overlay_cfg_keys(raw)
        for k, v in migrated.items():
            if k in OVERLAY_SPECS_BY_KEY:
                cfg[k] = v
    for spec in OVERLAY_SETTING_SPECS:
        k = spec.key
        raw_val = cfg.get(k, spec.default)
        match spec.kind:
            case "float":
                lo = float(spec.min_val)  # type: ignore[arg-type]
                hi = float(spec.max_val)  # type: ignore[arg-type]
                try:
                    if isinstance(raw_val, bool):
                        raise TypeError("bool is not float")
                    f = float(raw_val)
                    if not math.isfinite(f):
                        raise ValueError("non-finite float")
                    f = max(lo, min(hi, f))
                except (ValueError, TypeError, OverflowError):
                    f = float(spec.default)  # type: ignore[arg-type]
                cfg[k] = round(f, spec.decimals) if spec.decimals is not None else f
            case "int":
                lo_i = int(spec.min_val)  # type: ignore[arg-type]
                hi_i = int(spec.max_val)  # type: ignore[arg-type]
                try:
                    if isinstance(raw_val, bool):
                        raise TypeError("bool is not int")
                    f = float(raw_val)
                    if not math.isfinite(f):
                        raise ValueError("non-finite float")
                    cfg[k] = max(lo_i, min(hi_i, int(round(f))))
                except (ValueError, TypeError, OverflowError):
                    cfg[k] = int(spec.default)  # type: ignore[arg-type]
            case "bool":
                cfg[k] = _coerce_bool(raw_val, bool(spec.default))
            case "enum":
                valid = spec.enum_values or ()
                cfg[k] = raw_val if raw_val in valid else spec.default
            case "hud_color":
                try:
                    if isinstance(raw_val, bool) or (isinstance(raw_val, float) and not math.isfinite(raw_val)):
                        raise ValueError("invalid hud_color")
                    cid = int(raw_val)
                except (ValueError, TypeError, OverflowError):
                    cid = int(spec.default)  # type: ignore[arg-type]
                cfg[k] = cid if cid in HUD_COLOR_IDS else int(spec.default)  # type: ignore[arg-type]
            case "round_lead":
                cfg[k] = _normalize_round_lead(raw_val)
            case "hotkey":
                val = str(raw_val or "").strip()
                parsed = parse_hotkey(val)
                if parsed is not None and _is_safe_global_hotkey(*parsed):
                    cfg[k] = format_hotkey(*parsed) or val
                else:
                    cfg[k] = str(spec.default)
            case _:
                assert_never(spec.kind)
    if _hotkeys_equal(cfg.get("key_enemies"), cfg.get("key_settings")):
        if _hotkeys_equal(cfg.get("key_settings"), DEFAULT_OVERLAY_CFG["key_enemies"]):
            cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_settings"])
        else:
            cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_enemies"])
    return cfg


def resolve_player_record(players: list[dict], query: str) -> dict | None:
    q = str(query or "").strip()
    if not q or not players:
        return None
    for p in players:
        if str(p.get("steamid", "")) == q:
            return p
    ql = q.lower()
    for p in players:
        if str(p.get("name", "")).strip().lower() == ql:
            return p
    partial = [p for p in players if ql in str(p.get("name", "")).lower()]
    if len(partial) == 1:
        return partial[0]
    return None


def load_overlay_cfg_file(config_path: Path | None = None) -> dict[str, object]:
    target = CONFIG_PATH if config_path is None else config_path
    raw = None
    migrated_disk = False
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8-sig"))
        except Exception:
            raw = None
    if isinstance(raw, dict):
        raw, migrated_disk = migrate_overlay_cfg_keys(raw)
    cfg = normalize_overlay_cfg(raw)
    if migrated_disk:
        try:
            atomic_write_text(target, json.dumps(cfg, indent=2))
        except OSError:
            pass
    return cfg


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp_path.write_text(text, encoding=encoding)
        for attempt in range(4):
            try:
                os.replace(tmp_path, path)
                return
            except PermissionError:
                if attempt >= 3:
                    raise
                time.sleep(0.015 * (2**attempt))
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def save_overlay_cfg_file(cfg: dict) -> None:
    atomic_write_text(CONFIG_PATH, json.dumps(cfg, indent=2))


def validate_overlay_cfg_updates(
    updates: dict,
    *,
    current_cfg: dict | None = None,
) -> tuple[dict[str, object], list[str]]:
    clean: dict[str, object] = {}
    errors: list[str] = []
    if not isinstance(updates, dict):
        return (clean, ["Overlay updates must be a JSON object."])
    for k, val in updates.items():
        if k in _OVERLAY_KEY_MIGRATIONS:
            errors.append(f"Setting '{k}' was renamed to '{_OVERLAY_KEY_MIGRATIONS[k]}'.")
            continue
        spec = OVERLAY_SPECS_BY_KEY.get(k)
        if spec is None:
            errors.append(f"Unknown overlay setting: {k}")
            continue
        match spec.kind:
            case "bool":
                if not isinstance(val, bool):
                    errors.append(f"'{k}' must be a boolean.")
                    continue
                clean[k] = val
            case "float":
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                    errors.append(f"'{k}' must be a finite number.")
                    continue
                lo = float(spec.min_val)  # type: ignore[arg-type]
                hi = float(spec.max_val)  # type: ignore[arg-type]
                f = float(val)
                if f < lo or f > hi:
                    errors.append(f"'{k}' must be between {lo} and {hi}.")
                    continue
                clean[k] = round(f, spec.decimals) if spec.decimals is not None else f
            case "int":
                if isinstance(val, bool) or not isinstance(val, int):
                    errors.append(f"'{k}' must be an integer.")
                    continue
                lo_i = int(spec.min_val)  # type: ignore[arg-type]
                hi_i = int(spec.max_val)  # type: ignore[arg-type]
                if val < lo_i or val > hi_i:
                    errors.append(f"'{k}' must be between {lo_i} and {hi_i}.")
                    continue
                clean[k] = val
            case "enum":
                valid = spec.enum_values or ()
                if not isinstance(val, str) or val not in valid:
                    errors.append(f"'{k}' must be one of {list(valid)}.")
                    continue
                clean[k] = val
            case "hud_color":
                if isinstance(val, bool) or not isinstance(val, int):
                    errors.append("'hud_color' must be an integer preset ID.")
                    continue
                if val not in HUD_COLOR_IDS:
                    errors.append(f"'hud_color' must be one of {sorted(HUD_COLOR_IDS)}.")
                    continue
                clean[k] = val
            case "round_lead":
                lo_r = int(spec.min_val)  # type: ignore[arg-type]
                hi_r = int(spec.max_val)  # type: ignore[arg-type]
                if isinstance(val, str) and val.strip().lower() == PLAYER_LOCK_ROUND_LEAD_AUTO:
                    clean[k] = PLAYER_LOCK_ROUND_LEAD_AUTO
                elif not isinstance(val, bool) and isinstance(val, int) and lo_r <= val <= hi_r:
                    clean[k] = val
                else:
                    errors.append(
                        f"'{k}' must be '{PLAYER_LOCK_ROUND_LEAD_AUTO}' or an integer between {lo_r} and {hi_r}."
                    )
            case "hotkey":
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"'{k}' must be a non-empty hotkey string.")
                    continue
                parsed = parse_hotkey(val.strip())
                if parsed is None:
                    errors.append(f"'{k}' is not a valid hotkey: {val}")
                    continue
                if not _is_safe_global_hotkey(*parsed):
                    errors.append(f"'{k}' must use Ctrl/Alt for typing keys: {val}")
                    continue
                clean[k] = format_hotkey(*parsed) or val.strip()
            case _:
                assert_never(spec.kind)
    if "key_enemies" in clean or "key_settings" in clean:
        if "key_enemies" in clean and "key_settings" in clean:
            eff_enemies = clean["key_enemies"]
            eff_settings = clean["key_settings"]
        elif isinstance(current_cfg, dict):
            eff_enemies = clean.get("key_enemies", current_cfg.get("key_enemies", DEFAULT_OVERLAY_CFG["key_enemies"]))
            eff_settings = clean.get("key_settings", current_cfg.get("key_settings", DEFAULT_OVERLAY_CFG["key_settings"]))
        else:
            eff_enemies = None
            eff_settings = None
        if eff_enemies is not None and eff_settings is not None and _hotkeys_equal(eff_enemies, eff_settings):
            errors.append("'key_enemies' and 'key_settings' cannot be assigned to the same hotkey.")
    return (clean, errors)
