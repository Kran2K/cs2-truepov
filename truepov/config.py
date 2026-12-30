from __future__ import annotations

import json
import math
import os
import re
import sys
import threading
import time
from pathlib import Path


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
PLAYER_LOCK_ROUND_LEAD_AUTO_TOOLTIP = (
    "Jumps to 1s before the first freezetime voice comm, or 3s before round start if no one speaks"
)
PLAYER_LOCK_KILL_LEAD_MIN = 0
PLAYER_LOCK_KILL_LEAD_MAX = 10
PLAYER_LOCK_KILL_LEAD_DEFAULT = 3
PLAYER_LOCK_KILL_LEAD_SEC = float(PLAYER_LOCK_KILL_LEAD_DEFAULT)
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
    "utility_hit_rel_x": 0.450,
    "utility_hit_rel_y": 0.695,
    "utility_hit_scale": 1.00,
    "skip_banner_rel_x": 0.830,
    "skip_banner_rel_y": 0.875,
    "skip_banner_scale": 1.00,
    "utility_chat_rel_x": 0.014,
    "utility_chat_rel_y": 0.835,
    "utility_chat_scale": 1.00,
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
    "web_overlay_port": WEB_OVERLAY_PORT_DEFAULT,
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
    "utility_hit_enabled": True,
    "skip_banner_enabled": True,
    "utility_chat_enabled": True,
    "voice_mode": "team",
    "voice_hud_enabled": True,
    "voice_enemy_reaction": False,
    "voice_enemy_reaction_sec": VOICE_REACTION_SEC_DEFAULT,
    "hud_color": 1,
    "player_lock_delay": PLAYER_LOCK_DEATH_DELAY_DEFAULT,
    "player_lock_round_lead": PLAYER_LOCK_ROUND_LEAD_DEFAULT,
    "player_lock_kill_lead": PLAYER_LOCK_KILL_LEAD_DEFAULT,
    "player_lock_death_lead": PLAYER_LOCK_DEATH_LEAD_DEFAULT,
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
    "utility_hit_rel_x": (-0.5, 1.5, None),
    "utility_hit_rel_y": (-0.5, 1.5, None),
    "utility_hit_scale": (0.50, 1.80, 2),
    "skip_banner_rel_x": (-0.5, 1.5, None),
    "skip_banner_rel_y": (-0.5, 1.5, None),
    "skip_banner_scale": (0.50, 1.80, 2),
    "utility_chat_rel_x": (-0.5, 1.5, None),
    "utility_chat_rel_y": (-0.5, 1.5, None),
    "utility_chat_scale": (0.50, 1.80, 2),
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
    "web_overlay_port": (WEB_OVERLAY_PORT_MIN, WEB_OVERLAY_PORT_MAX),
    "strafe_width": (STRAFE_WIDTH_MIN, STRAFE_WIDTH_MAX),
    "voice_enemy_reaction_sec": (VOICE_REACTION_SEC_MIN, VOICE_REACTION_SEC_MAX),
    "player_lock_delay": (PLAYER_LOCK_DEATH_DELAY_MIN, PLAYER_LOCK_DEATH_DELAY_MAX),
    "player_lock_kill_lead": (PLAYER_LOCK_KILL_LEAD_MIN, PLAYER_LOCK_KILL_LEAD_MAX),
    "player_lock_death_lead": (PLAYER_LOCK_DEATH_LEAD_MIN, PLAYER_LOCK_DEATH_LEAD_MAX),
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
    "utility_hit_enabled",
    "skip_banner_enabled",
    "utility_chat_enabled",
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
        cand = (BASE_DIR / rel_path).resolve()
        try:
            cand.relative_to(maps_root)
            if cand.is_file():
                return cand
        except ValueError:
            pass
    fb_cand = (MAPS_DIR / str(fallback_name)).resolve()
    try:
        fb_cand.relative_to(maps_root)
        return fb_cand
    except ValueError:
        return MAPS_DIR / Path(str(fallback_name)).name


def _steamid64_to_accountid(sid: str) -> int | None:
    if not isinstance(sid, str) or not sid or not sid.isascii() or not sid.isdigit():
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
            if k in cfg:
                cfg[k] = v
    for k, (lo, hi, dec) in _OVERLAY_FLOAT_BOUNDS.items():
        raw_val = cfg.get(k, DEFAULT_OVERLAY_CFG[k])
        try:
            if isinstance(raw_val, bool):
                raise TypeError("bool is not float")
            f = float(raw_val)
            if not math.isfinite(f):
                raise ValueError("non-finite float")
            f = max(lo, min(hi, f))
        except (ValueError, TypeError, OverflowError):
            f = float(DEFAULT_OVERLAY_CFG[k])
        cfg[k] = round(f, dec) if dec is not None else f
    for k, (lo, hi) in _OVERLAY_INT_BOUNDS.items():
        raw_val = cfg.get(k, DEFAULT_OVERLAY_CFG[k])
        try:
            if isinstance(raw_val, bool):
                raise TypeError("bool is not int")
            f = float(raw_val)
            if not math.isfinite(f):
                raise ValueError("non-finite float")
            cfg[k] = max(lo, min(hi, int(round(f))))
        except (ValueError, TypeError, OverflowError):
            cfg[k] = int(DEFAULT_OVERLAY_CFG[k])
    for k in _OVERLAY_BOOL_KEYS:
        cfg[k] = _coerce_bool(cfg.get(k, DEFAULT_OVERLAY_CFG[k]), bool(DEFAULT_OVERLAY_CFG[k]))
    for k, valid in _OVERLAY_STR_ENUMS.items():
        if cfg.get(k) not in valid:
            cfg[k] = DEFAULT_OVERLAY_CFG[k]
    raw_cid = cfg.get("hud_color", 1)
    try:
        if isinstance(raw_cid, bool) or (isinstance(raw_cid, float) and not math.isfinite(raw_cid)):
            raise ValueError("invalid hud_color")
        cid = int(raw_cid)
    except (ValueError, TypeError, OverflowError):
        cid = 1
    cfg["hud_color"] = cid if cid in HUD_COLOR_IDS else 1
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
            raw = json.loads(target.read_text(encoding="utf-8"))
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
        tmp_path.unlink(missing_ok=True)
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
        if k not in DEFAULT_OVERLAY_CFG:
            errors.append(f"Unknown overlay setting: {k}")
            continue
        if k in _OVERLAY_BOOL_KEYS:
            if not isinstance(val, bool):
                errors.append(f"'{k}' must be a boolean.")
                continue
            clean[k] = val
        elif k in _OVERLAY_FLOAT_BOUNDS:
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                errors.append(f"'{k}' must be a finite number.")
                continue
            lo, hi, dec = _OVERLAY_FLOAT_BOUNDS[k]
            f = float(val)
            if f < lo or f > hi:
                errors.append(f"'{k}' must be between {lo} and {hi}.")
                continue
            clean[k] = round(f, dec) if dec is not None else f
        elif k in _OVERLAY_INT_BOUNDS:
            if isinstance(val, bool) or not isinstance(val, int):
                errors.append(f"'{k}' must be an integer.")
                continue
            lo, hi = _OVERLAY_INT_BOUNDS[k]
            if val < lo or val > hi:
                errors.append(f"'{k}' must be between {lo} and {hi}.")
                continue
            clean[k] = val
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
            if val not in HUD_COLOR_IDS:
                errors.append(f"'hud_color' must be one of {sorted(HUD_COLOR_IDS)}.")
                continue
            clean[k] = val
        elif k == "player_lock_round_lead":
            if isinstance(val, str) and val.strip().lower() == PLAYER_LOCK_ROUND_LEAD_AUTO:
                clean[k] = PLAYER_LOCK_ROUND_LEAD_AUTO
            elif (
                not isinstance(val, bool)
                and isinstance(val, int)
                and PLAYER_LOCK_ROUND_LEAD_MIN <= val <= PLAYER_LOCK_ROUND_LEAD_MAX
            ):
                clean[k] = val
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
                errors.append(f"'{k}' must use Ctrl/Alt for typing keys: {val}")
                continue
            clean[k] = format_hotkey(*parsed) or val.strip()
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
