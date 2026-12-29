from __future__ import annotations

import json
import sys
import threading
from functools import lru_cache
from pathlib import Path
from typing import Callable

DEFAULT_LANGUAGE = "en"

SUPPORTED_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("en", "English"),
    ("ko", "한국어"),
    ("ru", "Русский"),
    ("zh-CN", "简体中文"),
    ("pt-BR", "Português (Brasil)"),
    ("pl", "Polski"),
    ("tr", "Türkçe"),
    ("es", "Español"),
    ("de", "Deutsch"),
    ("fr", "Français"),
    ("uk", "Українська"),
    ("zh-TW", "繁體中文"),
    ("ja", "日本語"),
)

LANGUAGE_CODES: tuple[str, ...] = tuple(code for code, _ in SUPPORTED_LANGUAGES)
_LANGUAGE_CODE_SET: frozenset[str] = frozenset(LANGUAGE_CODES)
_LANGUAGE_ALIASES: dict[str, str] = {
    **{code.lower(): code for code in LANGUAGE_CODES},
    **{code.lower().replace("-", "_"): code for code in LANGUAGE_CODES},
    "zh": "zh-CN",
    "zh-hans": "zh-CN",
    "zh_hans": "zh-CN",
    "zh-sg": "zh-CN",
    "zh_sg": "zh-CN",
    "zh-hant": "zh-TW",
    "zh_hant": "zh-TW",
    "zh-hk": "zh-TW",
    "zh_hk": "zh-TW",
    "zh-mo": "zh-TW",
    "zh_mo": "zh-TW",
    "pt": "pt-BR",
    "ua": "uk",
    "jp": "ja",
    "kr": "ko",
}

_DEFAULT_UI_FONTS: tuple[str, ...] = (
    "Segoe UI",
    "Malgun Gothic",
    "Microsoft YaHei UI",
    "Microsoft JhengHei UI",
    "Yu Gothic UI",
    "Arial",
)

_LOCALE_UI_FONTS: dict[str, tuple[str, ...]] = {
    "ko": ("Malgun Gothic", "Segoe UI", "Arial"),
    "zh-CN": ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "Arial"),
    "zh-TW": ("Microsoft JhengHei UI", "Microsoft JhengHei", "Segoe UI", "Arial"),
    "ja": ("Yu Gothic UI", "MS UI Gothic", "Segoe UI", "Arial"),
}

_DEFAULT_HUD_FONTS: tuple[str, ...] = (
    "Bahnschrift",
    "Segoe UI",
    "Arial",
    "Malgun Gothic",
    "Microsoft YaHei UI",
    "Microsoft JhengHei UI",
    "Yu Gothic UI",
)

_LOCALE_HUD_FONTS: dict[str, tuple[str, ...]] = {
    "ko": ("Malgun Gothic", "Bahnschrift", "Segoe UI", "Arial"),
    "zh-CN": ("Microsoft YaHei UI", "Microsoft YaHei", "Bahnschrift", "Segoe UI"),
    "zh-TW": ("Microsoft JhengHei UI", "Microsoft JhengHei", "Bahnschrift", "Segoe UI"),
    "ja": ("Yu Gothic UI", "MS UI Gothic", "Bahnschrift", "Segoe UI"),
}

_lang_lock = threading.RLock()
_current_language: str = DEFAULT_LANGUAGE
_listeners: list[Callable[[str], None]] = []


def _locales_dirs() -> tuple[Path, ...]:
    dirs: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "truepov" / "locales")
        dirs.append(Path(meipass) / "locales")
    here = Path(__file__).resolve().parent / "locales"
    dirs.append(here)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        dirs.append(exe_dir / "_internal" / "truepov" / "locales")
        dirs.append(exe_dir / "locales")
    return tuple(dirs)


def is_supported_language(code: object) -> bool:
    return isinstance(code, str) and code.strip() in _LANGUAGE_CODE_SET


def normalize_language(code: object) -> str:
    if not isinstance(code, str):
        return DEFAULT_LANGUAGE
    raw = code.strip()
    if not raw:
        return DEFAULT_LANGUAGE
    if raw in _LANGUAGE_CODE_SET:
        return raw
    low = raw.lower()
    if low in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[low]
    base = low.replace("_", "-").split("-", 1)[0]
    if base in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[base]
    return DEFAULT_LANGUAGE


def ui_font_families(lang: str | None = None) -> list[str]:
    code = normalize_language(lang) if lang is not None else get_language()
    return list(_LOCALE_UI_FONTS.get(code, _DEFAULT_UI_FONTS))


def ui_font_css(lang: str | None = None) -> str:
    fams = ui_font_families(lang)
    return ", ".join(f'"{f}"' for f in fams) + ", sans-serif"


def hud_font_families(lang: str | None = None) -> list[str]:
    code = normalize_language(lang) if lang is not None else get_language()
    return list(_LOCALE_HUD_FONTS.get(code, _DEFAULT_HUD_FONTS))


@lru_cache(maxsize=32)
def load_catalog(lang: str) -> dict[str, str]:
    code = normalize_language(lang)
    for base in _locales_dirs():
        path = base / f"{code}.json"
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return {str(k): str(v) for k, v in raw.items()}
            except (OSError, ValueError):
                pass
    return {}


def get_language() -> str:
    with _lang_lock:
        return _current_language


def set_language(code: str) -> str:
    norm = normalize_language(code)
    with _lang_lock:
        global _current_language
        changed = norm != _current_language
        _current_language = norm
        cbs = list(_listeners) if changed else []
    for cb in cbs:
        try:
            cb(norm)
        except Exception:
            pass
    return norm


def register_language_listener(callback: Callable[[str], None]) -> None:
    with _lang_lock:
        if callback not in _listeners:
            _listeners.append(callback)


def unregister_language_listener(callback: Callable[[str], None]) -> None:
    with _lang_lock:
        try:
            _listeners.remove(callback)
        except ValueError:
            pass


def read_saved_language(app_dir: Path | None = None) -> str:
    if app_dir is None:
        if getattr(sys, "frozen", False):
            root = Path(sys.executable).resolve().parent
        else:
            root = Path(__file__).resolve().parent.parent
    else:
        root = app_dir
    cfg_path = root / "launcher_config.json"
    if cfg_path.is_file():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "language" in raw:
                return normalize_language(raw.get("language"))
        except (OSError, ValueError):
            pass
    return DEFAULT_LANGUAGE


def t(key: str, /, lang: str | None = None, **kwargs: object) -> str:
    code = normalize_language(lang) if lang is not None else get_language()
    catalog = load_catalog(code)
    text = catalog.get(key)
    if text is None and code != DEFAULT_LANGUAGE:
        text = load_catalog(DEFAULT_LANGUAGE).get(key)
    if text is None:
        text = key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            fallback = load_catalog(DEFAULT_LANGUAGE).get(key, key)
            try:
                return fallback.format(**kwargs)
            except (KeyError, ValueError, IndexError):
                return fallback
    return text
