from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping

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
_catalog_cache: dict[str, Mapping[str, str]] = {}
_EMPTY_CATALOG: Mapping[str, str] = MappingProxyType({})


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
    parts = [p for p in low.replace("_", "-").split("-") if p]
    if len(parts) >= 2:
        two = f"{parts[0]}-{parts[1]}"
        if two in _LANGUAGE_ALIASES:
            return _LANGUAGE_ALIASES[two]
        if parts[0] == "zh" and ("hant" in parts[1:] or any(r in parts[1:] for r in ("tw", "hk", "mo"))):
            return "zh-TW"
    if parts and parts[0] in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[parts[0]]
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


def load_catalog(lang: str) -> Mapping[str, str]:
    code = normalize_language(lang)
    with _lang_lock:
        cached = _catalog_cache.get(code)
    if cached is not None:
        return cached
    for base in _locales_dirs():
        path = base / f"{code}.json"
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    frozen = MappingProxyType(
                        {str(k): v for k, v in raw.items() if isinstance(v, str) and v.strip()}
                    )
                    with _lang_lock:
                        _catalog_cache[code] = frozen
                    return frozen
            except (OSError, ValueError):
                pass
    with _lang_lock:
        _catalog_cache[code] = _EMPTY_CATALOG
    return _EMPTY_CATALOG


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
        except Exception as e:
            print(f"[i18n] Language listener failed: {e}", file=sys.stderr)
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
        from truepov.config import get_app_dir

        root = get_app_dir()
    else:
        root = app_dir
    cfg_path = root / "launcher_config.json"
    if cfg_path.is_file():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and "language" in raw:
                return normalize_language(raw.get("language"))
        except (OSError, ValueError):
            pass
    return DEFAULT_LANGUAGE


def t(key: str, /, lang: str | None = None, **kwargs: object) -> str:
    code = normalize_language(lang) if lang is not None else get_language()
    catalog = load_catalog(code)
    text = catalog.get(key)
    if (text is None or not text.strip()) and code != DEFAULT_LANGUAGE:
        text = load_catalog(DEFAULT_LANGUAGE).get(key)
    if text is None or not text.strip():
        text = key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError, IndexError, AttributeError, TypeError):
            if code == DEFAULT_LANGUAGE:
                return text
            fallback = load_catalog(DEFAULT_LANGUAGE).get(key, key)
            try:
                return fallback.format(**kwargs)
            except (KeyError, ValueError, IndexError, AttributeError, TypeError):
                return fallback
    return text
