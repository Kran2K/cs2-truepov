from __future__ import annotations

import bisect
import hashlib
import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
import types
import zipfile
from pathlib import Path
from typing import Callable

import lz4.block
import pyarrow as pa
import vpk

from truepov.config import (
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
    _sanitize_map_name,
    atomic_write_text,
    get_app_dir,
)
from truepov.models import P_ALIVE, P_IDX, P_SPOTTED, P_TEAM, P_X, P_Y


class ParseCancelled(Exception):
    """Raised when demo resolution or parsing is cancelled via a cancel token."""


_c4_procs_lock = threading.Lock()
_active_c4_procs: set[subprocess.Popen] = set()


def _check_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise ParseCancelled("Demo parsing cancelled")


def _terminate_proc(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        stdout = getattr(proc, "stdout", None)
        if stdout is not None:
            try:
                stdout.close()
            except OSError:
                pass
        with _c4_procs_lock:
            _active_c4_procs.discard(proc)


def cancel_all_c4_extractors() -> None:
    with _c4_procs_lock:
        procs = list(_active_c4_procs)
    for proc in procs:
        _terminate_proc(proc)

VOICE_MERGE_GAP_TICKS = 20

_FIREARM_SPEEDS: dict[str, tuple[int, int]] = {
    "deagle": (230, 230),
    "desert eagle": (230, 230),
    "revolver": (220, 220),
    "r8 revolver": (220, 220),
    "elite": (240, 240),
    "dual berettas": (240, 240),
    "fiveseven": (240, 240),
    "five-seven": (240, 240),
    "glock": (240, 240),
    "glock-18": (240, 240),
    "hkp2000": (240, 240),
    "p2000": (240, 240),
    "usp_silencer": (240, 240),
    "usp-s": (240, 240),
    "p250": (240, 240),
    "cz75a": (240, 240),
    "cz75-auto": (240, 240),
    "tec9": (240, 240),
    "tec-9": (240, 240),
    "mag7": (225, 225),
    "mag-7": (225, 225),
    "nova": (220, 220),
    "sawedoff": (210, 210),
    "sawed-off": (210, 210),
    "xm1014": (215, 215),
    "bizon": (240, 240),
    "pp-bizon": (240, 240),
    "mac10": (240, 240),
    "mac-10": (240, 240),
    "mp7": (220, 220),
    "mp5sd": (235, 235),
    "mp5-sd": (235, 235),
    "mp9": (240, 240),
    "p90": (230, 230),
    "ump45": (230, 230),
    "ump-45": (230, 230),
    "ak47": (215, 215),
    "ak-47": (215, 215),
    "aug": (220, 150),
    "famas": (220, 220),
    "galilar": (215, 215),
    "galil ar": (215, 215),
    "m4a1": (225, 225),
    "m4a4": (225, 225),
    "m4a1_silencer": (225, 225),
    "m4a1-s": (225, 225),
    "sg556": (210, 150),
    "sg 553": (210, 150),
    "m249": (195, 195),
    "negev": (150, 150),
    "awp": (200, 100),
    "g3sg1": (215, 120),
    "scar20": (215, 120),
    "scar-20": (215, 120),
    "ssg08": (230, 230),
    "ssg 08": (230, 230),
}


_NADE_WEAPON_CODES: dict[str, str] = {
    "hegrenade": "he",
    "flashbang": "flash",
    "smokegrenade": "smoke",
    "molotov": "molly",
    "incgrenade": "inc",
    "decoy": "decoy",
}


def get_weapon_max_speed(weapon_name: str | None, is_scoped: bool = False) -> tuple[int, bool]:
    w = str(weapon_name or "").strip().lower()
    if w.startswith("weapon_"):
        w = w[7:]
    pair = _FIREARM_SPEEDS.get(w)
    if pair is not None:
        return (pair[1] if is_scoped else pair[0], True)
    if any(g in w for g in ("grenade", "flashbang", "molotov", "smoke", "decoy", "incendiary")):
        return (245, False)
    return (250, False)


class _LiteTable(dict):
    def reindex(self, columns=None, axis=None, *args, **kwargs):
        if columns is None and args:
            columns = args[0]
        if columns is None:
            return self
        return _LiteTable({c: self[c] for c in columns if c in self})

    def insert(self, loc, column, value, allow_duplicates=False):
        self[column] = value


class _LiteDataFrame:
    def __init__(self, cols):
        self.cols = cols
        self.columns = []

    def to_pandas(self, *args, **kwargs):
        return _LiteTable(zip(self.columns, self.cols))


class _LitePolars(types.ModuleType):
    def from_arrow(self, arr):
        return arr

    def DataFrame(self, cols=None, *args, **kwargs):
        return _LiteDataFrame(cols or [])


if "polars" not in sys.modules:
    sys.modules["polars"] = _LitePolars("polars")

from demoparser2 import DemoParser


def find_steam_dir() -> Path | None:
    if sys.platform != "win32":
        return None
    import winreg

    for hive, subkey, val_name in (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ):
        try:
            with winreg.OpenKey(hive, subkey) as k:
                val, _ = winreg.QueryValueEx(k, val_name)
                if val:
                    p = Path(str(val))
                    if p.exists():
                        return p
        except OSError:
            continue
    fallback = Path(r"C:\Program Files (x86)\Steam")
    return fallback if fallback.exists() else None


def find_steam_exe() -> Path | None:
    steam_dir = find_steam_dir()
    if steam_dir is not None:
        exe = steam_dir / "steam.exe"
        if exe.exists():
            return exe
    fallback = Path(r"C:\Program Files (x86)\Steam\steam.exe")
    return fallback if fallback.exists() else None


def find_cs2_dir() -> Path | None:
    candidates: list[Path] = []
    steam_dir = find_steam_dir()
    if steam_dir is not None:
        vdf = steam_dir / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            try:
                txt = vdf.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                txt = ""
            blocks = re.split(r'(?m)^\s*"\d+"\s*$', txt)
            prioritized: list[Path] = []
            others: list[Path] = []
            for blk in blocks:
                m = re.search(r'"path"\s+"([^"]+)"', blk)
                if not m:
                    continue
                lib = Path(m.group(1).replace("\\\\", "\\"))
                if '"730"' in blk:
                    prioritized.append(lib)
                else:
                    others.append(lib)
            for lib in prioritized + others:
                candidates.append(lib / "steamapps" / "common" / "Counter-Strike Global Offensive")
        candidates.append(steam_dir / "steamapps" / "common" / "Counter-Strike Global Offensive")
    candidates.append(Path(r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike Global Offensive"))

    seen: set[Path] = set()
    for c in candidates:
        if c in seen:
            continue
        seen.add(c)
        if (c / "game" / "bin" / "win64" / "cs2.exe").exists() or (c / "game" / "csgo").exists():
            return c
    return None


def get_cs2_pak01() -> Path | None:
    cs2 = find_cs2_dir()
    if cs2 is None:
        return None
    pak = cs2 / "game" / "csgo" / "pak01_dir.vpk"
    return pak if pak.exists() else None


_CS2_ENGLISH_PLACES: dict[str, str] | None = None


def _load_cs2_english_places() -> dict[str, str]:
    global _CS2_ENGLISH_PLACES
    if _CS2_ENGLISH_PLACES is not None:
        return _CS2_ENGLISH_PLACES
    lookup: dict[str, str] = {}
    try:
        pak_path = get_cs2_pak01()
        if pak_path is not None:
            pak = vpk.open(str(pak_path))
            if "resource/csgo_english.txt" in pak:
                raw = pak.get_file("resource/csgo_english.txt").read()
                txt = (
                    raw.decode("utf-16", errors="replace")
                    if raw[:2] in (b"\xff\xfe", b"\xfe\xff")
                    else raw.decode("utf-8", errors="replace")
                )
                line_pat = re.compile(r'^\s*"((?:[^"\\]|\\.)+)"\s+"((?:[^"\\]|\\.)*)"')
                for line in txt.splitlines():
                    m = line_pat.match(line)
                    if not m:
                        continue
                    k = m.group(1).strip().lower()
                    v = m.group(2).replace('\\"', '"').strip()
                    if k and v and k not in lookup:
                        lookup[k] = v
    except Exception:
        lookup = {}
    _CS2_ENGLISH_PLACES = lookup
    return lookup


def _format_place_name(raw_token: str, lookup: dict[str, str]) -> str:
    tok = raw_token.strip()
    if not tok:
        return ""
    found = lookup.get(tok.lower())
    if found:
        return found
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", tok)


APP_DIR = get_app_dir()
MAPS_DIR = APP_DIR / "maps"
CACHE_DIR = APP_DIR / "cache"

SUPPORTED_MAPS = [
    "de_ancient",
    "de_anubis",
    "de_cache",
    "de_cbble",
    "de_dust2",
    "de_inferno",
    "de_mirage",
    "de_nuke",
    "de_overpass",
    "de_train",
    "de_vertigo",
    "cs_office",
]


def _is_na(v) -> bool:
    if v is None:
        return True
    if isinstance(v, (str, bytes)):
        return False
    if hasattr(v, "__iter__"):
        return False
    try:
        return not math.isfinite(float(v))
    except (TypeError, ValueError, OverflowError):
        return False


def _is_finite_num(v) -> bool:
    if v is None or isinstance(v, bool):
        return False
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError, OverflowError):
        return False


def _replace_with_retry(src: Path, dst: Path) -> None:
    for attempt in range(4):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt >= 3:
                raise
            time.sleep(0.05 * (attempt + 1))


def _save_qimage_atomic(img, out_path: Path, fmt: str, quality: int = -1) -> bool:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(f".{out_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        ok = img.save(str(tmp_path), fmt, quality) if quality >= 0 else img.save(str(tmp_path), fmt)
        if not ok or not tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
            return False
        _replace_with_retry(tmp_path, out_path)
        return True
    except OSError:
        tmp_path.unlink(missing_ok=True)
        return False


def _decode_vtex_to_png(data: bytes, png_out: Path) -> bool:
    n_bytes = len(data)
    if n_bytes < 16:
        return False
    num_blocks = struct.unpack_from("<I", data, 12)[0]
    if num_blocks > 4096 or 16 + num_blocks * 12 > n_bytes:
        return False
    data_end = 0
    w = h = 1024
    for i in range(num_blocks):
        base = 16 + i * 12
        tag = data[base : base + 4]
        rel_off, sz = struct.unpack_from("<II", data, base + 4)
        abs_off = base + 4 + rel_off
        if tag == b"DATA":
            if abs_off + 24 > n_bytes or abs_off + sz > n_bytes:
                return False
            data_end = abs_off + sz
            w, h = struct.unpack_from("<HH", data, abs_off + 20)
            break
    if not data_end or data_end >= n_bytes or w == 0 or h == 0 or w > 8192 or h > 8192:
        return False
    raw = data[data_end:]
    try:
        dec = lz4.block.decompress(raw, uncompressed_size=w * h * 4)
    except Exception:
        return False
    if len(dec) != w * h * 4:
        return False
    from PySide6.QtGui import QImage

    img = QImage(dec, w, h, w * 4, QImage.Format_RGBA8888)
    return _save_qimage_atomic(img, png_out, "PNG")


def _extract_vtex_embedded_jpg(data: bytes, jpg_out: Path) -> bool:
    idx = data.find(b"\x89PNG\r\n\x1a\n")
    if idx < 0:
        return False
    from PySide6.QtGui import QImage

    img = QImage.fromData(data[idx:])
    if img.isNull():
        return False
    return _save_qimage_atomic(img, jpg_out, "JPG", 82)


def _parse_overview_txt(txt: str, map_name: str) -> dict:
    clean_txt = re.sub(r"//[^\r\n]*", "", txt)
    meta: dict = {
        "map_name": map_name,
        "pos_x": -2000.0,
        "pos_y": 3250.0,
        "scale": 5.5,
        "image": f"maps/{map_name}_radar.png",
        "lower_image": None,
        "lower_max_z": None,
        "bombs": {},
    }

    def _parse_finite(raw: str) -> float | None:
        try:
            val = float(raw)
        except ValueError:
            return None
        return val if math.isfinite(val) else None

    for key in ("pos_x", "pos_y", "scale"):
        m = re.search(rf'"{key}"\s+"([^"]+)"', clean_txt)
        if m:
            val = _parse_finite(m.group(1))
            if val is not None and (key != "scale" or val > 0.0):
                meta[key] = val

    for site, kx, ky in (("A", "bombA_x", "bombA_y"), ("B", "bombB_x", "bombB_y")):
        mx = re.search(rf'"{kx}"\s+"([^"]+)"', clean_txt)
        my = re.search(rf'"{ky}"\s+"([^"]+)"', clean_txt)
        if mx and my:
            bx = _parse_finite(mx.group(1))
            by = _parse_finite(my.group(1))
            if bx is not None and by is not None:
                meta["bombs"][site] = [bx, by]

    m_lower = re.search(r'"lower"\s*\{([^}]*)\}', clean_txt, re.IGNORECASE | re.DOTALL)
    if m_lower:
        m_max = re.search(r'"AltitudeMax"\s+"([^"]+)"', m_lower.group(1), re.IGNORECASE)
        if m_max:
            lz = _parse_finite(m_max.group(1))
            if lz is not None:
                meta["lower_max_z"] = lz
    return meta


def sanitize_map_name(map_name: object) -> str:
    return _sanitize_map_name(map_name) or "unknown"


def extract_map_overview(map_name: str, pak=None) -> dict:
    map_name = sanitize_map_name(map_name)
    MAPS_DIR.mkdir(parents=True, exist_ok=True)
    meta_file = MAPS_DIR / f"{map_name}.json"
    png_out = MAPS_DIR / f"{map_name}_radar.png"
    lower_png_out = MAPS_DIR / f"{map_name}_lower_radar.png"
    bg_jpg_out = MAPS_DIR / f"{map_name}_bg.jpg"

    def _open_pak_if_needed():
        nonlocal pak
        if pak is None:
            pak_path = get_cs2_pak01()
            if pak_path is not None:
                pak = vpk.open(str(pak_path))
        return pak

    def _ensure_bg():
        if bg_jpg_out.exists():
            return
        p = _open_pak_if_needed()
        if p is None:
            return
        for res in ("360p", "720p"):
            shot_path = f"panorama/images/map_icons/screenshots/{res}/{map_name}_png.vtex_c"
            if shot_path in p:
                if _extract_vtex_embedded_jpg(p.get_file(shot_path).read(), bg_jpg_out):
                    return

    if meta_file.exists() and png_out.exists():
        try:
            cached_meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(cached_meta, dict) and "pos_x" in cached_meta and "scale" in cached_meta:
                _ensure_bg()
                return cached_meta
        except (OSError, ValueError):
            pass

    pak = _open_pak_if_needed()

    meta: dict = {
        "map_name": map_name,
        "pos_x": -2000.0,
        "pos_y": 3250.0,
        "scale": 5.5,
        "image": f"maps/{map_name}_radar.png",
        "lower_image": None,
        "lower_max_z": None,
        "bombs": {},
    }

    if pak is not None:
        txt_path = f"resource/overviews/{map_name}.txt"
        if txt_path in pak:
            txt = pak.get_file(txt_path).read().decode("utf-8", errors="replace")
            meta = _parse_overview_txt(txt, map_name)

        vtex_path = f"panorama/images/overheadmaps/{map_name}_radar_psd.vtex_c"
        if vtex_path in pak and not png_out.exists():
            _decode_vtex_to_png(pak.get_file(vtex_path).read(), png_out)

        lower_vtex_path = f"panorama/images/overheadmaps/{map_name}_lower_radar_psd.vtex_c"
        if lower_vtex_path in pak:
            if not lower_png_out.exists():
                _decode_vtex_to_png(pak.get_file(lower_vtex_path).read(), lower_png_out)
            if lower_png_out.exists():
                meta["lower_image"] = f"maps/{map_name}_lower_radar.png"

        _ensure_bg()

    atomic_write_text(meta_file, json.dumps(meta, indent=2))
    return meta


def extract_all_active_maps() -> list[str]:
    pak_path = get_cs2_pak01()
    if pak_path is None:
        return []
    pak = vpk.open(str(pak_path))
    extracted = []
    for m in SUPPORTED_MAPS:
        if f"panorama/images/overheadmaps/{m}_radar_psd.vtex_c" in pak:
            extract_map_overview(m, pak=pak)
            extracted.append(m)
    return extracted


def _report_progress(progress_cb: Callable[[int], None] | None, pct: int, last: list[int]):
    if progress_cb is None:
        return
    clamped = max(0, min(100, int(pct)))
    if clamped != last[0]:
        last[0] = clamped
        progress_cb(clamped)


_MAX_EXTRACTED_DEMO_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB safety limit
_CACHE_MAX_JSON_FILES = 24
_CACHE_MAX_TOTAL_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB
_STALE_TMP_AGE_SEC = 3600.0


def prune_cache_dir(
    cache_dir: Path | None = None,
    *,
    max_json_files: int = _CACHE_MAX_JSON_FILES,
    max_total_bytes: int = _CACHE_MAX_TOTAL_BYTES,
    protect: tuple[Path, ...] = (),
    tmp_max_age_sec: float = _STALE_TMP_AGE_SEC,
) -> int:
    root = CACHE_DIR if cache_dir is None else cache_dir
    if not root.is_dir():
        return 0
    protected_resolved: set[Path] = set()
    for p in protect:
        try:
            protected_resolved.add(p.resolve())
        except OSError:
            pass
    now = time.time()
    removed = 0
    json_entries: list[tuple[float, int, Path]] = []
    other_entries: list[tuple[float, int, Path]] = []
    total_bytes = 0

    try:
        items = list(root.iterdir())
    except OSError:
        return 0

    for p in items:
        try:
            if not p.is_file():
                continue
            rp = p.resolve()
            st = p.stat()
        except OSError:
            continue
        name = p.name
        if name == "truepov_crash.log":
            continue
        if name.endswith(".tmp"):
            if rp not in protected_resolved and (now - st.st_mtime) >= tmp_max_age_sec:
                try:
                    p.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
            continue
        total_bytes += st.st_size
        if rp in protected_resolved:
            continue
        low = name.lower()
        if low.endswith(".json"):
            json_entries.append((st.st_mtime, st.st_size, p))
        elif low.endswith(".dem"):
            other_entries.append((st.st_mtime, st.st_size, p))

    json_entries.sort(key=lambda item: item[0])
    while len(json_entries) > max(1, int(max_json_files)):
        _, sz, victim = json_entries.pop(0)
        try:
            victim.unlink(missing_ok=True)
            total_bytes = max(0, total_bytes - sz)
            removed += 1
        except OSError:
            pass

    if total_bytes > max_total_bytes:
        all_evictable = sorted(json_entries + other_entries, key=lambda item: item[0])
        for _, sz, victim in all_evictable:
            if total_bytes <= max_total_bytes:
                break
            try:
                victim.unlink(missing_ok=True)
                total_bytes = max(0, total_bytes - sz)
                removed += 1
            except OSError:
                pass
    return removed


def resolve_demo_file(
    input_path: Path,
    progress_cb: Callable[[int], None] | None = None,
    *,
    cancel_event: threading.Event | None = None,
) -> Path:
    last = [-1]
    _check_cancelled(cancel_event)
    lower = input_path.name.lower()
    if lower.endswith(".dem"):
        _report_progress(progress_cb, 12, last)
        return input_path

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if lower.endswith(".zst"):
        import zstandard as zstd

        raw_inner = Path(input_path.name[:-4]).name.strip(" .")
        if not raw_inner:
            raise ValueError(f"Invalid .zst demo filename: {input_path.name}")
        if raw_inner.lower().endswith(".dem"):
            raw_inner = raw_inner[:-4]
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_inner).strip(" .") or "demo"
        st = input_path.stat()
        zst_key = hashlib.md5(f"{input_path.resolve()}:{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:8]
        out_dem = CACHE_DIR / f"{safe_stem}_{zst_key}.dem"
        if not out_dem.exists() or out_dem.stat().st_mtime < st.st_mtime:
            _report_progress(progress_cb, 2, last)
            total_sz = max(1, st.st_size)
            dctx = zstd.ZstdDecompressor()
            tmp_dem = CACHE_DIR / f".{out_dem.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            written = 0
            try:
                with input_path.open("rb") as fin, tmp_dem.open("wb") as fout:
                    with dctx.stream_reader(fin) as reader:
                        while True:
                            _check_cancelled(cancel_event)
                            chunk = reader.read(1024 * 1024)
                            if not chunk:
                                break
                            written += len(chunk)
                            if written > _MAX_EXTRACTED_DEMO_BYTES:
                                raise ValueError("Decompressed .zst demo exceeds safety size limit")
                            fout.write(chunk)
                            _report_progress(progress_cb, 2 + int(10 * min(1.0, fin.tell() / total_sz)), last)
                _replace_with_retry(tmp_dem, out_dem)
            except Exception:
                tmp_dem.unlink(missing_ok=True)
                raise
        _report_progress(progress_cb, 12, last)
        return out_dem

    if lower.endswith(".zip"):
        st = input_path.stat()
        zip_key = hashlib.md5(f"{input_path.resolve()}:{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:8]
        with zipfile.ZipFile(input_path, "r") as zf:
            dem_infos = [
                info
                for info in zf.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(".dem")
                and "__macosx/" not in info.filename.lower().replace("\\", "/")
                and not Path(info.filename).name.startswith("._")
            ]
            if not dem_infos:
                raise ValueError(f"No .dem found inside zip: {input_path}")
            target_info = dem_infos[0]
            if target_info.file_size > _MAX_EXTRACTED_DEMO_BYTES:
                raise ValueError("Decompressed .zip demo exceeds safety size limit")
            target_name = target_info.filename
            raw_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(target_name).stem).strip(" .") or "demo"
            out_dem = CACHE_DIR / f"{raw_stem}_{zip_key}.dem"
            if not out_dem.exists() or out_dem.stat().st_mtime < st.st_mtime:
                _report_progress(progress_cb, 2, last)
                total_sz = max(1, target_info.file_size)
                done = 0
                tmp_dem = CACHE_DIR / f".{out_dem.name}.{os.getpid()}.{threading.get_ident()}.tmp"
                try:
                    with zf.open(target_name) as src, tmp_dem.open("wb") as dst:
                        while True:
                            _check_cancelled(cancel_event)
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            done += len(chunk)
                            if done > _MAX_EXTRACTED_DEMO_BYTES:
                                raise ValueError("Decompressed .zip demo exceeds safety size limit")
                            dst.write(chunk)
                            _report_progress(progress_cb, 2 + int(10 * min(1.0, done / total_sz)), last)
                    _replace_with_retry(tmp_dem, out_dem)
                except Exception:
                    tmp_dem.unlink(missing_ok=True)
                    raise
            _report_progress(progress_cb, 12, last)
            return out_dem

    raise ValueError(f"Unsupported demo file extension: {input_path.name}")


def get_cache_path(dem_path: Path, tick_step: int = 1) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    st = dem_path.stat()
    step = max(1, int(tick_step))
    key = hashlib.md5(f"v27:{dem_path.name}:{st.st_size}:{st.st_mtime_ns}:{step}".encode()).hexdigest()[:10]
    return CACHE_DIR / f"{dem_path.stem}_{key}.json"


def find_c4_extractor() -> Path | None:
    roots = [APP_DIR]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    for root in roots:
        for rel in ("tools/c4_extractor.exe", "c4_extractor.exe"):
            cand = root / rel
            if cand.is_file():
                return cand
    return None


def _start_c4_extractor(dem_path: Path) -> subprocess.Popen | None:
    exe = find_c4_extractor()
    if exe is None:
        return None
    kwargs: dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen([str(exe), str(dem_path)], **kwargs)
    except OSError:
        return None
    with _c4_procs_lock:
        _active_c4_procs.add(proc)
    return proc


def _collect_c4_timeline(
    proc: subprocess.Popen | None,
    sid_to_idx: dict,
    cancel_event: threading.Event | None = None,
) -> list[list]:
    if proc is None:
        return []
    _check_cancelled(cancel_event)
    out_bytes = b""
    try:
        deadline = time.monotonic() + 60.0
        while True:
            _check_cancelled(cancel_event)
            rem = deadline - time.monotonic()
            if rem <= 0.0:
                _terminate_proc(proc)
                return []
            try:
                out_bytes, _ = proc.communicate(timeout=min(0.25, rem))
                break
            except subprocess.TimeoutExpired:
                continue
    except ParseCancelled:
        _terminate_proc(proc)
        raise
    except Exception:
        _terminate_proc(proc)
        _check_cancelled(cancel_event)
        return []
    finally:
        with _c4_procs_lock:
            _active_c4_procs.discard(proc)
    _check_cancelled(cancel_event)
    if proc.returncode != 0 or not out_bytes:
        return []
    try:
        raw = json.loads(out_bytes.decode("utf-8"))
    except Exception:
        return []
    if not isinstance(raw, dict):
        return []

    sid_get = sid_to_idx.get
    out: list[list] = []
    raw_events = raw.get("events")
    if not isinstance(raw_events, list):
        return []
    for ev in raw_events:
        if not isinstance(ev, (list, tuple)) or len(ev) < 7:
            continue
        try:
            tk, st, x, y, z, carrier_sid, spot_sids = ev[:7]
            tk_i = int(tk)
            fx, fy, fz = float(x), float(y), float(z)
            if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(fz)):
                continue
            c_idx = sid_get(str(carrier_sid), -1) if carrier_sid else -1
            if c_idx is None:
                c_idx = -1
            sp_iter = spot_sids if isinstance(spot_sids, (list, tuple)) else ()
            sp_idxs = [si for s in sp_iter if (si := sid_get(str(s))) is not None]
            out.append([tk_i, str(st), fx, fy, fz, int(c_idx), sp_idxs])
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _to_list(col) -> list:
    if col is None:
        return []
    if hasattr(col, "to_pylist"):
        return col.to_pylist()
    return list(col)


def _take_list(col, indices: list[int], pa_indices: pa.Array | None = None) -> list:
    if col is None:
        return [None] * len(indices)
    if hasattr(col, "take"):
        idx_arr = pa_indices if pa_indices is not None else pa.array(indices, type=pa.int32())
        return col.take(idx_arr).to_pylist()
    return [col[i] for i in indices]


def _col(tbl: dict, key: str, n: int, default=None):
    raw = tbl.get(key)
    return _to_list(raw) if raw is not None else [default] * n


def _extract_match_info_from_rows(
    ticks: list,
    team_nums: list,
    clan_names: list,
    rounds_total: list,
) -> dict:
    teams: dict[int, tuple[str, int]] = {}
    valid_rows = [
        (int(tk), team_num, clan, score)
        for tk, team_num, clan, score in zip(ticks, team_nums, clan_names, rounds_total)
        if _is_finite_num(tk)
    ]
    valid_rows.sort(key=lambda x: x[0])
    for _, team_num, clan, score in valid_rows:
        if not _is_finite_num(team_num):
            continue
        t_num = int(team_num)
        if t_num not in (2, 3):
            continue
        c_name = "" if _is_na(clan) else str(clan).strip()
        if not c_name:
            c_name = "CT" if t_num == 3 else "T"
        t_score = int(score) if _is_finite_num(score) else 0
        teams[t_num] = (c_name, t_score)

    t3 = teams.get(3, ("CT", 0))
    t2 = teams.get(2, ("T", 0))
    ordered = sorted([(3, t3[0], t3[1]), (2, t2[0], t2[1])], key=lambda x: (x[2], 1 if x[0] == 3 else 0), reverse=True)
    return {
        "team1": ordered[0][1],
        "score1": ordered[0][2],
        "team2": ordered[1][1],
        "score2": ordered[1][2],
    }


def build_round_facts(
    rounds: list[dict],
    frames: list,
    frame_ticks: list[int],
    bomb_events: list[dict],
    tickrate: float = 64.0,
) -> list[dict]:
    if not rounds:
        return []
    tr = max(1.0, float(tickrate))
    n_rounds = len(rounds)
    n_frames = len(frames)
    plants_all = [
        int(e["tick"])
        for e in (bomb_events or [])
        if e.get("type", "bomb_planted") == "bomb_planted"
    ]
    defuses_all = [
        int(e["tick"])
        for e in (bomb_events or [])
        if e.get("type") == "bomb_defused"
    ]
    explodes_all = [
        int(e["tick"])
        for e in (bomb_events or [])
        if e.get("type") == "bomb_exploded"
    ]
    facts_out: list[dict] = []

    for ri, r in enumerate(rounds):
        r_start = int(r["start_tick"])
        r_end = int(r["end_tick"])
        fe = int(r.get("freeze_end_tick", r_start + 192))
        re_act = r_end - 128
        raw_end = max(r_start, re_act)

        next_rs: int | None = None
        if ri + 1 < n_rounds:
            next_r = rounds[ri + 1]
            next_fe = int(next_r.get("freeze_end_tick", int(next_r["start_tick"]) + 192))
            hint_nrs = r.get("next_round_start_tick")
            if hint_nrs is not None and raw_end < int(hint_nrs) <= next_fe:
                next_rs = int(hint_nrs)
            elif n_frames > 0:
                j0 = bisect.bisect_left(frame_ticks, raw_end)
                j1 = bisect.bisect_right(frame_ticks, next_fe)
                prev_map: dict[int, tuple[float, float, int]] | None = None
                for fi in range(j0, min(j1, n_frames)):
                    cur_map = {int(p[P_IDX]): (p[P_X], p[P_Y], int(p[P_ALIVE])) for p in frames[fi][2]}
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
                            next_rs = int(frames[fi][0])
                            break
                    prev_map = cur_map
                if next_rs is None:
                    next_rs = next_fe
            else:
                next_rs = next_fe

        plant_tick: int | None = None
        for pt in plants_all:
            if fe <= pt <= re_act:
                plant_tick = pt
        ct_end = 0
        t_end = 0
        if n_frames > 0:
            fi_end = min(n_frames - 1, max(0, bisect.bisect_right(frame_ticks, re_act + 12) - 1))
            for p in frames[fi_end][2]:
                if int(p[P_ALIVE]) == 1:
                    tm = int(p[P_TEAM])
                    if tm == 3:
                        ct_end += 1
                    elif tm == 2:
                        t_end += 1

        if plant_tick is not None:
            ev_hi = r_end + 16
            if any(plant_tick <= dt <= ev_hi for dt in defuses_all):
                winner, reason = 3, "defused"
            elif any(plant_tick <= et <= ev_hi for et in explodes_all):
                winner, reason = 2, "exploded"
            elif (re_act - plant_tick) / tr >= 39.0:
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

        players_facts: dict[str, dict] = {}
        if n_frames > 0:
            scan_end = max(r_start, next_rs - 1) if next_rs is not None else r_end
            re_act_save = max(r_start, re_act)
            need_save_facts = (
                ri + 1 < n_rounds
                and re_act_save > fe + int(20.0 * tr)
                and reason in ("exploded", "time_expired")
            )
            i0 = bisect.bisect_left(frame_ticks, min(r_start, fe))
            i1 = min(n_frames, bisect.bisect_right(frame_ticks, max(scan_end, r_end, re_act_save + 16)))

            seen_pids: set[int] = set()
            prev_alive: dict[int, int] = {}
            ever_alive: dict[int, bool] = {}
            death_tick: dict[int, int] = {}

            fe_team: dict[int, int] = {}
            fe_prev_alive: dict[int, int] = {}
            fe_ever_alive: dict[int, bool] = {}
            fe_death_tick: dict[int, int] = {}

            alive_team: dict[int, int] = {}
            fallback_team: dict[int, int] = {}
            last_alive_tick: dict[int, int] = {}
            end_alive: dict[int, bool] = {}

            en_outnumbered: dict[int, int] = {}
            spot_ticks: dict[int, list[int]] = {}
            last_spot: dict[int, int] = {}

            for fi in range(i0, i1):
                tk = int(frames[fi][0])
                p_states = frames[fi][2]
                in_scan = r_start <= tk <= scan_end
                in_rend = r_start <= tk <= r_end
                in_fe_win = fe <= tk <= re_act_save + 16
                in_save_win = need_save_facts and (fe <= tk <= re_act_save)

                present_al: dict[int, int] = {}
                alive_counts: dict[int, int] = {}
                alive_ids_by_team: dict[int, set[int]] = {}
                spotters_by_team: dict[int, set[int]] = {}
                if in_save_win:
                    for p in p_states:
                        if int(p[P_ALIVE]) == 1:
                            pid_i = int(p[P_IDX])
                            tm_i = int(p[P_TEAM])
                            alive_counts[tm_i] = alive_counts.get(tm_i, 0) + 1
                            s_ids = alive_ids_by_team.get(tm_i)
                            if s_ids is None:
                                s_ids = set()
                                alive_ids_by_team[tm_i] = s_ids
                            s_ids.add(pid_i)
                            if p[P_SPOTTED]:
                                sp_set = spotters_by_team.get(tm_i)
                                if sp_set is None:
                                    sp_set = set()
                                    spotters_by_team[tm_i] = sp_set
                                for sp_id in p[P_SPOTTED]:
                                    sp_set.add(int(sp_id))

                for p in p_states:
                    pid = int(p[P_IDX])
                    tm = int(p[P_TEAM])
                    al = int(p[P_ALIVE])
                    seen_pids.add(pid)
                    if tm in (2, 3) and pid not in fallback_team:
                        fallback_team[pid] = tm

                    if in_scan:
                        present_al[pid] = al
                        if al == 1:
                            ever_alive[pid] = True
                        if prev_alive.get(pid) == 1 and al == 0 and pid not in death_tick:
                            death_tick[pid] = tk

                    if in_rend and al == 1:
                        if tm in (2, 3) and pid not in alive_team:
                            alive_team[pid] = tm
                        last_alive_tick[pid] = tk
                        if tk >= re_act_save - 16:
                            end_alive[pid] = True

                    if in_fe_win:
                        if pid not in fe_team:
                            fe_team[pid] = tm
                        if al == 1:
                            fe_ever_alive[pid] = True
                        if fe_prev_alive.get(pid) == 1 and al == 0 and pid not in fe_death_tick:
                            fe_death_tick[pid] = tk
                        fe_prev_alive[pid] = al

                    if in_save_win and al == 1:
                        my_tm = fe_team[pid]
                        if reason == "time_expired" and pid not in en_outnumbered:
                            my_al = alive_counts.get(my_tm, 0)
                            en_al = sum(c for k, c in alive_counts.items() if k != my_tm)
                            if en_al >= 1 and ((en_al == 1 and my_al >= 2) or (en_al <= 2 and my_al >= en_al + 2)):
                                en_outnumbered[pid] = tk
                        if tk - last_spot.get(pid, -9999) >= 32:
                            en_by_pov = any(pid in sp_set for k, sp_set in spotters_by_team.items() if k != my_tm)
                            pov_by_en = False
                            if p[P_SPOTTED]:
                                for sp_id in p[P_SPOTTED]:
                                    sp_i = int(sp_id)
                                    if any(sp_i in ids for k, ids in alive_ids_by_team.items() if k != my_tm):
                                        pov_by_en = True
                                        break
                            if en_by_pov or pov_by_en:
                                spot_ticks.setdefault(pid, []).append(tk)
                                last_spot[pid] = tk

                if in_scan:
                    for pid in seen_pids:
                        prev_alive[pid] = present_al.get(pid, 0)

            for pid in sorted(seen_pids):
                pf: dict = {
                    "team": alive_team.get(pid, fallback_team.get(pid, 0)),
                    "fe_team": fe_team.get(pid, fallback_team.get(pid, 0)),
                    "ever_alive": bool(ever_alive.get(pid, False)),
                    "death_tick": death_tick.get(pid),
                    "fe_ever_alive": bool(fe_ever_alive.get(pid, False)),
                    "fe_death_tick": fe_death_tick.get(pid),
                    "last_alive_tick": last_alive_tick.get(pid, -1),
                    "end_alive": bool(end_alive.get(pid, False)),
                }
                if pid in en_outnumbered:
                    pf["en_outnumbered_tick"] = en_outnumbered[pid]
                if pid in spot_ticks:
                    pf["spot_ticks"] = spot_ticks[pid]
                players_facts[str(pid)] = pf

        facts_out.append(
            {
                "winner": winner,
                "reason": reason,
                "plant_tick": plant_tick,
                "ct_end": ct_end,
                "t_end": t_end,
                "next_round_start": next_rs,
                "players": players_facts,
            }
        )

    return facts_out


def _write_cache_atomic(
    out_json: Path,
    payload: dict,
    *,
    protect: tuple[Path, ...] = (),
    raise_on_error: bool = False,
):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        atomic_write_text(out_json, json.dumps(payload, separators=(",", ":"), allow_nan=False))
        prune_cache_dir(out_json.parent, protect=(out_json, *protect))
    except Exception:
        if raise_on_error:
            raise


def parse_demo(
    dem_input: Path,
    out_json: Path | None = None,
    tick_step: int = 1,
    progress_cb: Callable[[int], None] | None = None,
    async_cache: bool = True,
    cancel_event: threading.Event | None = None,
) -> tuple[dict, Path]:
    last_pct = [-1]
    _check_cancelled(cancel_event)
    _report_progress(progress_cb, 1, last_pct)
    dem_path = (
        dem_input
        if dem_input.name.lower().endswith(".dem")
        else resolve_demo_file(dem_input, progress_cb=progress_cb, cancel_event=cancel_event)
    )
    _check_cancelled(cancel_event)
    if out_json is None:
        out_json = get_cache_path(dem_path, tick_step=tick_step)
        if out_json.exists():
            try:
                payload = json.loads(out_json.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and "frames" in payload and "overview" in payload:
                    _report_progress(progress_cb, 100, last_pct)
                    return payload, out_json
            except (OSError, ValueError):
                pass
            try:
                out_json.unlink(missing_ok=True)
            except OSError:
                pass

    c4_proc = _start_c4_extractor(dem_path)
    try:
        return _parse_demo_uncached(
            dem_path,
            out_json,
            c4_proc,
            tick_step=tick_step,
            progress_cb=progress_cb,
            last_pct=last_pct,
            async_cache=async_cache,
            cancel_event=cancel_event,
        )
    finally:
        _terminate_proc(c4_proc)


_DEMO_EVENT_NAMES = [
    "round_start",
    "round_freeze_end",
    "round_end",
    "bomb_planted",
    "bomb_defused",
    "bomb_exploded",
    "bomb_beginplant",
    "bomb_begindefuse",
    "weapon_fire",
    "player_death",
    "player_hurt",
    "player_footstep",
    "smokegrenade_detonate",
    "smokegrenade_expired",
    "inferno_startburn",
    "inferno_expire",
    "player_blind",
    "flashbang_detonate",
]

_DEMO_TICK_PROPS = [
    "X",
    "Y",
    "Z",
    "yaw",
    "team_num",
    "is_alive",
    "life_state",
    "player_color",
    "approximate_spotted_by",
    "inventory",
    "is_bomb_planted",
    "team_clan_name",
    "team_rounds_total",
    "FORWARD",
    "BACK",
    "LEFT",
    "RIGHT",
    "is_walking",
    "DUCK",
    "JUMP",
    "FIRE",
    "RIGHTCLICK",
    "velocity_X",
    "velocity_Y",
    "active_weapon_name",
    "is_scoped",
    "is_airborne",
    "user_id",
    "CCSPlayerPawn.m_flEmitSoundTime",
    "CCSPlayerPawn.m_flVelocityModifier",
    "last_place_name",
    "m_bStartedArming",
    "is_defusing",
    "flash_duration",
    "ping",
]


def _extract_rounds_and_bombs(
    ev_map: dict,
) -> tuple[list[dict], list[dict], list[int], set[int], int]:
    round_start_ticks: list[int] = []
    round_start_exclude: set[int] = set()
    if "round_start" in ev_map:
        for rt in _to_list(ev_map["round_start"].get("tick")):
            if _is_finite_num(rt):
                ri = int(rt)
                round_start_ticks.append(ri)
                round_start_exclude.update((ri, ri + 1, ri + 2))
    round_start_ticks.sort()

    freeze_ticks = (
        sorted(int(t) for t in _to_list(ev_map["round_freeze_end"].get("tick")) if _is_finite_num(t))
        if "round_freeze_end" in ev_map
        else []
    )
    re_tbl = ev_map.get("round_end", {})
    re_ticks = _to_list(re_tbl.get("tick"))
    valid_ends = sorted(int(t) for t in re_ticks if _is_finite_num(t) and int(t) > 10)
    max_end_tick = valid_ends[-1] if valid_ends else 0
    rounds = []
    for r_i, end_tick in enumerate(valid_ends):
        prev_freezes = [ft for ft in freeze_ticks if ft < end_tick]
        start_tick = prev_freezes[-1] if prev_freezes else max(1, end_tick - 4000)
        rs_pos = bisect.bisect_right(round_start_ticks, end_tick)
        next_rs = round_start_ticks[rs_pos] if rs_pos < len(round_start_ticks) else None
        rounds.append(
            {
                "id": r_i,
                "start_tick": max(1, start_tick - 192),
                "freeze_end_tick": start_tick,
                "end_tick": min(end_tick + 128, max_end_tick + 128),
                "next_round_start_tick": next_rs,
            }
        )

    bomb_events = []
    for ev_name in ("bomb_planted", "bomb_defused", "bomb_exploded"):
        if ev_name in ev_map:
            b_tbl = ev_map[ev_name]
            b_ticks = _to_list(b_tbl.get("tick"))
            for t, usid in zip(b_ticks, _col(b_tbl, "user_steamid", len(b_ticks), "")):
                if not _is_finite_num(t):
                    continue
                bomb_events.append(
                    {"type": ev_name, "tick": int(t), "user_sid": "" if _is_na(usid) else str(usid)}
                )
    bomb_events.sort(key=lambda e: e["tick"])
    return (rounds, bomb_events, freeze_ticks, round_start_exclude, max_end_tick)


def _sample_tick_rows(
    ticks_col: list,
    max_end_tick: int,
    tick_step: int,
) -> tuple[bool, list[int], list[tuple[int, int, int]], list[int]]:
    tick_step = max(1, int(tick_step))
    n_rows = len(ticks_col)
    score_tick_lo = max_end_tick if max_end_tick > 0 else -1
    score_tick_hi = max_end_tick + 64 if max_end_tick > 0 else -1
    score_row_idxs: list[int] = []

    monotonic = True
    tick_spans: list[tuple[int, int, int]] = []
    prev_t = -10**9
    span_start = 0
    for row_i, t_raw in enumerate(ticks_col):
        if not _is_finite_num(t_raw):
            monotonic = False
            break
        ti = int(t_raw)
        if score_tick_lo <= ti <= score_tick_hi:
            score_row_idxs.append(row_i)
        if ti < prev_t:
            monotonic = False
            break
        if ti != prev_t:
            if prev_t != -10**9:
                tick_spans.append((prev_t, span_start, row_i))
            prev_t = ti
            span_start = row_i

    sampled_indices: list[int] = []
    tick_slices: list[tuple[int, int, int]] = []
    if monotonic:
        if n_rows > 0:
            tick_spans.append((prev_t, span_start, n_rows))
        for cur_tick, s_row, e_row in tick_spans[::tick_step]:
            s_pos = len(sampled_indices)
            sampled_indices.extend(range(s_row, e_row))
            tick_slices.append((cur_tick, s_pos, len(sampled_indices)))
    else:
        all_ticks = sorted({int(t) for t in ticks_col if _is_finite_num(t)})
        sampled_order = all_ticks[::tick_step]
        by_tick: dict[int, list[int]] = {t: [] for t in sampled_order}
        score_row_idxs.clear()
        for row_i, t_raw in enumerate(ticks_col):
            if not _is_finite_num(t_raw):
                continue
            ti = int(t_raw)
            bucket = by_tick.get(ti)
            if bucket is not None:
                bucket.append(row_i)
            if score_tick_lo <= ti <= score_tick_hi:
                score_row_idxs.append(row_i)
        for cur_tick in sampled_order:
            idxs = by_tick[cur_tick]
            s_pos = len(sampled_indices)
            sampled_indices.extend(idxs)
            tick_slices.append((cur_tick, s_pos, len(sampled_indices)))

    if not score_row_idxs and n_rows > 0:
        score_row_idxs = [i for i in range(max(0, n_rows - 40), n_rows) if _is_finite_num(ticks_col[i])]
    return (monotonic, sampled_indices, tick_slices, score_row_idxs)


def _extract_players_and_frames(
    wanted_ticks_tbl: dict,
    sampled_indices: list[int],
    tick_slices: list[tuple[int, int, int]],
    progress_cb: Callable[[int], None] | None,
    last_pct: list[int],
    *,
    identity_take: bool = False,
) -> tuple[list[dict], dict, list[int], list[list]]:
    n_sampled = len(sampled_indices)
    if identity_take:
        def _col_sampled(name: str) -> list:
            raw = wanted_ticks_tbl.get(name)
            return _to_list(raw) if raw is not None else [None] * n_sampled
    else:
        pa_idx = pa.array(sampled_indices, type=pa.int32()) if sampled_indices else None

        def _col_sampled(name: str) -> list:
            return _take_list(wanted_ticks_tbl.get(name), sampled_indices, pa_idx)

    sids_col = _col_sampled("steamid")
    names_col = _col_sampled("name")
    xs_col = _col_sampled("X")
    ys_col = _col_sampled("Y")
    zs_col = _col_sampled("Z")
    yaws_col = _col_sampled("yaw")
    teams_col = _col_sampled("team_num")
    alives_col = _col_sampled("is_alive")
    life_states_col = _col_sampled("life_state")
    colors_col = _col_sampled("player_color")
    spots_col = _col_sampled("approximate_spotted_by")
    invs_col = _col_sampled("inventory")
    planted_col = _col_sampled("is_bomb_planted")
    vxs_col = _col_sampled("velocity_X")
    vys_col = _col_sampled("velocity_Y")
    weapons_col = _col_sampled("active_weapon_name")
    scoped_col = _col_sampled("is_scoped")
    air_col = _col_sampled("is_airborne")
    user_ids_col = _col_sampled("user_id")
    pings_col = _col_sampled("ping")
    _report_progress(progress_cb, 60, last_pct)

    players = []
    sid_to_idx: dict = {}
    slot_counts: list[dict[int, int]] = []
    ping_counts: list[dict[int, int]] = []
    for sid_raw, name_raw, team_raw, uid_raw, ping_raw in zip(
        sids_col, names_col, teams_col, user_ids_col, pings_col
    ):
        if _is_na(sid_raw):
            continue
        p_idx = sid_to_idx.get(sid_raw)
        if p_idx is None:
            p_idx = len(players)
            sid_to_idx[sid_raw] = p_idx
            sid_to_idx[str(sid_raw)] = p_idx
            t_num = int(team_raw) if _is_finite_num(team_raw) else 0
            n_str = "" if _is_na(name_raw) else str(name_raw)
            n_norm = n_str.strip()
            init_name = n_str if (n_norm and n_norm.lower() != "unconnected") else "Player"
            players.append(
                {
                    "idx": p_idx,
                    "steamid": str(sid_raw),
                    "name": init_name,
                    "init_team": t_num,
                }
            )
            slot_counts.append({})
            ping_counts.append({})
        else:
            pl = players[p_idx]
            if not _is_na(name_raw) and name_raw != pl["name"]:
                n_str = str(name_raw)
                n_norm = n_str.strip()
                if n_norm and n_norm.lower() != "unconnected":
                    pl["name"] = n_str
            if pl["init_team"] not in (2, 3) and team_raw in (2, 3):
                pl["init_team"] = int(team_raw)
        if _is_finite_num(uid_raw):
            uid_i = int(uid_raw)
            if 0 <= uid_i < 64:
                counts = slot_counts[p_idx]
                counts[uid_i] = counts.get(uid_i, 0) + 1
        if _is_finite_num(ping_raw):
            ping_i = int(round(float(ping_raw)))
            if 0 <= ping_i <= 500:
                p_hist = ping_counts[p_idx]
                p_hist[ping_i] = p_hist.get(ping_i, 0) + 1

    for p_idx, pl in enumerate(players):
        counts = slot_counts[p_idx]
        pl["voice_slot"] = max(counts, key=counts.get) if counts else -1
        p_hist = ping_counts[p_idx]
        total_pings = sum(p_hist.values())
        if total_pings > 0:
            target = (total_pings + 1) // 2
            cum = 0
            med_ping = 0
            for pv, cnt in sorted(p_hist.items()):
                cum += cnt
                if cum >= target:
                    med_ping = pv
                    break
            pl["ping"] = med_ping
        else:
            pl["ping"] = None

    init_teams = [pl["init_team"] for pl in players]
    frames = []
    total_ticks = len(tick_slices)
    report_step = max(1, total_ticks // 25)
    sid_get = sid_to_idx.get

    for tick_i, (cur_tick, s_pos, e_pos) in enumerate(tick_slices):
        cur_planted = False
        p_states = []
        for idx in range(s_pos, e_pos):
            if planted_col[idx]:
                cur_planted = True
            p_idx = sid_get(sids_col[idx])
            x_raw = xs_col[idx]
            y_raw = ys_col[idx]
            if p_idx is None or not (_is_finite_num(x_raw) and _is_finite_num(y_raw)):
                continue

            inv_raw = invs_col[idx]
            has_c4 = (
                1
                if (isinstance(inv_raw, list) and any(isinstance(item, str) and "C4" in item for item in inv_raw))
                else 0
            )

            spot_raw = spots_col[idx]
            if isinstance(spot_raw, list) and spot_raw:
                spot_idxs = [si for s in spot_raw if (si := sid_get(s)) is not None]
            else:
                spot_idxs = []

            z_raw = zs_col[idx]
            yaw_raw = yaws_col[idx]
            team_raw = teams_col[idx]
            alive_raw = alives_col[idx]
            ls_raw = life_states_col[idx]
            life_state = int(ls_raw) if _is_finite_num(ls_raw) else (0 if alive_raw else 2)
            col_raw = colors_col[idx]
            vx_raw = vxs_col[idx]
            vy_raw = vys_col[idx]
            if alive_raw and _is_finite_num(vx_raw) and _is_finite_num(vy_raw):
                raw_spd = math.hypot(float(vx_raw), float(vy_raw))
                spd = 0 if (not math.isfinite(raw_spd) or raw_spd > 1000.0) else int(round(raw_spd))
            else:
                spd = 0
            max_spd, _ = get_weapon_max_speed(weapons_col[idx], bool(scoped_col[idx]))
            is_air = 1 if (alive_raw and air_col[idx]) else 0

            p_states.append(
                [
                    p_idx,
                    round(float(x_raw), 1),
                    round(float(y_raw), 1),
                    round(float(z_raw), 1) if _is_finite_num(z_raw) else 0.0,
                    round(float(yaw_raw), 1) if _is_finite_num(yaw_raw) else 0.0,
                    int(team_raw) if _is_finite_num(team_raw) else init_teams[p_idx],
                    1 if alive_raw else 0,
                    "gray" if _is_na(col_raw) else str(col_raw),
                    has_c4,
                    spot_idxs,
                    spd,
                    max_spd,
                    is_air,
                    life_state,
                ]
            )
        frames.append([cur_tick, 1 if cur_planted else 0, p_states])

        if tick_i % report_step == 0 and total_ticks > 0:
            _report_progress(progress_cb, 60 + int(25 * (tick_i / total_ticks)), last_pct)

    _report_progress(progress_cb, 86, last_pct)
    return (players, sid_to_idx, init_teams, frames)


def _build_shot_entry(
    ti: int, vx_r, vy_r, wpn_r, fallback_wpn: str, scoped_r, air_r
) -> list[int]:
    if _is_finite_num(vx_r) and _is_finite_num(vy_r):
        raw_spd = math.hypot(float(vx_r), float(vy_r))
        shot_spd = 0 if (not math.isfinite(raw_spd) or raw_spd > 1000.0) else int(round(raw_spd))
    else:
        shot_spd = 0
    w_name = str(wpn_r) if (not _is_na(wpn_r) and str(wpn_r)) else fallback_wpn
    shot_max_spd, _ = get_weapon_max_speed(w_name, bool(scoped_r))
    shot_air = 1 if air_r else 0
    thresh = shot_max_spd * ACCURATE_SPEED_RATIO
    if shot_air:
        acc_pct = 0
    elif shot_spd <= thresh:
        acc_pct = 100
    else:
        acc_pct = max(
            0,
            min(100, int(round(100.0 * (1.0 - (shot_spd - thresh) / max(1.0, shot_max_spd - thresh))))),
        )
    return [ti, shot_spd, shot_max_spd, acc_pct, shot_air, 0]


def _extract_pre_tick_combat_events(ev_map: dict, sid_get, n_players: int) -> dict:
    hurt_candidates: set[tuple[int, int]] = set()
    enemy_hit_rows: list[tuple[int, int, int]] = []
    raw_util_hurt_rows: list[tuple[int, str, int, int, int, int]] = []

    if "player_hurt" in ev_map and n_players > 0:
        ph_tbl = ev_map["player_hurt"]
        ph_ticks = _to_list(ph_tbl.get("tick"))
        n_ph = len(ph_ticks)
        ph_vics = _col(ph_tbl, "user_steamid", n_ph, "")
        ph_atts = _col(ph_tbl, "attacker_steamid", n_ph, "")
        ph_wpns = _col(ph_tbl, "weapon", n_ph, "")
        ph_hps = _col(ph_tbl, "health", n_ph, 0)
        ph_dhs = _col(ph_tbl, "dmg_health", n_ph, 0)
        ph_das = _col(ph_tbl, "dmg_armor", n_ph, 0)
        for ht, vsid, asid, wname, hp, dh, da in zip(
            ph_ticks, ph_vics, ph_atts, ph_wpns, ph_hps, ph_dhs, ph_das
        ):
            if not _is_finite_num(ht) or _is_na(vsid):
                continue
            v_idx = sid_get(vsid)
            if v_idx is None:
                v_idx = sid_get(str(vsid))
            if v_idx is None:
                continue
            a_idx = None
            if not _is_na(asid):
                a_idx = sid_get(asid)
                if a_idx is None:
                    a_idx = sid_get(str(asid))
            if a_idx is not None and a_idx == v_idx:
                continue
            w_norm = str(wname or "").strip().lower()
            if w_norm.startswith("weapon_"):
                w_norm = w_norm[7:]
            u_kind: str | None = None
            if w_norm == "hegrenade":
                u_kind = "he"
            elif w_norm in ("inferno", "molotov", "incgrenade"):
                u_kind = "fire"
            if u_kind is not None and a_idx is not None:
                dh_u = int(dh) if _is_finite_num(dh) else 0
                if dh_u > 0:
                    hp_u = int(hp) if _is_finite_num(hp) else 0
                    raw_util_hurt_rows.append((int(ht), u_kind, a_idx, v_idx, dh_u, 1 if hp_u <= 0 else 0))
            _, is_firearm = get_weapon_max_speed(wname)
            if not is_firearm:
                continue
            ti_h = int(ht)
            dh_i = int(dh) if _is_finite_num(dh) else 0
            da_i = int(da) if _is_finite_num(da) else 0
            if a_idx is not None and (dh_i > 0 or da_i > 0):
                enemy_hit_rows.append((ti_h, a_idx, v_idx))
            hp_i = int(hp) if _is_finite_num(hp) else 0
            if hp_i > 0:
                hurt_candidates.add((ti_h, v_idx))

    fire_lookup: dict[tuple[int, int], str] = {}
    raw_nade_throws: list[tuple[int, int, str]] = []
    if "weapon_fire" in ev_map and n_players > 0:
        wf_tbl = ev_map["weapon_fire"]
        wf_ticks = _to_list(wf_tbl.get("tick"))
        wf_sids = _col(wf_tbl, "user_steamid", len(wf_ticks), "")
        wf_wpns = _col(wf_tbl, "weapon", len(wf_ticks), "")
        for wt, wsid, wname in zip(wf_ticks, wf_sids, wf_wpns):
            if not _is_finite_num(wt) or _is_na(wsid):
                continue
            p_idx = sid_get(wsid)
            if p_idx is None:
                p_idx = sid_get(str(wsid))
            if p_idx is None:
                continue
            _, is_firearm = get_weapon_max_speed(wname)
            if is_firearm:
                fire_lookup[(int(wt), p_idx)] = str(wname)
            else:
                w_norm = str(wname or "").strip().lower()
                if w_norm.startswith("weapon_"):
                    w_norm = w_norm[7:]
                nade_code = _NADE_WEAPON_CODES.get(w_norm)
                if nade_code is not None:
                    raw_nade_throws.append((int(wt), p_idx, nade_code))

    has_beginplant_ev = False
    has_begindefuse_ev = False
    for ev_name, radio_code in (("bomb_beginplant", "plant"), ("bomb_begindefuse", "defuse")):
        if ev_name in ev_map and n_players > 0:
            ev_tbl = ev_map[ev_name]
            ev_ticks = _to_list(ev_tbl.get("tick"))
            ev_sids = _col(ev_tbl, "user_steamid", len(ev_ticks), "")
            for bt, bsid in zip(ev_ticks, ev_sids):
                if not _is_finite_num(bt) or _is_na(bsid):
                    continue
                p_idx = sid_get(bsid)
                if p_idx is None:
                    p_idx = sid_get(str(bsid))
                if p_idx is not None:
                    raw_nade_throws.append((int(bt), p_idx, radio_code))
                    if radio_code == "plant":
                        has_beginplant_ev = True
                    else:
                        has_begindefuse_ev = True

    has_player_blind_ev = (
        "player_blind" in ev_map and len(_to_list(ev_map["player_blind"].get("tick"))) > 0
    )
    fd_by_tick: dict[int, list[tuple[int, int, float, float, float]]] = {}
    if not has_player_blind_ev and "flashbang_detonate" in ev_map and n_players > 0:
        fd_tbl = ev_map["flashbang_detonate"]
        fd_ticks = _to_list(fd_tbl.get("tick"))
        n_fd = len(fd_ticks)
        fd_sids = _col(fd_tbl, "user_steamid", n_fd, "")
        fd_eids = _col(fd_tbl, "entityid", n_fd, 0)
        fd_xs = _col(fd_tbl, "x", n_fd, 0.0)
        fd_ys = _col(fd_tbl, "y", n_fd, 0.0)
        fd_zs = _col(fd_tbl, "z", n_fd, 0.0)
        for ft_r, fsid, feid, fx_r, fy_r, fz_r in zip(fd_ticks, fd_sids, fd_eids, fd_xs, fd_ys, fd_zs):
            if not _is_finite_num(ft_r) or _is_na(fsid):
                continue
            a_idx = sid_get(fsid)
            if a_idx is None:
                a_idx = sid_get(str(fsid))
            if a_idx is None:
                continue
            eid_i = int(feid) if _is_finite_num(feid) else 0
            fx_v = float(fx_r) if _is_finite_num(fx_r) else 0.0
            fy_v = float(fy_r) if _is_finite_num(fy_r) else 0.0
            fz_v = float(fz_r) if _is_finite_num(fz_r) else 0.0
            fd_by_tick.setdefault(int(ft_r), []).append((a_idx, eid_i, fx_v, fy_v, fz_v))

    return {
        "hurt_candidates": hurt_candidates,
        "enemy_hit_rows": enemy_hit_rows,
        "raw_util_hurt_rows": raw_util_hurt_rows,
        "fire_lookup": fire_lookup,
        "raw_nade_throws": raw_nade_throws,
        "has_beginplant_ev": has_beginplant_ev,
        "has_begindefuse_ev": has_begindefuse_ev,
        "has_player_blind_ev": has_player_blind_ev,
        "fd_by_tick": fd_by_tick,
    }


def _extract_tick_streams(
    wanted_ticks_tbl: dict,
    ticks_col: list,
    monotonic: bool,
    sid_get,
    n_players: int,
    round_start_exclude: set[int],
    combat: dict,
) -> dict:
    n_rows = len(ticks_col)
    ks_ticks: list[list[int]] = [[] for _ in range(n_players)]
    ks_masks: list[list[int]] = [[] for _ in range(n_players)]
    shots: list[list[list[int]]] = [[] for _ in range(n_players)]
    bullet_hits: list[list[int]] = [[] for _ in range(n_players)]
    footsteps: list[list[int]] = [[] for _ in range(n_players)]
    places: list[str] = [""]
    place_to_id: dict[str, int] = {"": 0}
    raw_place_to_id: dict[str, int] = {"": 0}
    player_places: list[list[list[int]]] = [[] for _ in range(n_players)]
    flash_dur_samples: dict[tuple[int, int], tuple[float, bool, float, float, float]] = {}

    hurt_candidates: set[tuple[int, int]] = combat["hurt_candidates"]
    fire_lookup: dict[tuple[int, int], str] = combat["fire_lookup"]
    raw_nade_throws: list[tuple[int, int, str]] = combat["raw_nade_throws"]
    fd_by_tick: dict[int, list[tuple[int, int, float, float, float]]] = combat["fd_by_tick"]
    hurt_watch_keys: set[tuple[int, int]] = {
        (ht + d, v_idx) for ht, v_idx in hurt_candidates for d in (1, 2, 3, 4)
    }
    hurt_watch_ticks: set[int] = {t for t, _ in hurt_watch_keys}
    fd_watch_ticks: set[int] = {t for ft in fd_by_tick for t in (ft - 1, ft)}

    if n_players > 0 and n_rows > 0:
        all_sids = _col(wanted_ticks_tbl, "steamid", n_rows, None)
        all_alives = _col(wanted_ticks_tbl, "is_alive", n_rows, False)
        all_w = _col(wanted_ticks_tbl, "FORWARD", n_rows, False)
        all_a = _col(wanted_ticks_tbl, "LEFT", n_rows, False)
        all_s = _col(wanted_ticks_tbl, "BACK", n_rows, False)
        all_d = _col(wanted_ticks_tbl, "RIGHT", n_rows, False)
        all_sh = _col(wanted_ticks_tbl, "is_walking", n_rows, False)
        all_ct = _col(wanted_ticks_tbl, "DUCK", n_rows, False)
        all_sp = _col(wanted_ticks_tbl, "JUMP", n_rows, False)
        all_lmb = _col(wanted_ticks_tbl, "FIRE", n_rows, False)
        all_rmb = _col(wanted_ticks_tbl, "RIGHTCLICK", n_rows, False)
        all_emit = _col(wanted_ticks_tbl, "CCSPlayerPawn.m_flEmitSoundTime", n_rows, None)
        place_lookup = _load_cs2_english_places()
        all_places = _col(wanted_ticks_tbl, "last_place_name", n_rows, "")

        def _resolve_pid(alive_now: bool, raw_p) -> int:
            if not alive_now or _is_na(raw_p):
                return 0
            raw_s = str(raw_p).strip()
            if not raw_s:
                return 0
            cached = raw_place_to_id.get(raw_s)
            if cached is not None:
                return cached
            disp = _format_place_name(raw_s, place_lookup)
            pid = place_to_id.get(disp)
            if pid is None:
                pid = len(places)
                places.append(disp)
                place_to_id[disp] = pid
            raw_place_to_id[raw_s] = pid
            return pid

        has_fires = bool(fire_lookup)
        all_vx = _col(wanted_ticks_tbl, "velocity_X", n_rows, 0.0) if has_fires else None
        all_vy = _col(wanted_ticks_tbl, "velocity_Y", n_rows, 0.0) if has_fires else None
        all_wpn = _col(wanted_ticks_tbl, "active_weapon_name", n_rows, "") if has_fires else None
        all_scoped = _col(wanted_ticks_tbl, "is_scoped", n_rows, False) if has_fires else None
        all_air = _col(wanted_ticks_tbl, "is_airborne", n_rows, False) if has_fires else None
        has_hurts = bool(hurt_watch_keys)
        all_vm = _col(wanted_ticks_tbl, "CCSPlayerPawn.m_flVelocityModifier", n_rows, None) if has_hurts else None
        vm_samples: dict[tuple[int, int], float] = {}

        need_plant_fallback = not combat["has_beginplant_ev"]
        need_defuse_fallback = not combat["has_begindefuse_ev"]
        need_flash_fallback = bool(fd_by_tick)
        all_arm = _col(wanted_ticks_tbl, "m_bStartedArming", n_rows, False) if need_plant_fallback else None
        all_def = _col(wanted_ticks_tbl, "is_defusing", n_rows, False) if need_defuse_fallback else None
        all_fdur = _col(wanted_ticks_tbl, "flash_duration", n_rows, 0.0) if need_flash_fallback else None
        all_fx = _col(wanted_ticks_tbl, "X", n_rows, 0.0) if need_flash_fallback else None
        all_fy = _col(wanted_ticks_tbl, "Y", n_rows, 0.0) if need_flash_fallback else None
        all_fz = _col(wanted_ticks_tbl, "Z", n_rows, 0.0) if need_flash_fallback else None
        prev_arming: list[bool] = [False] * n_players
        prev_defusing: list[bool] = [False] * n_players
        prev_emit: list[float | None] = [None] * n_players
        prev_alive_fs: list[bool] = [False] * n_players
        last_mask = [-1] * n_players
        last_place = [-1] * n_players

        def _consume_player_tick(
            p_idx: int, ti: int, mask: int, alive_now: bool, emit_raw, pid: int, arm_raw, def_raw
        ):
            if alive_now:
                if _is_finite_num(emit_raw):
                    emit_f = float(emit_raw)
                    if (
                        prev_alive_fs[p_idx]
                        and prev_emit[p_idx] is not None
                        and emit_f > prev_emit[p_idx] + 1e-4
                        and ti not in round_start_exclude
                    ):
                        footsteps[p_idx].append(ti)
                    prev_emit[p_idx] = emit_f
                prev_alive_fs[p_idx] = True
                if need_plant_fallback:
                    arm_now = bool(arm_raw) if (arm_raw is not None and arm_raw == arm_raw) else False
                    if arm_now and not prev_arming[p_idx]:
                        raw_nade_throws.append((ti, p_idx, "plant"))
                    prev_arming[p_idx] = arm_now
                if need_defuse_fallback:
                    def_now = bool(def_raw) if (def_raw is not None and def_raw == def_raw) else False
                    if def_now and not prev_defusing[p_idx]:
                        raw_nade_throws.append((ti, p_idx, "defuse"))
                    prev_defusing[p_idx] = def_now
            else:
                prev_emit[p_idx] = None
                prev_alive_fs[p_idx] = False
                prev_arming[p_idx] = False
                prev_defusing[p_idx] = False

            if pid != last_place[p_idx]:
                last_place[p_idx] = pid
                player_places[p_idx].append([ti, pid])
            if mask != last_mask[p_idx]:
                last_mask[p_idx] = mask
                ks_ticks[p_idx].append(ti)
                ks_masks[p_idx].append(mask)

        per_player_raw: list[list[tuple[int, int, bool, object, int, object, object]]] | None = (
            None if monotonic else [[] for _ in range(n_players)]
        )
        for row_i, (t_raw, sid_raw, alive_raw, kw, ka, ks, kd, ksh, kct, ksp, kl, kr, emit_raw, raw_pl) in enumerate(
            zip(
                ticks_col,
                all_sids,
                all_alives,
                all_w,
                all_a,
                all_s,
                all_d,
                all_sh,
                all_ct,
                all_sp,
                all_lmb,
                all_rmb,
                all_emit,
                all_places,
            )
        ):
            if _is_na(sid_raw) or not _is_finite_num(t_raw):
                continue
            p_idx = sid_get(sid_raw)
            if p_idx is None:
                continue
            ti = int(t_raw)
            alive_now = bool(alive_raw)
            if has_hurts and ti in hurt_watch_ticks and (ti, p_idx) in hurt_watch_keys:
                vm_r = all_vm[row_i]
                if _is_finite_num(vm_r):
                    vm_samples[(ti, p_idx)] = float(vm_r)
            if need_flash_fallback and ti in fd_watch_ticks:
                fd_r = all_fdur[row_i]
                fd_v = float(fd_r) if _is_finite_num(fd_r) else 0.0
                fx_r, fy_r, fz_r = all_fx[row_i], all_fy[row_i], all_fz[row_i]
                flash_dur_samples[(ti, p_idx)] = (
                    fd_v,
                    alive_now,
                    float(fx_r) if _is_finite_num(fx_r) else 0.0,
                    float(fy_r) if _is_finite_num(fy_r) else 0.0,
                    float(fz_r) if _is_finite_num(fz_r) else 0.0,
                )
            pid = _resolve_pid(alive_now, raw_pl)
            if alive_now:
                mask = (
                    (KEY_W if kw else 0)
                    | (KEY_A if ka else 0)
                    | (KEY_S if ks else 0)
                    | (KEY_D if kd else 0)
                    | (KEY_SHIFT if ksh else 0)
                    | (KEY_CTRL if kct else 0)
                    | (KEY_SPACE if ksp else 0)
                    | (KEY_LMB if kl else 0)
                    | (KEY_RMB if kr else 0)
                )
                if has_fires:
                    fw = fire_lookup.pop((ti, p_idx), None)
                    if fw is not None:
                        shots[p_idx].append(
                            _build_shot_entry(
                                ti, all_vx[row_i], all_vy[row_i], all_wpn[row_i], fw, all_scoped[row_i], all_air[row_i]
                            )
                        )
            else:
                mask = 0
            arm_r = all_arm[row_i] if all_arm is not None else False
            def_r = all_def[row_i] if all_def is not None else False
            if per_player_raw is None:
                _consume_player_tick(p_idx, ti, mask, alive_now, emit_raw, pid, arm_r, def_r)
            else:
                per_player_raw[p_idx].append((ti, mask, alive_now, emit_raw, pid, arm_r, def_r))

        if per_player_raw is not None:
            for p_idx, seq in enumerate(per_player_raw):
                seq.sort(key=lambda item: item[0])
                for ti, mask, alive_now, emit_raw, pid, arm_r, def_r in seq:
                    _consume_player_tick(p_idx, ti, mask, alive_now, emit_raw, pid, arm_r, def_r)

        for ht, v_idx in hurt_candidates:
            post_vms = [vm_samples[(ht + d, v_idx)] for d in (1, 2, 3, 4) if (ht + d, v_idx) in vm_samples]
            if (not post_vms) or (min(post_vms) < 0.99):
                bullet_hits[v_idx].append(ht)

    for i in range(n_players):
        if bullet_hits[i]:
            bullet_hits[i] = sorted(set(bullet_hits[i]))
    for s_list in shots:
        s_list.sort(key=lambda item: item[0])

    has_keystrokes = any(any(m != 0 for m in ms) for ms in ks_masks)
    keystrokes = [[ks_ticks[i], ks_masks[i]] for i in range(n_players)]
    return {
        "keystrokes": keystrokes,
        "has_keystrokes": has_keystrokes,
        "shots": shots,
        "bullet_hits": bullet_hits,
        "footsteps": footsteps,
        "places": places,
        "player_places": player_places,
        "flash_dur_samples": flash_dur_samples,
    }


def _pair_utility_events(start_tbl: dict | None, end_tbl: dict | None, freeze_ticks: list[int], max_dur_ticks: int) -> list[list]:
    if not start_tbl:
        return []
    ends_by_eid: dict[int, list[int]] = {}
    if end_tbl:
        e_ticks = _to_list(end_tbl.get("tick"))
        e_eids = _col(end_tbl, "entityid", len(e_ticks), None)
        for et, eeid in zip(e_ticks, e_eids):
            if not _is_finite_num(et) or not _is_finite_num(eeid):
                continue
            ends_by_eid.setdefault(int(eeid), []).append(int(et))
        for lst in ends_by_eid.values():
            lst.sort()

    s_ticks = _to_list(start_tbl.get("tick"))
    n_s = len(s_ticks)
    s_eids = _col(start_tbl, "entityid", n_s, None)
    s_xs = _col(start_tbl, "x", n_s, None)
    s_ys = _col(start_tbl, "y", n_s, None)
    s_zs = _col(start_tbl, "z", n_s, 0.0)
    raw_starts = []
    for st_r, seid_r, sx_r, sy_r, sz_r in zip(s_ticks, s_eids, s_xs, s_ys, s_zs):
        if not _is_finite_num(st_r) or not _is_finite_num(sx_r) or not _is_finite_num(sy_r):
            continue
        eid_i = int(seid_r) if _is_finite_num(seid_r) else -1
        sz_v = float(sz_r) if _is_finite_num(sz_r) else 0.0
        raw_starts.append((int(st_r), eid_i, float(sx_r), float(sy_r), sz_v))
    raw_starts.sort(key=lambda item: item[0])

    out: list[list] = []
    for st_i, eid_i, sx_v, sy_v, sz_v in raw_starts:
        et_i = st_i + max_dur_ticks
        cand_list = ends_by_eid.get(eid_i)
        if cand_list:
            for pos, cand_et in enumerate(cand_list):
                if st_i <= cand_et <= st_i + max_dur_ticks:
                    et_i = cand_et
                    cand_list.pop(pos)
                    break
        nf_pos = bisect.bisect_right(freeze_ticks, st_i)
        if nf_pos < len(freeze_ticks):
            et_i = min(et_i, freeze_ticks[nf_pos])
        if et_i > st_i:
            out.append([st_i, et_i, round(sx_v, 1), round(sy_v, 1), round(sz_v, 1)])
    return out


def _record_flash_hit(
    flash_hits: list[list[list]],
    flash_groups: dict[tuple[int, int, int], tuple[set[int], float]],
    t_i: int,
    a_idx: int,
    v_idx: int,
    eid_i: int,
    dur: float,
) -> None:
    flash_hits[a_idx].append([t_i, v_idx, round(dur, 2)])
    key = (t_i, a_idx, eid_i)
    grp = flash_groups.get(key)
    if grp is None:
        flash_groups[key] = ({v_idx}, dur)
    else:
        grp[0].add(v_idx)
        if dur > grp[1]:
            flash_groups[key] = (grp[0], dur)


def _finalize_flash_groups(
    flash_groups: dict[tuple[int, int, int], tuple[set[int], float]],
    flashes: list[list[list]],
    flash_hits: list[list[list]],
) -> None:
    for (t_i, a_idx, _), (victims, max_dur) in flash_groups.items():
        flashes[a_idx].append([t_i, len(victims), round(max_dur, 1)])
    for f_list in flashes:
        f_list.sort(key=lambda item: item[0])
    for fh_list in flash_hits:
        fh_list.sort(key=lambda item: (item[0], item[1]))


def _extract_utility_and_kills(
    ev_map: dict,
    sid_get,
    n_players: int,
    rounds: list[dict],
    frames: list[list],
    frame_ticks: list[int],
    init_teams: list[int],
    freeze_ticks: list[int],
    combat: dict,
    streams: dict,
) -> dict:
    footsteps: list[list[int]] = streams["footsteps"]
    shots: list[list[list[int]]] = streams["shots"]
    flash_dur_samples = streams["flash_dur_samples"]

    if "player_footstep" in ev_map and n_players > 0:
        fs_tbl = ev_map["player_footstep"]
        fs_ticks = _to_list(fs_tbl.get("tick"))
        fs_sids = _col(fs_tbl, "user_steamid", len(fs_ticks), "")
        for ft, fsid in zip(fs_ticks, fs_sids):
            if not _is_finite_num(ft) or _is_na(fsid):
                continue
            p_idx = sid_get(fsid)
            if p_idx is None:
                p_idx = sid_get(str(fsid))
            if p_idx is not None:
                footsteps[p_idx].append(int(ft))
    for i in range(n_players):
        if footsteps[i]:
            footsteps[i] = sorted(set(footsteps[i]))

    smokes = _pair_utility_events(ev_map.get("smokegrenade_detonate"), ev_map.get("smokegrenade_expired"), freeze_ticks, 1440)
    fires = _pair_utility_events(ev_map.get("inferno_startburn"), ev_map.get("inferno_expire"), freeze_ticks, 480)

    def _team_at_tick(p_idx: int, tick: int) -> int:
        if frame_ticks:
            f_pos = max(0, min(len(frames) - 1, bisect.bisect_right(frame_ticks, tick) - 1))
            for pst in frames[f_pos][2]:
                if pst[0] == p_idx:
                    return int(pst[5])
        return init_teams[p_idx]

    nade_throws: list[list] = []
    for t_i, p_idx, nade_code in sorted(combat["raw_nade_throws"], key=lambda item: (item[0], item[1])):
        t_num = _team_at_tick(p_idx, t_i)
        if t_num in (2, 3):
            nade_throws.append([t_i, p_idx, nade_code, t_num])

    kills: list[list[int]] = [[] for _ in range(n_players)]
    kill_events_raw: list[set[tuple[int, int]]] = [set() for _ in range(n_players)]
    shot_by_tick: list[dict[int, list[int]]] = [{s[0]: s for s in s_list} for s_list in shots]
    for t_i, a_idx, v_idx in combat["enemy_hit_rows"]:
        a_team = _team_at_tick(a_idx, t_i)
        v_team = _team_at_tick(v_idx, t_i)
        if a_team not in (2, 3) or v_team not in (2, 3) or a_team == v_team:
            continue
        shot_entry = shot_by_tick[a_idx].get(t_i) or shot_by_tick[a_idx].get(t_i - 1)
        if shot_entry is not None and shot_entry[5] < 1:
            shot_entry[5] = 1

    util_damage: list[list[list]] = [[] for _ in range(n_players)]
    for t_i, u_kind, a_idx, v_idx, dh_i, killed_i in combat["raw_util_hurt_rows"]:
        a_team = _team_at_tick(a_idx, t_i)
        v_team = _team_at_tick(v_idx, t_i)
        if a_team not in (2, 3) or v_team not in (2, 3) or a_team == v_team:
            continue
        util_damage[a_idx].append([t_i, u_kind, v_idx, dh_i, killed_i])
    for ud_list in util_damage:
        ud_list.sort(key=lambda item: (item[0], item[2]))

    if "player_death" in ev_map and n_players > 0:
        pd_tbl = ev_map["player_death"]
        pd_ticks = _to_list(pd_tbl.get("tick"))
        n_pd = len(pd_ticks)
        pd_att = _col(pd_tbl, "attacker_steamid", n_pd, "")
        pd_vic = _col(pd_tbl, "user_steamid", n_pd, "")
        pd_wpns = _col(pd_tbl, "weapon", n_pd, "")
        for dt, asid, vsid, wname in zip(pd_ticks, pd_att, pd_vic, pd_wpns):
            if not _is_finite_num(dt) or _is_na(asid) or _is_na(vsid):
                continue
            a_idx = sid_get(asid)
            if a_idx is None:
                a_idx = sid_get(str(asid))
            v_idx = sid_get(vsid)
            if v_idx is None:
                v_idx = sid_get(str(vsid))
            if a_idx is None or v_idx is None or a_idx == v_idx:
                continue
            t_i = int(dt)
            a_team = _team_at_tick(a_idx, t_i)
            v_team = _team_at_tick(v_idx, t_i)
            if a_team not in (2, 3) or v_team not in (2, 3) or a_team == v_team:
                continue
            _, is_firearm_kill = get_weapon_max_speed(wname)
            if is_firearm_kill:
                shot_entry = shot_by_tick[a_idx].get(t_i) or shot_by_tick[a_idx].get(t_i - 1)
                if shot_entry is not None:
                    shot_entry[5] = 2
            if rounds and not any(
                r["start_tick"] - 320
                <= t_i
                <= (
                    max(r["end_tick"] + 192, int(r["next_round_start_tick"]) - 1)
                    if r.get("next_round_start_tick") is not None
                    else r["end_tick"] + 448
                )
                for r in rounds
            ):
                continue
            kills[a_idx].append(t_i)
            kill_events_raw[a_idx].add((t_i, v_idx))
        for i in range(n_players):
            if kills[i]:
                kills[i] = sorted(set(kills[i]))
    kill_events: list[list[list[int]]] = [
        [[t_i, v_idx] for t_i, v_idx in sorted(evs)]
        for evs in kill_events_raw
    ]

    flashes: list[list[list]] = [[] for _ in range(n_players)]
    flash_hits: list[list[list]] = [[] for _ in range(n_players)]
    flash_groups: dict[tuple[int, int, int], tuple[set[int], float]] = {}
    if combat["has_player_blind_ev"] and n_players > 0:
        pb_tbl = ev_map["player_blind"]
        pb_ticks = _to_list(pb_tbl.get("tick"))
        n_pb = len(pb_ticks)
        pb_att = _col(pb_tbl, "attacker_steamid", n_pb, "")
        pb_vic = _col(pb_tbl, "user_steamid", n_pb, "")
        pb_dur = _col(pb_tbl, "blind_duration", n_pb, 0.0)
        pb_eid = _col(pb_tbl, "entityid", n_pb, 0)
        for bt, asid, vsid, bdur, beid in zip(pb_ticks, pb_att, pb_vic, pb_dur, pb_eid):
            if not _is_finite_num(bt) or _is_na(asid) or _is_na(vsid) or not _is_finite_num(bdur):
                continue
            dur_f = float(bdur)
            if dur_f < 0.5:
                continue
            a_idx = sid_get(asid)
            if a_idx is None:
                a_idx = sid_get(str(asid))
            v_idx = sid_get(vsid)
            if v_idx is None:
                v_idx = sid_get(str(vsid))
            if a_idx is None or v_idx is None or a_idx == v_idx:
                continue
            t_i = int(bt)
            a_team = _team_at_tick(a_idx, t_i)
            v_team = _team_at_tick(v_idx, t_i)
            if a_team not in (2, 3) or v_team not in (2, 3) or a_team == v_team:
                continue
            eid_i = int(beid) if _is_finite_num(beid) else 0
            _record_flash_hit(flash_hits, flash_groups, t_i, a_idx, v_idx, eid_i, dur_f)
    elif combat["fd_by_tick"] and n_players > 0:
        for ft, dets in sorted(combat["fd_by_tick"].items()):
            for v_idx in range(n_players):
                cur = flash_dur_samples.get((ft, v_idx))
                if cur is None:
                    continue
                d_cur, al_cur, vx, vy, _ = cur
                if not al_cur or d_cur < 0.5:
                    continue
                prev = flash_dur_samples.get((ft - 1, v_idx))
                d_prev = prev[0] if prev is not None else 0.0
                if abs(d_cur - d_prev) <= 1e-4:
                    continue
                v_team = _team_at_tick(v_idx, ft)
                if v_team not in (2, 3):
                    continue
                best = None
                for a_idx, eid_i, fx, fy, _ in dets:
                    if a_idx == v_idx:
                        continue
                    a_team = _team_at_tick(a_idx, ft)
                    is_enemy = a_team in (2, 3) and a_team != v_team
                    dist = math.hypot(vx - fx, vy - fy)
                    score = (0 if is_enemy else 1, dist)
                    if best is None or score < best[0]:
                        best = (score, a_idx, eid_i, a_team)
                if best is None or best[3] not in (2, 3) or best[3] == v_team:
                    continue
                _, a_idx, eid_i, _ = best
                _record_flash_hit(flash_hits, flash_groups, ft, a_idx, v_idx, eid_i, d_cur)

    if flash_groups:
        _finalize_flash_groups(flash_groups, flashes, flash_hits)

    return {
        "smokes": smokes,
        "fires": fires,
        "nade_throws": nade_throws,
        "util_damage": util_damage,
        "kills": kills,
        "kill_events": kill_events,
        "flashes": flashes,
        "flash_hits": flash_hits,
    }


def _extract_voice_intervals(parser: DemoParser, sid_get, n_players: int) -> tuple[list[list[list[int]]], bool]:
    voice_intervals: list[list[list[int]]] = [[] for _ in range(n_players)]
    if n_players > 0:
        try:
            raw_voice = parser.parse_voice() or []
        except Exception:
            raw_voice = []
        ticks_by_player: list[list[int]] = [[] for _ in range(n_players)]
        for item in raw_voice:
            if not isinstance(item, dict):
                continue
            v_sid = item.get("steamid")
            v_tick = item.get("tick")
            if _is_na(v_sid) or not _is_finite_num(v_tick):
                continue
            p_idx = sid_get(v_sid)
            if p_idx is None:
                p_idx = sid_get(str(v_sid))
            if p_idx is not None:
                ticks_by_player[p_idx].append(int(v_tick))
        for p_idx, tks in enumerate(ticks_by_player):
            if not tks:
                continue
            tks.sort()
            ivs: list[list[int]] = []
            s_t = e_t = tks[0]
            for tk in tks[1:]:
                if tk <= e_t + VOICE_MERGE_GAP_TICKS:
                    if tk > e_t:
                        e_t = tk
                else:
                    ivs.append([s_t, e_t])
                    s_t = e_t = tk
            ivs.append([s_t, e_t])
            voice_intervals[p_idx] = ivs
    return (voice_intervals, any(bool(ivs) for ivs in voice_intervals))


def _parse_demo_uncached(
    dem_path: Path,
    out_json: Path,
    c4_proc: subprocess.Popen | None,
    *,
    tick_step: int,
    progress_cb: Callable[[int], None] | None,
    last_pct: list[int],
    async_cache: bool,
    cancel_event: threading.Event | None = None,
) -> tuple[dict, Path]:
    _check_cancelled(cancel_event)
    parser = DemoParser(str(dem_path))
    header = parser.parse_header()
    map_name = header.get("map_name", "de_cache")
    overview = extract_map_overview(map_name)
    _report_progress(progress_cb, 16, last_pct)
    _check_cancelled(cancel_event)

    ev_map = dict(parser.parse_events(_DEMO_EVENT_NAMES))
    _report_progress(progress_cb, 25, last_pct)
    _check_cancelled(cancel_event)

    rounds, bomb_events, freeze_ticks, round_start_exclude, max_end_tick = _extract_rounds_and_bombs(ev_map)
    _report_progress(progress_cb, 30, last_pct)
    _check_cancelled(cancel_event)

    wanted_ticks_tbl = parser.parse_ticks(_DEMO_TICK_PROPS)
    _report_progress(progress_cb, 45, last_pct)
    _check_cancelled(cancel_event)

    ticks_col = _to_list(wanted_ticks_tbl.get("tick"))
    monotonic, sampled_indices, tick_slices, score_row_idxs = _sample_tick_rows(ticks_col, max_end_tick, tick_step)

    pa_score_idx = pa.array(score_row_idxs, type=pa.int32()) if score_row_idxs else None
    match_info = _extract_match_info_from_rows(
        [ticks_col[i] for i in score_row_idxs],
        _take_list(wanted_ticks_tbl.get("team_num"), score_row_idxs, pa_score_idx),
        _take_list(wanted_ticks_tbl.get("team_clan_name"), score_row_idxs, pa_score_idx),
        _take_list(wanted_ticks_tbl.get("team_rounds_total"), score_row_idxs, pa_score_idx),
    )

    identity_take = monotonic and max(1, int(tick_step)) == 1 and len(sampled_indices) == len(ticks_col)
    players, sid_to_idx, init_teams, frames = _extract_players_and_frames(
        wanted_ticks_tbl,
        sampled_indices,
        tick_slices,
        progress_cb,
        last_pct,
        identity_take=identity_take,
    )
    _check_cancelled(cancel_event)
    n_players = len(players)
    sid_get = sid_to_idx.get

    combat = _extract_pre_tick_combat_events(ev_map, sid_get, n_players)
    streams = _extract_tick_streams(
        wanted_ticks_tbl, ticks_col, monotonic, sid_get, n_players, round_start_exclude, combat
    )
    _check_cancelled(cancel_event)
    frame_ticks = [f[0] for f in frames]
    util_kills = _extract_utility_and_kills(
        ev_map, sid_get, n_players, rounds, frames, frame_ticks, init_teams, freeze_ticks, combat, streams
    )
    _report_progress(progress_cb, 97, last_pct)
    _check_cancelled(cancel_event)

    voice_intervals, has_voice = _extract_voice_intervals(parser, sid_get, n_players)
    c4_timeline = _collect_c4_timeline(c4_proc, sid_to_idx, cancel_event=cancel_event)
    round_facts = build_round_facts(rounds, frames, frame_ticks, bomb_events, tickrate=64.0)

    default_pov_idx = players[0]["idx"] if players else 0
    payload = {
        "demo": dem_path.name,
        "tickrate": 64,
        "overview": overview,
        "match_info": match_info,
        "players": players,
        "default_pov_idx": default_pov_idx,
        "rounds": rounds,
        "round_facts": round_facts,
        "bomb_events": bomb_events,
        "c4_timeline": c4_timeline,
        "frames": frames,
        "keystrokes": streams["keystrokes"],
        "has_keystrokes": streams["has_keystrokes"],
        "shots": streams["shots"],
        "bullet_hits": streams["bullet_hits"],
        "footsteps": streams["footsteps"],
        "smokes": util_kills["smokes"],
        "fires": util_kills["fires"],
        "flashes": util_kills["flashes"],
        "flash_hits": util_kills["flash_hits"],
        "util_damage": util_kills["util_damage"],
        "nade_throws": util_kills["nade_throws"],
        "kills": util_kills["kills"],
        "kill_events": util_kills["kill_events"],
        "voice_intervals": voice_intervals,
        "has_voice": has_voice,
        "places": streams["places"],
        "player_places": streams["player_places"],
    }

    _check_cancelled(cancel_event)
    if async_cache:
        threading.Thread(
            target=_write_cache_atomic,
            args=(out_json, payload),
            kwargs={"protect": (dem_path,)},
            daemon=True,
        ).start()
    else:
        _write_cache_atomic(out_json, payload, protect=(dem_path,), raise_on_error=True)
    _report_progress(progress_cb, 100, last_pct)
    return payload, out_json


def parse_demo_to_json(
    dem_input: Path,
    out_json: Path | None = None,
    tick_step: int = 1,
    progress_cb: Callable[[int], None] | None = None,
) -> Path:
    _, cached_path = parse_demo(
        dem_input,
        out_json=out_json,
        tick_step=tick_step,
        progress_cb=progress_cb,
        async_cache=False,
    )
    return cached_path


if __name__ == "__main__":
    maps = extract_all_active_maps()
    print(f"Extracted {len(maps)} maps into {MAPS_DIR}: {maps}")
    if len(sys.argv) > 1:
        dem = Path(sys.argv[1])
        out = parse_demo_to_json(dem)
        print(f"Cached demo JSON -> {out} ({out.stat().st_size / 1024 / 1024:.2f} MB)")
