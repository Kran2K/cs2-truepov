from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProxyStyle,
    QPushButton,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from tools.demo_extractor import (
    find_cs2_dir,
    find_steam_exe,
    get_app_dir,
    parse_demo,
    resolve_demo_file,
)
from tools.web_overlay_server import WEB_OVERLAY_URL, start_web_overlay_server
from truepov_overlay import (
    DEFAULT_HUD_LAYOUT_CFG,
    DEFAULT_OVERLAY_CFG,
    GSI_PORT,
    NETCON_PORT,
    EventBroadcaster,
    NetconWorker,
    SyncState,
    TruePovOverlay,
    atomic_write_text,
    configure_runtime_stability,
    find_cs2_client_rect,
    load_overlay_assets,
    load_overlay_cfg_file,
    load_preview_overlay_assets,
    normalize_overlay_cfg,
    save_overlay_cfg_file,
    start_gsi_server,
    validate_overlay_cfg_updates,
)

APP_DIR = get_app_dir()
MAPS_DIR = APP_DIR / "maps"
LAUNCHER_CFG_PATH = APP_DIR / "launcher_config.json"
PRESETS_PATH = APP_DIR / "presets.json"
API_TOKEN_PATH = APP_DIR / "api_token"
API_INFO_PATH = APP_DIR / "api_info.json"
GITHUB_LATEST_RELEASE_URL = "https://api.github.com/repos/Kran2K/cs2-truepov/releases/latest"
UPDATE_DOWNLOAD_URL = "https://truepov.app/"
_VERSION_RE = re.compile(r"^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-.](.+))?$")
_PRESET_NAME_RE = re.compile(r"^[A-Za-z0-9 _.-]{1,64}$")
_DEMO_SUFFIXES = (".dem", ".dem.zst", ".zip")
_resolve_lock = threading.Lock()
_GSI_STALE_SEC = 5.0
_STATUS_COLOR = "#7c8490"
_WARN_COLOR = "#e5a95c"
_ERROR_COLOR = "#d87070"
_CS2_RUNNING_WITHOUT_TRUEPOV_MSG = "CS2 is running without TruePOV. Close it first."
_NETCON_DISCONNECTED_MSG = "CS2 netcon is not connected"
_NO_DEMO_MSG = "No demo loaded"
_NO_OVERLAY_MSG = "Overlay not initialized"
_REMOTE_LOCK_SETTING_KEYS = (
    "player_lock_delay",
    "player_lock_round_lead",
    "player_lock_save_skip",
    "player_lock_enemy_save_skip",
    "halftime_skip",
)
_REMOTE_LOCK_SETTING_ALIASES = (
    ("death_delay", "player_lock_delay"),
    ("round_lead", "player_lock_round_lead"),
    ("save_skip", "player_lock_save_skip"),
    ("enemy_save_skip", "player_lock_enemy_save_skip"),
)
_REMOTE_VOICE_SETTING_KEYS = (
    ("mode", "voice_mode"),
    ("hud_enabled", "voice_hud_enabled"),
    ("enemy_reaction", "voice_enemy_reaction"),
    ("enemy_reaction_sec", "voice_enemy_reaction_sec"),
)


def _api_error(status: int, message: str) -> tuple[int, dict]:
    return (status, {"ok": False, "error": message})


def _api_validation_error(errors: list[str]) -> tuple[int, dict]:
    return (400, {"ok": False, "error": "; ".join(errors), "errors": errors})


def _as_str_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x) for x in value]
    return [str(value)]


def _is_demo_filename(name: str) -> bool:
    return name.lower().endswith(_DEMO_SUFFIXES)


def _validate_preset_name(raw) -> str | None:
    name = str(raw or "").strip()
    if not name or not _PRESET_NAME_RE.match(name) or name in (".", ".."):
        return None
    return name


def _load_presets() -> dict[str, dict]:
    if not PRESETS_PATH.is_file():
        return {}
    try:
        raw = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def _save_presets(presets: dict[str, dict]) -> None:
    atomic_write_text(PRESETS_PATH, json.dumps(presets, indent=2, ensure_ascii=False))


def _resolve_demo_player(data: dict, query: str) -> dict | None:
    q = str(query or "").strip()
    players = data.get("players", [])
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


def _tick_to_round_num(rounds: list[dict], tick: int) -> int | None:
    for ri, r in enumerate(rounds):
        start_t = int(r.get("start_tick", 0)) - 320
        end_t = int(r.get("end_tick", 0)) + 192
        nrs = r.get("next_round_start_tick")
        upper = max(end_t, int(nrs) - 1) if nrs is not None else end_t
        if start_t <= tick <= upper:
            return ri + 1
    return None


def _split_launch_args(raw: str) -> list[str]:
    text = raw.strip()
    if not text:
        return []
    try:
        tokens = shlex.split(text, posix=False)
    except ValueError:
        tokens = text.split()
    cleaned: list[str] = []
    for tok in tokens:
        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'"):
            tok = tok[1:-1]
        if tok:
            cleaned.append(tok)
    return cleaned


def get_app_version_fast() -> str | None:
    """Return embedded release tag without spawning git."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "version.txt")
    candidates.append(APP_DIR / "_internal" / "version.txt")
    candidates.append(APP_DIR / "version.txt")
    for p in candidates:
        try:
            if p.is_file():
                txt = p.read_text(encoding="utf-8").strip()
                if txt:
                    return txt
        except OSError:
            pass
    return None


def get_app_version() -> str | None:
    """Return embedded release tag or git tag when running from source."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "version.txt")
    candidates.append(APP_DIR / "_internal" / "version.txt")
    candidates.append(APP_DIR / "version.txt")
    for p in candidates:
        try:
            if p.is_file():
                txt = p.read_text(encoding="utf-8").strip()
                if txt:
                    return txt
        except OSError:
            pass

    if not getattr(sys, "frozen", False):
        try:
            res = subprocess.run(
                ["git", "describe", "--tags", "--abbrev=0"],
                cwd=str(APP_DIR),
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            pass
    return None


def _parse_version(ver: str | None) -> tuple[tuple[int, int, int], int, tuple] | None:
    if not ver:
        return None
    m = _VERSION_RE.match(ver.strip())
    if not m:
        return None
    major = int(m.group(1))
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    pre_raw = m.group(4)
    if pre_raw is None:
        is_stable = 1
        pre_key: tuple = ()
    else:
        is_stable = 0
        pre_key = tuple(
            (0, int(part)) if part.isdigit() else (1, part.lower())
            for part in re.split(r"[.-]", pre_raw)
            if part
        )
    return ((major, minor, patch), is_stable, pre_key)


def _is_newer_version(current: str | None, latest: str | None) -> bool:
    parsed_cur = _parse_version(current)
    parsed_lat = _parse_version(latest)
    if parsed_cur is None or parsed_lat is None:
        return False
    return parsed_lat > parsed_cur


def _fetch_latest_release_tag(current_version: str | None, timeout: float = 4.0) -> str | None:
    try:
        req = urllib.request.Request(
            GITHUB_LATEST_RELEASE_URL,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"cs2-truepov/{current_version or 'dev'}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, dict):
            return None
        if data.get("draft") or data.get("prerelease"):
            return None
        tag = str(data.get("tag_name") or "").strip()
        return tag or None
    except Exception:
        return None


def _find_icon_path() -> Path | None:
    roots = [APP_DIR]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    for root in roots:
        for name in ("icon.ico", "icon.png"):
            p = root / name
            if p.exists():
                return p
    return None


def _load_app_icon() -> QIcon:
    icon_path = _find_icon_path()
    if icon_path is None:
        return QIcon()
    if icon_path.suffix.lower() == ".ico":
        return QIcon(str(icon_path))
    pm = QPixmap(str(icon_path))
    if pm.isNull():
        return QIcon()
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64):
        if pm.width() == size and pm.height() == size:
            icon.addPixmap(pm)
        else:
            icon.addPixmap(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return icon


def _set_windows_app_id():
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("cs2.truepov")
        except Exception:
            pass


GSI_CFG_CONTENT = """"CS2 TruePOV Radar Integration"
{
    "uri" "http://127.0.0.1:8766"
    "timeout" "5.0"
    "buffer" "0.0"
    "throttle" "0.01"
    "heartbeat" "10.0"
    "data"
    {
        "provider"                  "1"
        "map"                       "1"
        "round"                     "1"
        "player_id"                 "1"
        "player_state"              "1"
        "player_weapons"            "1"
        "allplayers_id"             "1"
        "allplayers_state"          "1"
        "allplayers_position"       "1"
        "allplayers_weapons"        "1"
        "bomb"                      "1"
        "phase_countdowns"          "1"
    }
}
"""
_GSI_REQUIRED_MARKERS = (
    '"throttle" "0.01"',
    '"bomb"',
    '"allplayers_weapons"',
    '"player_weapons"',
    '"phase_countdowns"',
)

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_kernel32.Process32FirstW.restype = wintypes.BOOL
_kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_kernel32.Process32NextW.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL


def _is_cs2_running() -> bool:
    snap = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return False
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not _kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            return False
        while True:
            if entry.szExeFile.lower() == "cs2.exe":
                return True
            if not _kernel32.Process32NextW(snap, ctypes.byref(entry)):
                break
        return False
    finally:
        _kernel32.CloseHandle(snap)


_cs2_running_cache_lock = threading.Lock()
_cs2_running_cache_val = False
_cs2_running_cache_ts = 0.0


def _is_cs2_running_cached(ttl: float = 1.0) -> bool:
    global _cs2_running_cache_val, _cs2_running_cache_ts
    now = time.monotonic()
    with _cs2_running_cache_lock:
        if now - _cs2_running_cache_ts < ttl:
            return _cs2_running_cache_val
    running = _is_cs2_running()
    with _cs2_running_cache_lock:
        _cs2_running_cache_val = running
        _cs2_running_cache_ts = now
    return running


def ensure_gsi_installed(cs2_dir: Path | None = None):
    target_dir = cs2_dir or find_cs2_dir()
    if target_dir is None:
        return
    gsi_path = target_dir / "game" / "csgo" / "cfg" / "gamestate_integration_truepov.cfg"
    if gsi_path.parent.exists():
        txt = gsi_path.read_text(encoding="utf-8", errors="ignore") if gsi_path.exists() else ""
        if any(marker not in txt for marker in _GSI_REQUIRED_MARKERS):
            gsi_path.write_text(GSI_CFG_CONTENT, encoding="utf-8")


def stage_demo_for_cs2(raw_dem: Path, cs2_dir: Path) -> str:
    replays_dir = cs2_dir / "game" / "csgo" / "replays"
    replays_dir.mkdir(parents=True, exist_ok=True)
    candidates = ("truepov_active.dem", "truepov_active_2.dem", "truepov_active_3.dem")
    src_resolved = raw_dem.resolve()
    src_stat = raw_dem.stat()
    for name in candidates:
        dst = replays_dir / name
        if not dst.exists():
            continue
        try:
            if dst.resolve() == src_resolved:
                return f"replays/{name}"
            dst_stat = dst.stat()
            if dst_stat.st_size == src_stat.st_size and dst_stat.st_mtime_ns == src_stat.st_mtime_ns:
                return f"replays/{name}"
        except OSError:
            continue

    last_perm_err: PermissionError | None = None
    for name in candidates:
        dst = replays_dir / name
        try:
            shutil.copy2(raw_dem, dst)
            return f"replays/{name}"
        except PermissionError as e:
            last_perm_err = e
            continue
    if last_perm_err is not None:
        raise last_perm_err
    return f"replays/{candidates[0]}"


class _FastTooltipStyle(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.SH_ToolTip_WakeUpDelay:
            return 100
        return super().styleHint(hint, option, widget, returnData)


_DROP_BANNER_IDLE_TITLE = "Drop .dem / .dem.zst / .zip here"


def _banner_font(pixel_size: int, weight: QFont.Weight | None = None) -> QFont:
    font = QFont("Segoe UI")
    font.setPixelSize(pixel_size)
    if weight is not None:
        font.setWeight(weight)
    return font


class DemoDropBanner(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(96)
        self._title = _DROP_BANNER_IDLE_TITLE
        self._subtitle = ""
        self._match_line = ""
        self._bg_pixmap: QPixmap | None = None
        self._drag_active = False
        self._parsing = False
        self._progress = 0
        self._is_error = False
        self._raw_error = ""
        self._copied_error = False
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.setInterval(1500)
        self._copy_reset_timer.timeout.connect(self._clear_copied_hint)

    def _clear_copied_hint(self):
        if self._copied_error:
            self._copied_error = False
            self.update()

    def set_drag_active(self, active: bool):
        if self._drag_active != active:
            self._drag_active = active
            self.update()

    def set_parsing(self, filename: str, pct: int = 0):
        self._title = filename
        self._subtitle = ""
        self._match_line = ""
        self._bg_pixmap = None
        self._parsing = True
        self._is_error = False
        self._raw_error = ""
        self._copied_error = False
        self._progress = max(0, min(100, int(pct)))
        self.unsetCursor()
        self.setToolTip(filename)
        self.update()

    def set_progress(self, pct: int):
        clamped = max(0, min(100, int(pct)))
        if self._parsing and clamped != self._progress:
            self._progress = clamped
            self.update()

    def set_state(
        self,
        title: str,
        subtitle: str = "",
        bg_path: Path | None = None,
        match_line: str = "",
        is_error: bool = False,
    ):
        self._parsing = False
        self._progress = 0
        self._is_error = bool(is_error)
        self._raw_error = title if self._is_error else ""
        self._copied_error = False
        self._title = title
        self._subtitle = subtitle
        self._match_line = match_line
        if bg_path is not None and bg_path.exists():
            pm = QPixmap(str(bg_path))
            self._bg_pixmap = pm if not pm.isNull() else None
        else:
            self._bg_pixmap = None
        if self._is_error:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(f"{title}\n(Click to copy)")
        else:
            self.unsetCursor()
            tip_parts = [p for p in (title if title != _DROP_BANNER_IDLE_TITLE else "", match_line, subtitle) if p]
            self.setToolTip("\n".join(tip_parts))
        self.update()

    def mousePressEvent(self, event):
        if self._is_error and event.button() == Qt.LeftButton and self._raw_error:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(self._raw_error)
            self._copied_error = True
            self._copy_reset_timer.start()
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = float(self.width()), float(self.height())
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 6.0, 6.0)
        painter.setClipPath(clip)

        if self._bg_pixmap is not None and not self._bg_pixmap.isNull():
            pw, ph = float(self._bg_pixmap.width()), float(self._bg_pixmap.height())
            scale = max(w / max(1.0, pw), h / max(1.0, ph))
            sw, sh = w / scale, h / scale
            sx, sy = (pw - sw) * 0.5, (ph - sh) * 0.5
            painter.drawPixmap(QRectF(0.0, 0.0, w, h), self._bg_pixmap, QRectF(sx, sy, sw, sh))

            grad = QLinearGradient(0.0, 0.0, 0.0, h)
            grad.setColorAt(0.0, QColor(10, 12, 16, 165))
            grad.setColorAt(1.0, QColor(10, 12, 16, 210))
            painter.fillRect(QRectF(0.0, 0.0, w, h), grad)
        else:
            painter.fillRect(QRectF(0.0, 0.0, w, h), QColor("#1a1d22"))
            if self._parsing and self._progress > 0:
                fill_w = w * (self._progress / 100.0)
                painter.fillRect(QRectF(0.0, 0.0, fill_w, h), QColor(51, 93, 138, 65))
                painter.fillRect(QRectF(0.0, h - 2.0, fill_w, 2.0), QColor(72, 123, 176, 210))

        painter.setClipping(False)
        if self._is_error:
            border_col = QColor("#8a3a42")
        elif self._drag_active:
            border_col = QColor("#487bb0")
        else:
            border_col = QColor("#2e333c")
        painter.setPen(QPen(border_col, 1.5 if (self._drag_active or self._is_error) else 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, 6.0, 6.0)

        text_w = max(40, int(w - 28))
        mid = h * 0.5

        def draw_line(font: QFont, color: str, y: float, line_h: float, text: str, elide: bool = False, elide_mode=Qt.ElideMiddle):
            painter.setFont(font)
            painter.setPen(QColor(color))
            if elide:
                text = QFontMetrics(font).elidedText(text, elide_mode, text_w)
            painter.drawText(QRectF(14.0, y, float(text_w), line_h), Qt.AlignCenter, text)

        if self._is_error:
            err_font = _banner_font(11, QFont.DemiBold)
            painter.setFont(err_font)
            painter.setPen(QColor("#e88484"))
            painter.drawText(
                QRectF(14.0, 12.0, float(text_w), h - 38.0),
                Qt.AlignCenter | Qt.TextWordWrap,
                self._title,
            )
            hint = "Copied error to clipboard" if self._copied_error else "Click to copy error"
            draw_line(_banner_font(10), "#b88a8e", h - 24.0, 16.0, hint)
            return

        if self._parsing:
            draw_line(_banner_font(13, QFont.DemiBold), "#f0f4f8", mid - 22.0, 22.0, self._title, elide=True)
            draw_line(_banner_font(11), "#b8c6d8", mid + 2.0, 20.0, f"Parsing... {self._progress}%")
            return

        if self._match_line:
            draw_line(_banner_font(11), "#9aa4b2", mid - 30.0, 18.0, self._title, elide=True)
            draw_line(_banner_font(14, QFont.DemiBold), "#f4f7fb", mid - 10.0, 22.0, self._match_line, elide=True)
            draw_line(_banner_font(11), "#b8c6d8", mid + 14.0, 18.0, self._subtitle, elide=True, elide_mode=Qt.ElideRight)
            return

        if self._subtitle:
            draw_line(_banner_font(13, QFont.DemiBold), "#f0f4f8", mid - 22.0, 22.0, self._title, elide=True)
            draw_line(_banner_font(11), "#b8c2d0", mid + 2.0, 20.0, self._subtitle, elide=True, elide_mode=Qt.ElideRight)
        elif self._title == _DROP_BANNER_IDLE_TITLE:
            draw_line(_banner_font(12), "#9aa2ae", 0.0, h, self._title, elide=True)
        else:
            draw_line(_banner_font(12, QFont.DemiBold), "#f0f4f8", 0.0, h, self._title, elide=True)


class LauncherWindow(QWidget):
    demo_parsed = Signal(int, object, str, str)
    parse_progress = Signal(int, int)
    parse_error = Signal(int, str)
    watch_finished = Signal(int, bool, str)
    version_loaded = Signal(str)
    remote_control = Signal(dict)
    update_available = Signal(str)
    _api_request = Signal(object)

    def __init__(
        self,
        initial_demo: Path | None = None,
        *,
        auto_watch: bool = False,
        lock_player: str | None = None,
        start_minimized: bool = False,
        initial_preset: str | None = None,
    ):
        super().__init__()
        self._closing = False
        self._cleaned_up = False
        self._app_version = get_app_version_fast()
        app = QApplication.instance()
        if app is not None and not isinstance(app.style(), _FastTooltipStyle):
            app.setStyle(_FastTooltipStyle(app.style()))

        self.setAcceptDrops(True)
        self.setWindowTitle("TruePOV")
        icon = app.windowIcon() if app is not None and not app.windowIcon().isNull() else _load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setMinimumWidth(420)
        self.setStyleSheet(
            """
            QWidget { background: #15171a; color: #dcdfe4; font-family: "Segoe UI", sans-serif; font-size: 12px; }
            QPushButton {
                background: #335d8a; border: 1px solid #487bb0; border-radius: 4px;
                padding: 6px 12px; font-weight: 600; color: #f0f4f8;
            }
            QPushButton:hover { background: #3d6da1; }
            QPushButton:pressed { background: #284a6e; }
            QPushButton:focus { border-color: #8cc4ff; }
            QPushButton:disabled { background: #1f2a36; border-color: #293644; color: #5f6c7a; }
            QPushButton.sec { background: #1f2329; border: 1px solid #303640; color: #dcdfe4; font-weight: normal; }
            QPushButton.sec:hover { background: #282d35; border-color: #487bb0; }
            QPushButton.sec:pressed { background: #171a1f; }
            QPushButton.sec:focus { border-color: #8cc4ff; }
            QPushButton.sec[active="true"] { background: #263d57; border-color: #487bb0; color: #f0f4f8; }
            QPushButton.sec:disabled { background: #1a1d22; color: #5b626e; border-color: #262a31; }
            QLineEdit { background: #1a1d22; border: 1px solid #2e333c; border-radius: 4px; padding: 4px 8px; }
            QLineEdit:focus { border-color: #487bb0; }
            QFrame#updateBanner { background: #1b2a3a; border: 1px solid #35587c; border-radius: 5px; }
            QFrame#updateBanner QLabel { background: transparent; border: none; color: #dbe8f5; font-size: 11px; font-weight: 600; }
            QPushButton#updateDownloadBtn {
                background: #335d8a; border: 1px solid #487bb0; border-radius: 4px;
                padding: 3px 10px; font-size: 11px; font-weight: 600; color: #f0f4f8;
            }
            QPushButton#updateDownloadBtn:hover { background: #3d6da1; }
            QPushButton#updateDownloadBtn:pressed { background: #284a6e; }
            QPushButton#updateDownloadBtn:focus { border-color: #8cc4ff; }
            QPushButton#updateDismissBtn {
                background: transparent; border: none; color: #8fa6bf;
                padding: 0px 4px; font-size: 13px; font-weight: 600;
            }
            QPushButton#updateDismissBtn:hover { color: #e2ecf6; }
            QPushButton#updateDismissBtn:pressed { color: #ffffff; }
            QPushButton#updateDismissBtn:focus { color: #ffffff; border: 1px solid #487bb0; border-radius: 3px; }
            """
        )

        self.cfg = {"insecure": True, "extra_args": "", "last_demo_dir": ""}
        self._allow_raw_netcon = False
        self._allow_extra_args = False
        if LAUNCHER_CFG_PATH.exists():
            try:
                loaded = json.loads(LAUNCHER_CFG_PATH.read_text(encoding="utf-8"))
                self.cfg["insecure"] = bool(loaded.get("insecure", True))
                self.cfg["extra_args"] = str(loaded.get("extra_args", ""))
                self.cfg["last_demo_dir"] = str(loaded.get("last_demo_dir", ""))
                self._allow_raw_netcon = bool(loaded.get("allow_raw_netcon", False))
                self._allow_extra_args = bool(loaded.get("allow_extra_args", False))
            except Exception:
                pass

        self._api_token = secrets.token_urlsafe(32)
        try:
            atomic_write_text(API_TOKEN_PATH, self._api_token)
        except OSError:
            pass

        self.sync_state = SyncState()
        self.event_bus = EventBroadcaster()
        self._event_prev: dict[str, object] = {}
        self.remote_control.connect(self._on_remote_control)
        self._api_request.connect(self._on_api_request, Qt.QueuedConnection)
        startup_warning: str | None = None
        try:
            self.gsi_server = start_gsi_server(
                self.sync_state,
                control_callback=self.remote_control.emit,
                api_handler=self._handle_http_api,
                api_token=self._api_token,
                event_broadcaster=self.event_bus,
            )
        except OSError:
            self.gsi_server = None
            startup_warning = f"Port {GSI_PORT} in use — GSI disabled"
        self.web_overlay_server = start_web_overlay_server()
        self._write_api_info()
        self.netcon = NetconWorker(self.sync_state, auto_cvars=True)
        self.netcon.start()
        self.overlay: TruePovOverlay | None = None
        self._load_gen = 0
        self._overlay_loaded_gen: int | None = None
        self._ready_assets: tuple[dict, QPixmap, QPixmap | None] | None = None
        self._ready_raw_dem: Path | None = None
        self._ready_input_path: Path | None = None
        self._ready_cache_json: Path | None = None
        self._last_parse_error: str | None = None
        self._pending_remote_watch: dict | None = None
        self._pending_remote_lock: str | None = None
        self._ever_watched_current_demo: bool = False
        self._watch_state = "idle"
        self._watch_in_progress = False
        self._watch_gen = 0
        self._launch_started_ts = 0.0
        self._demo_not_yet_watched = False
        self._last_status_pair: tuple[str, str] | None = None
        self._status_full_text = "Ready"
        self._last_calib_active: bool | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(8)

        self.update_banner = QFrame(self)
        self.update_banner.setObjectName("updateBanner")
        banner_row = QHBoxLayout(self.update_banner)
        banner_row.setContentsMargins(10, 5, 6, 5)
        banner_row.setSpacing(8)
        self.update_lbl = QLabel("")
        banner_row.addWidget(self.update_lbl)
        banner_row.addStretch(1)
        dl_btn = QPushButton("Download")
        dl_btn.setObjectName("updateDownloadBtn")
        dl_btn.setAutoDefault(True)
        dl_btn.setCursor(Qt.PointingHandCursor)
        dl_btn.setToolTip("Open truepov.app")
        dl_btn.clicked.connect(lambda: webbrowser.open(UPDATE_DOWNLOAD_URL))
        banner_row.addWidget(dl_btn)
        dismiss_btn = QPushButton("×")
        dismiss_btn.setObjectName("updateDismissBtn")
        dismiss_btn.setAutoDefault(True)
        dismiss_btn.setFixedSize(20, 20)
        dismiss_btn.setCursor(Qt.PointingHandCursor)
        dismiss_btn.setToolTip("Dismiss")
        dismiss_btn.clicked.connect(self._dismiss_update_banner)
        banner_row.addWidget(dismiss_btn)
        self.update_banner.setVisible(False)
        root.addWidget(self.update_banner)

        self.drop_banner = DemoDropBanner(self)
        root.addWidget(self.drop_banner)

        btn_row = QHBoxLayout()
        pick_btn = QPushButton("Open...")
        pick_btn.setProperty("class", "sec")
        pick_btn.setAutoDefault(True)
        pick_btn.setCursor(Qt.PointingHandCursor)
        pick_btn.clicked.connect(self._pick_file)
        btn_row.addWidget(pick_btn)

        self.watch_btn = QPushButton("Watch")
        self.watch_btn.setAutoDefault(True)
        self.watch_btn.setCursor(Qt.PointingHandCursor)
        self.watch_btn.setEnabled(False)
        self.watch_btn.clicked.connect(self._on_watch_clicked)
        btn_row.addWidget(self.watch_btn)

        self.calib_btn = QPushButton("Settings")
        self.calib_btn.setProperty("class", "sec")
        self.calib_btn.setAutoDefault(True)
        self.calib_btn.setCursor(Qt.PointingHandCursor)
        self.calib_btn.setToolTip("Open overlay settings & calibration")
        self.calib_btn.setEnabled(True)
        self.calib_btn.clicked.connect(self._toggle_overlay_calib)
        btn_row.addWidget(self.calib_btn)
        root.addLayout(btn_row)

        opt_row = QHBoxLayout()
        self.chk_insecure = QCheckBox("-insecure")
        self.chk_insecure.setChecked(bool(self.cfg["insecure"]))
        self.chk_insecure.setToolTip(
            "Applies when launching CS2 (ignored when switching demos in running CS2). Keep enabled for safety."
        )
        self.chk_insecure.toggled.connect(lambda v: self._save_launcher_cfg("insecure", bool(v)))
        opt_row.addWidget(self.chk_insecure)

        lbl_args = QLabel("Args:")
        opt_row.addWidget(lbl_args)
        self.args_edit = QLineEdit(self.cfg["extra_args"])
        self.args_edit.setAcceptDrops(False)
        self.args_edit.setPlaceholderText("e.g. -novid +exec autoexec")
        self.args_edit.setToolTip(
            "Extra CS2 launch arguments (applied when launching CS2; ignored when switching demos in running CS2)."
        )
        lbl_args.setBuddy(self.args_edit)
        self.args_edit.editingFinished.connect(
            lambda: self._save_launcher_cfg("extra_args", self.args_edit.text().strip())
        )
        opt_row.addWidget(self.args_edit, 1)
        root.addLayout(opt_row)

        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 0, 0, 0)
        footer_row.setSpacing(8)
        self.version_lbl = QLabel(self._app_version or "dev")
        self.version_lbl.setStyleSheet("color: #5f6773; font-size: 11px;")
        footer_row.addWidget(self.version_lbl)
        self.status_lbl = QLabel("Ready")
        self.status_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status_lbl.setStyleSheet("color: #7c8490; font-size: 11px;")
        footer_row.addWidget(self.status_lbl, 1)
        root.addLayout(footer_row)

        self.demo_parsed.connect(self._on_demo_ready)
        self.parse_progress.connect(self._on_parse_progress)
        self.parse_error.connect(self._on_parse_error)
        self.watch_finished.connect(self._on_watch_finished)
        self.version_loaded.connect(self._on_version_loaded)
        self.update_available.connect(self._on_update_available)

        if app is not None:
            app.aboutToQuit.connect(self._cleanup_resources)

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._poll_cs2_status)
        self._status_timer.timeout.connect(self._emit_telemetry_events)
        self._status_timer.start(250)

        try:
            ensure_gsi_installed()
        except OSError:
            pass
        if startup_warning:
            self._set_status(startup_warning, _WARN_COLOR)
        if _parse_version(self._app_version) is not None:
            self._start_update_check()
        elif not getattr(sys, "frozen", False):
            self._start_git_version_load()
        self._sync_fixed_height()
        if initial_preset:
            self._apply_named_preset(initial_preset)
        if initial_demo is not None:
            if auto_watch:
                self._pending_remote_watch = self._make_pending_watch(lock_player, start_minimized)
            elif lock_player:
                self._pending_remote_lock = str(lock_player).strip() or None
            self.load_demo(initial_demo, from_remote=auto_watch or bool(lock_player))
        if start_minimized:
            self.showMinimized()

    def _write_api_info(self):
        api_port = int(self.gsi_server.server_port) if self.gsi_server is not None else None
        web_url = self.web_overlay_server.url if self.web_overlay_server is not None else WEB_OVERLAY_URL
        info = {
            "pid": os.getpid(),
            "version": self._app_version or "dev",
            "api_url": f"http://127.0.0.1:{api_port}" if api_port is not None else None,
            "api_port": api_port,
            "web_overlay_url": web_url,
            "web_overlay_setup_url": f"{web_url}/setup",
            "token_path": str(API_TOKEN_PATH),
        }
        try:
            atomic_write_text(API_INFO_PATH, json.dumps(info, indent=2))
        except OSError:
            pass

    def _sync_fixed_height(self):
        lay = self.layout()
        if lay is not None:
            lay.activate()
        h = self.sizeHint().height()
        if h > 0:
            self.setFixedHeight(h)

    def _start_git_version_load(self):
        def worker():
            ver = get_app_version()
            if ver and not self._closing:
                self.version_loaded.emit(ver)

        threading.Thread(target=worker, daemon=True).start()

    def _on_version_loaded(self, ver: str):
        if self._closing or not ver:
            return
        self._app_version = ver
        self.version_lbl.setText(ver)
        if _parse_version(ver) is not None:
            self._start_update_check()

    def _save_launcher_cfg(self, key: str, val):
        self.cfg[key] = val
        to_write = dict(self.cfg)
        if self._allow_raw_netcon:
            to_write["allow_raw_netcon"] = True
        if self._allow_extra_args:
            to_write["allow_extra_args"] = True
        try:
            atomic_write_text(LAUNCHER_CFG_PATH, json.dumps(to_write, indent=2))
        except OSError:
            self._set_status("Failed to save launcher config", _WARN_COLOR)

    def _flush_args_edit(self):
        val = self.args_edit.text().strip()
        if val != str(self.cfg.get("extra_args", "")):
            self._save_launcher_cfg("extra_args", val)

    def _refresh_status_elision(self):
        avail = max(40, self.status_lbl.width())
        elided = QFontMetrics(self.status_lbl.font()).elidedText(self._status_full_text, Qt.ElideRight, avail)
        self.status_lbl.setText(elided)

    def _set_status(self, text: str, color: str = _STATUS_COLOR):
        pair = (text, color)
        if self._last_status_pair == pair:
            return
        self._last_status_pair = pair
        self._status_full_text = text
        self.status_lbl.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.status_lbl.setToolTip(text)
        self._refresh_status_elision()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_status_elision()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            fw = self.focusWidget()
            if isinstance(fw, QPushButton) and fw.isEnabled():
                fw.click()
                event.accept()
                return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for u in event.mimeData().urls():
                p = Path(u.toLocalFile())
                if p.is_file() and _is_demo_filename(p.name):
                    self.drop_banner.set_drag_active(True)
                    event.acceptProposedAction()
                    return

    def dragLeaveEvent(self, event):
        self.drop_banner.set_drag_active(False)

    def dropEvent(self, event):
        self.drop_banner.set_drag_active(False)
        for u in event.mimeData().urls():
            p = Path(u.toLocalFile())
            if p.is_file() and _is_demo_filename(p.name):
                event.acceptProposedAction()
                self.load_demo(p)
                return
        if event.mimeData().hasUrls():
            self._set_status("Unsupported file type", _WARN_COLOR)

    def _pick_file(self):
        start_dir = str(self.cfg.get("last_demo_dir", "") or "").strip()
        if not start_dir or not Path(start_dir).is_dir():
            if self._ready_input_path is not None and self._ready_input_path.parent.is_dir():
                start_dir = str(self._ready_input_path.parent)
            else:
                start_dir = str(APP_DIR)
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Demo", start_dir, "CS2 Demo (*.dem *.dem.zst *.zip)"
        )
        if path:
            p = Path(path)
            if p.parent.is_dir():
                self._save_launcher_cfg("last_demo_dir", str(p.parent))
            self.load_demo(p)

    def _clear_ready_demo(self):
        self._ready_assets = None
        self._ready_raw_dem = None
        self._ready_cache_json = None

    def load_demo(self, dem_input: Path, from_remote: bool = False):
        if not from_remote:
            self._pending_remote_watch = None
            self._pending_remote_lock = None
        self._load_gen += 1
        gen = self._load_gen
        self._clear_ready_demo()
        self._ready_input_path = dem_input
        self._last_parse_error = None
        self._ever_watched_current_demo = False
        self._demo_not_yet_watched = True
        self.watch_btn.setEnabled(False)
        self.calib_btn.setEnabled(False)
        self.drop_banner.set_parsing(dem_input.name, 0)
        self._set_status("Parsing... 0%")
        self._emit_parse_event(parsing=True, progress=0)

        max_pct = [0]

        def on_prog(pct: int):
            if pct > max_pct[0]:
                max_pct[0] = pct
                self.parse_progress.emit(gen, pct)

        def worker():
            try:
                with _resolve_lock:
                    raw_dem = resolve_demo_file(dem_input, progress_cb=on_prog)
                data, cache_json = parse_demo(raw_dem, progress_cb=on_prog, async_cache=True)
                self.demo_parsed.emit(gen, data, str(raw_dem), str(cache_json) if cache_json else "")
            except Exception as e:
                self.parse_error.emit(gen, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _on_parse_progress(self, gen: int, pct: int):
        if gen != self._load_gen:
            return
        self.drop_banner.set_progress(pct)
        self._set_status(f"Parsing... {pct}%")
        self._emit_parse_event(parsing=True, progress=pct)

    def _on_parse_error(self, gen: int, err: str):
        if gen != self._load_gen:
            return
        self._clear_ready_demo()
        self._last_parse_error = err
        self._pending_remote_watch = None
        self._pending_remote_lock = None
        self.watch_btn.setEnabled(False)
        self.calib_btn.setEnabled(True)
        self.drop_banner.set_state(f"Error: {err}", "", None, is_error=True)
        self._set_status("Parse failed", _ERROR_COLOR)
        self._emit_parse_event(parsing=False, progress=0, error=err)

    def _on_demo_ready(self, gen: int, parsed_data: object, raw_dem_str: str, cache_json_str: str = ""):
        if gen != self._load_gen:
            return
        try:
            data, pixmap, lower_pixmap = load_overlay_assets(parsed_data)
        except Exception as e:
            self._on_parse_error(gen, str(e))
            return

        self._last_parse_error = None
        self._ready_assets = (data, pixmap, lower_pixmap)
        self._ready_raw_dem = Path(raw_dem_str)
        self._ready_cache_json = Path(cache_json_str) if cache_json_str else None

        map_name = data["overview"].get("map_name", "?")
        bg_path = MAPS_DIR / f"{map_name}_bg.jpg"
        mi = data.get("match_info")
        match_line = ""
        if isinstance(mi, dict) and "team1" in mi and "team2" in mi:
            match_line = f"{mi['team1']}  {mi['score1']} : {mi['score2']}  {mi['team2']}"

        self.drop_banner.set_state(
            data["demo"],
            map_name,
            bg_path if bg_path.exists() else None,
            match_line=match_line,
        )
        self.watch_btn.setEnabled(True)
        self.calib_btn.setEnabled(True)
        if self.overlay is not None and (
            self._watch_state != "watching"
            or bool(getattr(self.overlay, "_is_preview", False))
            or self.overlay.calib_mode
        ):
            self.overlay.reload_demo(data, pixmap, lower_pixmap)
            self._overlay_loaded_gen = gen
        self._set_status("Ready — click Watch or Settings")
        self._emit_parse_event(parsing=False, progress=100)

        pending = self._pending_remote_watch
        self._pending_remote_watch = None
        pending_lock = self._pending_remote_lock
        self._pending_remote_lock = None
        if pending is not None:
            if pending.get("minimize"):
                self.showMinimized()
            lock_q = pending.get("lock_player")
            if lock_q:
                if not self._ensure_overlay_for_ready_demo():
                    return
                ok_lock, err_lock = self._apply_remote_lock({"enabled": True, "player": str(lock_q)})
                if not ok_lock:
                    self._set_status(err_lock, _WARN_COLOR)
                    return
            self._start_watch()
        elif pending_lock:
            if self._ensure_overlay_for_ready_demo():
                ok_lock, err_lock = self._apply_remote_lock({"enabled": True, "player": pending_lock})
                if not ok_lock:
                    self._set_status(err_lock, _WARN_COLOR)

    def _create_overlay(self, data: dict, pixmap: QPixmap, lower_pixmap: QPixmap | None) -> TruePovOverlay:
        return TruePovOverlay(
            data,
            pixmap,
            lower_pixmap,
            self.sync_state,
            self.netcon,
            web_overlay_server=self.web_overlay_server,
            on_quit_callback=self._cleanup_resources,
        )

    def _ensure_overlay_for_ready_demo(self, force_reload: bool = False) -> bool:
        if self._ready_assets is None:
            return False
        data, pixmap, lower_pixmap = self._ready_assets
        if self.overlay is None:
            self.overlay = self._create_overlay(data, pixmap, lower_pixmap)
            self._overlay_loaded_gen = self._load_gen
        elif force_reload or self._overlay_loaded_gen != self._load_gen:
            self.overlay.reload_demo(data, pixmap, lower_pixmap)
            self._overlay_loaded_gen = self._load_gen
        return True

    def _ensure_overlay_for_settings(self) -> bool:
        if self._ready_assets is not None:
            return self._ensure_overlay_for_ready_demo()
        if self.overlay is None:
            self.overlay = self._create_overlay(*load_preview_overlay_assets())
            self._overlay_loaded_gen = -1
        return self.overlay is not None

    def _on_watch_clicked(self):
        self._start_watch(async_launch=True)

    def _watch_failed(self, msg: str) -> tuple[bool, str]:
        self._set_status(msg, _WARN_COLOR)
        return (False, msg)

    def _execute_watch_stage(
        self,
        raw_dem: Path,
        cs2_dir: Path,
        radar_on: bool,
        insecure: bool,
        extra_args: str,
    ) -> tuple[bool, str]:
        try:
            cs2_running = _is_cs2_running()
            netcon_ready = self.netcon.is_connected() or (cs2_running and self.netcon.ensure_connected(timeout=0.8))
            if not netcon_ready and cs2_running:
                return (False, _CS2_RUNNING_WITHOUT_TRUEPOV_MSG)

            ensure_gsi_installed(cs2_dir)
            rel_demo = stage_demo_for_cs2(raw_dem, cs2_dir)

            if netcon_ready:
                radar_cvar = "cl_drawhud_force_radar -1" if radar_on else "cl_drawhud_force_radar 0"
                cmd = f"cl_demo_predict 1; playdemo {rel_demo}; {radar_cvar}; spec_show_xray 0; cl_spec_show_bindings 0"
                sent = self.netcon.send_cmd(cmd)
                if not sent and _is_cs2_running() and self.netcon.ensure_connected(timeout=0.8):
                    sent = self.netcon.send_cmd(cmd)
                if sent:
                    if radar_on:
                        self.netcon.mark_radar_hidden()
                    return (True, "switching")
                if _is_cs2_running():
                    return (False, _CS2_RUNNING_WITHOUT_TRUEPOV_MSG)

            args = ["-applaunch", "730", "-netconport", str(NETCON_PORT)]
            if insecure:
                args.append("-insecure")
            extra_tokens = _split_launch_args(extra_args)
            if extra_tokens:
                args.extend(extra_tokens)
            args.extend(["+cl_demo_predict", "1", "+playdemo", rel_demo])

            steam_exe = find_steam_exe()
            if steam_exe is not None:
                subprocess.Popen([str(steam_exe), *args])
            else:
                cs2_exe = cs2_dir / "game" / "bin" / "win64" / "cs2.exe"
                subprocess.Popen([str(cs2_exe), "-steam", *args[2:]])
            return (True, "launching")
        except OSError as e:
            return (False, f"Launch failed: {e}")

    def _apply_watch_outcome(self, ok: bool, detail: str):
        self._watch_in_progress = False
        self.watch_btn.setEnabled(self._ready_assets is not None)
        if not ok:
            self._set_status(detail, _WARN_COLOR)
            return
        self._ever_watched_current_demo = False
        self._demo_not_yet_watched = False
        self._watch_state = "launching"
        self._launch_started_ts = time.monotonic()
        self._set_status("Switching demo..." if detail == "switching" else "Launching CS2...")

    def _on_watch_finished(self, gen: int, ok: bool, detail: str):
        if self._closing or gen != self._watch_gen:
            return
        self._apply_watch_outcome(ok, detail)

    def _prepare_watch_stage(self) -> tuple[dict | None, str]:
        if self._ready_assets is None or self._ready_raw_dem is None:
            return (None, _NO_DEMO_MSG)
        if self._watch_in_progress:
            return (None, "Staging demo...")
        if (
            self._watch_state == "launching"
            and self._launch_started_ts > 0.0
            and (time.monotonic() - self._launch_started_ts) < 25.0
            and not self.netcon.is_connected()
        ):
            _, msg = self._watch_failed("CS2 is still starting...")
            return (None, msg)

        cs2_dir = find_cs2_dir()
        if cs2_dir is None:
            _, msg = self._watch_failed("CS2 installation not found")
            return (None, msg)

        if not self._ensure_overlay_for_ready_demo(force_reload=True) or self.overlay is None:
            return (None, "Failed to initialize overlay")
        if self.overlay.calib_mode:
            self.overlay._toggle_calib_mode()
        self.calib_btn.setEnabled(True)

        self._watch_in_progress = True
        self._watch_gen += 1
        gen = self._watch_gen
        self.watch_btn.setEnabled(False)
        self._set_status("Staging demo...")
        return (
            {
                "gen": gen,
                "raw_dem": self._ready_raw_dem,
                "cs2_dir": cs2_dir,
                "radar_on": bool(self.overlay.cfg.get("radar_enabled", True)),
                "insecure": bool(self.chk_insecure.isChecked()),
                "extra_args": self.args_edit.text().strip(),
            },
            "",
        )

    def _start_watch(self, async_launch: bool = True) -> tuple[bool, str]:
        stage, err = self._prepare_watch_stage()
        if stage is None:
            return (False, err)

        gen = stage["gen"]
        raw_dem = stage["raw_dem"]
        cs2_dir = stage["cs2_dir"]
        radar_on = stage["radar_on"]
        insecure = stage["insecure"]
        extra_args = stage["extra_args"]

        if not async_launch:
            ok, detail = self._execute_watch_stage(raw_dem, cs2_dir, radar_on, insecure, extra_args)
            self._on_watch_finished(gen, ok, detail)
            return (ok, detail)

        def worker():
            ok, detail = self._execute_watch_stage(raw_dem, cs2_dir, radar_on, insecure, extra_args)
            self.watch_finished.emit(gen, ok, detail)

        threading.Thread(target=worker, daemon=True).start()
        return (True, "staging")

    def _sync_calib_btn_state(self):
        active = bool(self.overlay is not None and self.overlay.calib_mode)
        if active != self._last_calib_active:
            self._last_calib_active = active
            self.calib_btn.setProperty("active", "true" if active else "false")
            self.calib_btn.style().unpolish(self.calib_btn)
            self.calib_btn.style().polish(self.calib_btn)

    def _read_sync_state(self) -> dict:
        now = time.monotonic()
        st = self.sync_state
        with st.lock:
            return {
                "gsi_ok": st.gsi_connected and (now - st.gsi_last_ts < _GSI_STALE_SEC),
                "netcon_ok": st.netcon_connected,
                "activity": st.activity,
                "gsi_phase": st.gsi_phase,
                "gsi_phase_ends_in": st.gsi_phase_ends_in,
                "observed_steamid": st.observed_steamid,
            }

    def _poll_cs2_status(self):
        self._sync_calib_btn_state()
        if (
            self._watch_state == "idle"
            or self.drop_banner._parsing
            or self._watch_in_progress
            or self._last_parse_error is not None
            or self._demo_not_yet_watched
        ):
            return

        sync = self._read_sync_state()
        gsi_ok = sync["gsi_ok"]
        netcon_ok = sync["netcon_ok"]
        activity = sync["activity"]

        if gsi_ok and activity != "menu":
            if self._watch_state != "watching":
                radar_on = True if self.overlay is None else bool(self.overlay.cfg.get("radar_enabled", True))
                self.netcon.sync_radar_cvar(radar_on, in_menu=False)
            self._ever_watched_current_demo = True
            self._watch_state = "watching"
            self._set_status("Watching demo...")
        elif netcon_ok or gsi_ok:
            if self._watch_state == "watching" and activity == "menu":
                self.netcon.restore_radar()
                self.netcon.restore_voice()
            if self._watch_state == "launching" or (self._watch_state == "watching" and activity == "menu"):
                self._watch_state = "connected"
                self._set_status("CS2 Connected")
        elif self._watch_state == "launching" and self._launch_started_ts > 0.0:
            elapsed = time.monotonic() - self._launch_started_ts
            if elapsed > 45.0:
                self._watch_state = "idle"
                self.watch_btn.setEnabled(self._ready_assets is not None)
                self._set_status("CS2 launch timed out", _WARN_COLOR)
            elif elapsed > 10.0 and not _is_cs2_running():
                self._watch_state = "idle"
                self.watch_btn.setEnabled(self._ready_assets is not None)
                self._set_status("CS2 Closed")
        elif self._watch_state in ("connected", "watching") and not _is_cs2_running():
            self._watch_state = "idle"
            self._set_status("CS2 Closed")

    def _toggle_overlay_calib(self):
        if not self._ensure_overlay_for_settings():
            return
        if self.overlay is not None:
            if self.overlay.calib_mode and not self.overlay.settings_win.isActiveWindow():
                self.overlay.settings_win.show()
                self.overlay.settings_win.raise_()
                self.overlay.settings_win.activateWindow()
            else:
                self.overlay._toggle_calib_mode()
            self._sync_calib_btn_state()

    def _call_on_ui(self, fn, timeout: float = 10.0) -> tuple[bool, object, Exception | None]:
        if self._closing:
            return (False, None, RuntimeError("Launcher is closing"))
        req = {"fn": fn, "event": threading.Event(), "result": None, "error": None}
        self._api_request.emit(req)
        if not req["event"].wait(timeout=timeout):
            return (False, None, None)
        return (True, req["result"], req["error"])

    def _prepare_api_watch(self, payload: dict) -> tuple[int, dict] | dict:
        minimize = bool(payload.get("minimize", False))
        lock_q = payload.get("lock_player")
        if self.drop_banner._parsing:
            self._pending_remote_watch = self._make_pending_watch(lock_q, minimize)
            return (200, {"ok": True, "action": "watch", "queued": True})
        if self._ready_assets is None or self._ready_raw_dem is None:
            return _api_error(409, _NO_DEMO_MSG)
        if minimize:
            self.showMinimized()
        if lock_q:
            ok_lock, err_lock = self._apply_remote_lock({"enabled": True, "player": str(lock_q)})
            if not ok_lock:
                return _api_error(404, err_lock)
        stage, err = self._prepare_watch_stage()
        if stage is None:
            return _api_error(409, err)
        return stage

    def _handle_http_api(self, method: str, path: str, query: dict, payload: dict) -> tuple[int, dict]:
        if self._closing:
            return (503, {"ok": False, "error": "Launcher is closing"})
        if (
            method == "POST"
            and path == "/control"
            and isinstance(payload, dict)
            and str(payload.get("action") or "").strip() == "watch"
        ):
            ok_ui, prep, err = self._call_on_ui(lambda: self._prepare_api_watch(payload))
            if not ok_ui:
                if err is not None:
                    return (503, {"ok": False, "error": str(err)})
                return (504, {"ok": False, "error": "Timed out waiting for UI thread"})
            if err is not None:
                return (500, {"ok": False, "error": str(err)})
            if isinstance(prep, tuple):
                return prep
            stage = prep
            assert isinstance(stage, dict)
            ok_stage, detail = self._execute_watch_stage(
                stage["raw_dem"],
                stage["cs2_dir"],
                stage["radar_on"],
                stage["insecure"],
                stage["extra_args"],
            )
            gen = stage["gen"]
            self._call_on_ui(lambda: self._on_watch_finished(gen, ok_stage, detail))
            if not ok_stage:
                return _api_error(409, detail)
            return (200, {"ok": True, "action": "watch", "mode": detail})

        ok_ui, result, err = self._call_on_ui(
            lambda: self._dispatch_api_request(method, path, query, payload)
        )
        if not ok_ui:
            if err is not None:
                return (503, {"ok": False, "error": str(err)})
            return (504, {"ok": False, "error": "Timed out waiting for UI thread"})
        if err is not None:
            return (500, {"ok": False, "error": str(err)})
        return result or (500, {"ok": False, "error": "Empty response"})

    def _on_api_request(self, req: dict):
        try:
            fn = req.get("fn")
            if callable(fn):
                req["result"] = fn()
            else:
                req["result"] = self._dispatch_api_request(
                    req["method"], req["path"], req["query"], req["payload"]
                )
        except Exception as e:
            req["error"] = e
            req["result"] = (500, {"ok": False, "error": str(e)})
        finally:
            req["event"].set()

    def _current_settings_payload(self) -> dict:
        ov_cfg = dict(self.overlay.cfg) if self.overlay is not None else load_overlay_cfg_file()
        return {
            "ok": True,
            "launcher": dict(self.cfg),
            "overlay": ov_cfg,
        }

    @staticmethod
    def _validate_settings_payload(payload: dict) -> tuple[dict, dict, tuple[int, dict] | None]:
        if not isinstance(payload, dict):
            return ({}, {}, (400, {"ok": False, "error": "Settings payload must be a JSON object"}))

        launcher_updates: dict = {}
        overlay_updates: dict = {}

        if "launcher" in payload:
            if not isinstance(payload["launcher"], dict):
                return ({}, {}, (400, {"ok": False, "error": "'launcher' must be a JSON object"}))
            launcher_updates.update(payload["launcher"])
        if "overlay" in payload:
            if not isinstance(payload["overlay"], dict):
                return ({}, {}, (400, {"ok": False, "error": "'overlay' must be a JSON object"}))
            overlay_updates.update(payload["overlay"])

        for k, v in payload.items():
            if k in ("launcher", "overlay"):
                continue
            if k in ("insecure", "extra_args", "allow_raw_netcon", "allow_extra_args"):
                launcher_updates[k] = v
            else:
                overlay_updates[k] = v

        errors: list[str] = []
        clean_launcher: dict = {}
        for k, v in launcher_updates.items():
            if k == "insecure":
                if not isinstance(v, bool):
                    errors.append("'insecure' must be a boolean.")
                else:
                    clean_launcher["insecure"] = v
            elif k == "extra_args":
                if not isinstance(v, str):
                    errors.append("'extra_args' must be a string.")
                else:
                    clean_launcher["extra_args"] = v.strip()
            elif k in ("allow_raw_netcon", "allow_extra_args"):
                errors.append(f"'{k}' can only be configured manually in launcher_config.json.")
            else:
                errors.append(f"Unknown launcher setting: {k}")

        clean_overlay, ov_errors = validate_overlay_cfg_updates(overlay_updates)
        errors.extend(ov_errors)
        if errors:
            return ({}, {}, _api_validation_error(errors))
        return (clean_launcher, clean_overlay, None)

    def _apply_settings_payload(
        self, payload: dict, *, allow_unchanged_extra_args: bool = False
    ) -> tuple[int, dict]:
        clean_launcher, clean_overlay, err = self._validate_settings_payload(payload)
        if err is not None:
            return err

        if "extra_args" in clean_launcher and not self._allow_extra_args:
            cur_extra = str(self.cfg.get("extra_args", ""))
            if allow_unchanged_extra_args and clean_launcher["extra_args"] == cur_extra:
                clean_launcher.pop("extra_args", None)
            else:
                return _api_error(
                    403,
                    'Modifying extra_args via API is disabled. Set "allow_extra_args": true in launcher_config.json and restart TruePOV to enable.',
                )

        if "insecure" in clean_launcher:
            val_b = bool(clean_launcher["insecure"])
            self.chk_insecure.blockSignals(True)
            self.chk_insecure.setChecked(val_b)
            self.chk_insecure.blockSignals(False)
            self._save_launcher_cfg("insecure", val_b)
        if "extra_args" in clean_launcher:
            val_s = str(clean_launcher["extra_args"])
            self.args_edit.blockSignals(True)
            self.args_edit.setText(val_s)
            self.args_edit.blockSignals(False)
            self._save_launcher_cfg("extra_args", val_s)

        if clean_overlay:
            if self.overlay is not None:
                _, apply_errs = self.overlay.apply_settings(clean_overlay)
                if apply_errs:
                    return _api_validation_error(apply_errs)
            else:
                ov_cfg = load_overlay_cfg_file()
                ov_cfg.update(clean_overlay)
                ov_cfg = normalize_overlay_cfg(ov_cfg)
                save_overlay_cfg_file(ov_cfg)
                if "radar_enabled" in clean_overlay:
                    self.netcon.set_auto_hide_radar(bool(clean_overlay["radar_enabled"]))

        if clean_launcher or clean_overlay:
            self._emit_settings_changed()
        return (200, self._current_settings_payload())

    def _apply_remote_lock(self, opts: dict) -> tuple[bool, str]:
        if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
            return (False, _NO_DEMO_MSG)

        enabled = opts.get("enabled", True)
        if not isinstance(enabled, bool):
            return (False, "'enabled' must be a boolean")

        ov_updates: dict = {k: opts[k] for k in _REMOTE_LOCK_SETTING_KEYS if k in opts}
        for alias, key in _REMOTE_LOCK_SETTING_ALIASES:
            if alias in opts:
                ov_updates[key] = opts[alias]

        if ov_updates:
            _, errs = self.overlay.apply_settings(ov_updates)
            if errs:
                return (False, "; ".join(errs))

        target_sid = ""
        if enabled:
            query = str(opts.get("player") or opts.get("steamid") or "").strip()
            if not query:
                return (False, "Provide 'player' or 'steamid' when enabling player lock")
            pl = self.overlay.resolve_player(query)
            if pl is None:
                return (False, f"Player not found: {query}")
            target_sid = str(pl.get("steamid", ""))

        self.overlay.set_player_lock(
            enabled and bool(target_sid),
            target_sid,
            float(self.overlay.cfg["player_lock_delay"]),
            self.overlay.cfg["player_lock_round_lead"],
            save_skip=bool(self.overlay.cfg["player_lock_save_skip"]),
            enemy_save_skip=bool(self.overlay.cfg["player_lock_enemy_save_skip"]),
            halftime_skip=bool(self.overlay.cfg["halftime_skip"]),
        )
        self.overlay.settings_win.refresh_state()
        return (True, "")

    def _build_status_payload(self) -> dict:
        sync = self._read_sync_state()
        gsi_ok = sync["gsi_ok"]
        activity = sync["activity"]
        gsi_phase_ends_in = sync["gsi_phase_ends_in"]

        returned_to_menu = bool(
            self._ever_watched_current_demo
            and self._watch_state == "connected"
            and gsi_ok
            and activity == "menu"
        )

        cs_rect = find_cs2_client_rect()
        overlay_visible = bool(
            self.overlay is not None
            and (self.overlay.isVisible() or any(c.isVisible() for c in self.overlay._hud_overlays()))
        )

        status: dict = {
            "ok": True,
            "version": self._app_version or "dev",
            "launcher": {
                "watch_state": self._watch_state,
                "status_text": self.status_lbl.text(),
                "parsing": bool(self.drop_banner._parsing),
                "parse_progress": int(self.drop_banner._progress) if self.drop_banner._parsing else (100 if self._ready_assets else 0),
                "parse_error": self._last_parse_error,
                "demo_ready": self._ready_assets is not None,
                "demo_path": str(self._ready_input_path) if self._ready_input_path else None,
                "raw_demo_path": str(self._ready_raw_dem) if self._ready_raw_dem else None,
                "cache_json_path": str(self._ready_cache_json) if self._ready_cache_json else None,
                "overlay_visible": overlay_visible,
                "window_visible": bool(self.isVisible()),
                "window_minimized": bool(self.isMinimized()),
                "pending_watch": self._pending_remote_watch is not None,
                "returned_to_menu_after_watch": returned_to_menu,
            },
            "cs2": {
                "running": _is_cs2_running_cached(),
                "gsi_connected": bool(gsi_ok),
                "netcon_connected": bool(sync["netcon_ok"]),
                "activity": activity,
                "gsi_phase": sync["gsi_phase"],
                "gsi_phase_ends_in": round(float(gsi_phase_ends_in), 2) if gsi_phase_ends_in >= 0.0 else None,
                "observed_steamid": sync["observed_steamid"],
                "window": (
                    {
                        "x": int(cs_rect[0]),
                        "y": int(cs_rect[1]),
                        "width": int(cs_rect[2]),
                        "height": int(cs_rect[3]),
                        "focused": bool(cs_rect[4]),
                    }
                    if cs_rect
                    else None
                ),
            },
        }

        if self.overlay is not None:
            snap = self.overlay.get_status_snapshot()
            if returned_to_menu:
                snap["playback"]["match_ended"] = True
            status.update(snap)
        elif self._ready_assets is not None:
            data = self._ready_assets[0]
            status["demo"] = {
                "is_preview": False,
                "map_name": str(data.get("overview", {}).get("map_name", "")),
                "tickrate": float(data.get("tickrate", 64)),
                "total_rounds": len(data.get("rounds", [])),
                "has_voice": bool(data.get("has_voice", False)),
                "has_keystrokes": bool(data.get("has_keystrokes", False)),
                "players": [
                    {
                        "idx": int(p.get("idx", 0)),
                        "name": str(p.get("name", "")),
                        "steamid": str(p.get("steamid", "")),
                        "init_team": int(p.get("init_team", 0)),
                    }
                    for p in data.get("players", [])
                ],
            }
        else:
            status["demo"] = None
        if self.overlay is None:
            for key in ("playback", "player_lock", "voice"):
                status[key] = None
        web_srv = self.web_overlay_server
        status["web_overlay"] = {
            "running": web_srv is not None,
            "url": web_srv.url if web_srv is not None else WEB_OVERLAY_URL,
            "clients": web_srv.client_count() if web_srv is not None else 0,
        }
        return status

    def _emit_parse_event(self, parsing: bool, progress: int, error: str | None = None):
        if not hasattr(self, "event_bus"):
            return
        self.event_bus.publish(
            "parse_progress",
            {
                "parsing": bool(parsing),
                "progress": int(progress),
                "demo_path": str(self._ready_input_path) if self._ready_input_path else None,
                "demo_ready": self._ready_assets is not None,
                "error": error,
            },
        )

    def _emit_settings_changed(self):
        if not hasattr(self, "event_bus") or not self.event_bus.has_ever_subscribed():
            return
        payload = self._current_settings_payload()
        self.event_bus.publish(
            "settings_changed",
            {"launcher": payload["launcher"], "overlay": payload["overlay"]},
        )

    def _emit_telemetry_events(self):
        if not hasattr(self, "event_bus") or not self.event_bus.has_ever_subscribed():
            self._event_prev.clear()
            return
        status = self._build_status_payload()
        cs2 = status["cs2"]
        launcher = status["launcher"]
        pb = status["playback"]
        wo = status["web_overlay"]

        cs2_state = {
            "watch_state": launcher["watch_state"],
            "running": cs2["running"],
            "gsi_connected": cs2["gsi_connected"],
            "netcon_connected": cs2["netcon_connected"],
            "activity": cs2["activity"],
            "gsi_phase": cs2["gsi_phase"],
            "returned_to_menu_after_watch": launcher["returned_to_menu_after_watch"],
        }
        cur_round = pb["round"] if pb is not None else None
        cur_pov = pb["pov_steamid"] if pb is not None else None
        cur_skip = pb["active_skip"] if pb is not None else None
        cur_skip_key = (cur_skip["mode"], cur_skip["target_tick"]) if cur_skip is not None else None
        cur_match_ended = bool(pb["match_ended"]) if pb is not None else bool(launcher["returned_to_menu_after_watch"])
        cur_wo_clients = int(wo["clients"])

        if not self._event_prev:
            self._event_prev = {
                "cs2_state": cs2_state,
                "round": cur_round,
                "pov": cur_pov,
                "skip_key": cur_skip_key,
                "match_ended": cur_match_ended,
                "wo_clients": cur_wo_clients,
            }
            return

        if cs2_state != self._event_prev.get("cs2_state"):
            self._event_prev["cs2_state"] = cs2_state
            self.event_bus.publish("cs2_state", cs2_state)

        if pb is not None and cur_round != self._event_prev.get("round"):
            self._event_prev["round"] = cur_round
            self.event_bus.publish(
                "round_changed",
                {
                    "round": cur_round,
                    "total_rounds": pb["total_rounds"],
                    "tick": pb["tick"],
                    "round_start_tick": pb["round_start_tick"],
                    "round_end_tick": pb["round_end_tick"],
                },
            )

        if pb is not None and cur_pov != self._event_prev.get("pov"):
            self._event_prev["pov"] = cur_pov
            self.event_bus.publish(
                "pov_changed",
                {
                    "pov_idx": pb["pov_idx"],
                    "pov_steamid": pb["pov_steamid"],
                    "pov_name": pb["pov_name"],
                    "pov_team": pb["pov_team"],
                    "pov_alive": pb["pov_alive"],
                },
            )

        prev_skip_key = self._event_prev.get("skip_key")
        if cur_skip_key != prev_skip_key:
            self._event_prev["skip_key"] = cur_skip_key
            if cur_skip is not None:
                self.event_bus.publish("skip_started", {"active_skip": cur_skip})
            elif prev_skip_key is not None:
                self.event_bus.publish("skip_ended", {"previous_mode": prev_skip_key[0]})

        prev_ended = bool(self._event_prev.get("match_ended"))
        if cur_match_ended != prev_ended:
            self._event_prev["match_ended"] = cur_match_ended
            if cur_match_ended:
                self.event_bus.publish(
                    "match_ended",
                    {
                        "tick": pb["tick"] if pb is not None else None,
                        "round": pb["round"] if pb is not None else None,
                        "total_rounds": pb["total_rounds"] if pb is not None else None,
                        "returned_to_menu_after_watch": launcher["returned_to_menu_after_watch"],
                    },
                )

        if cur_wo_clients != self._event_prev.get("wo_clients"):
            self._event_prev["wo_clients"] = cur_wo_clients
            self.event_bus.publish("web_overlay_clients", wo)

    def _reset_hud_layout(self):
        if self.overlay is not None:
            self.overlay.reset_hud_layout()
        else:
            ov_cfg = load_overlay_cfg_file()
            ov_cfg.update(DEFAULT_HUD_LAYOUT_CFG)
            save_overlay_cfg_file(ov_cfg)
        self._emit_settings_changed()

    def _reset_all_settings(self, include_launcher: bool = False):
        if self.overlay is not None:
            self.overlay.reset_all_settings()
        else:
            save_overlay_cfg_file(dict(DEFAULT_OVERLAY_CFG))
            self.netcon.set_auto_hide_radar(bool(DEFAULT_OVERLAY_CFG["radar_enabled"]))
        if include_launcher:
            self.chk_insecure.blockSignals(True)
            self.chk_insecure.setChecked(True)
            self.chk_insecure.blockSignals(False)
            self._save_launcher_cfg("insecure", True)
            self.args_edit.blockSignals(True)
            self.args_edit.setText("")
            self.args_edit.blockSignals(False)
            self._save_launcher_cfg("extra_args", "")
        self._emit_settings_changed()

    def _build_demo_rounds_payload(self) -> tuple[int, dict]:
        if self._ready_assets is None:
            return _api_error(409, _NO_DEMO_MSG)
        data = self._ready_assets[0]
        rounds = data.get("rounds", [])
        round_facts = data.get("round_facts", [])
        items: list[dict] = []
        for ri, r in enumerate(rounds):
            rf = round_facts[ri] if ri < len(round_facts) and isinstance(round_facts[ri], dict) else {}
            nrs = r.get("next_round_start_tick")
            plant_tick = rf.get("plant_tick")
            items.append(
                {
                    "round": ri + 1,
                    "start_tick": int(r.get("start_tick", 0)),
                    "freeze_end_tick": int(r.get("freeze_end_tick", 0)),
                    "end_tick": int(r.get("end_tick", 0)),
                    "next_round_start_tick": int(nrs) if nrs is not None else None,
                    "winner": int(rf.get("winner", 0)),
                    "reason": str(rf.get("reason", "unknown")),
                    "plant_tick": int(plant_tick) if plant_tick is not None else None,
                    "ct_alive_end": int(rf.get("ct_end", 0)),
                    "t_alive_end": int(rf.get("t_end", 0)),
                }
            )
        return (
            200,
            {
                "ok": True,
                "map_name": str(data.get("overview", {}).get("map_name", "")),
                "tickrate": float(data.get("tickrate", 64.0)),
                "total_rounds": len(items),
                "rounds": items,
            },
        )

    def _build_demo_kills_payload(self, query: dict) -> tuple[int, dict]:
        if self._ready_assets is None:
            return _api_error(409, _NO_DEMO_MSG)
        data = self._ready_assets[0]
        rounds = data.get("rounds", [])
        players_by_idx = {int(p.get("idx", 0)): p for p in data.get("players", [])}

        player_filter_idx: int | None = None
        player_q = str(query.get("player") or "").strip()
        if player_q:
            matched = _resolve_demo_player(data, player_q)
            if matched is None:
                return _api_error(404, f"Player not found: {player_q}")
            player_filter_idx = int(matched.get("idx", 0))

        round_filter: int | None = None
        if "round" in query and str(query["round"]).strip() != "":
            try:
                round_filter = int(query["round"])
            except (TypeError, ValueError):
                return _api_error(400, "'round' must be an integer")
            if round_filter < 1:
                return _api_error(400, "'round' must be >= 1")

        raw_kill_events = data.get("kill_events")
        entries: list[tuple[int, int, int | None]] = []
        if isinstance(raw_kill_events, list) and any(raw_kill_events):
            for a_idx, evs in enumerate(raw_kill_events):
                if player_filter_idx is not None and a_idx != player_filter_idx:
                    continue
                for ev in evs:
                    if isinstance(ev, (list, tuple)) and len(ev) >= 2:
                        entries.append((int(ev[0]), a_idx, int(ev[1])))
        else:
            for a_idx, tick_list in enumerate(data.get("kills", [])):
                if player_filter_idx is not None and a_idx != player_filter_idx:
                    continue
                for t in tick_list:
                    entries.append((int(t), a_idx, None))

        entries.sort(key=lambda item: (item[0], item[1], -1 if item[2] is None else item[2]))
        kills_out: list[dict] = []
        by_round: dict[str, int] = {}
        for tick, a_idx, v_idx in entries:
            r_num = _tick_to_round_num(rounds, tick)
            if round_filter is not None and r_num != round_filter:
                continue
            att = players_by_idx.get(a_idx, {})
            vic = players_by_idx.get(v_idx, {}) if v_idx is not None else {}
            if r_num is not None:
                rk = str(r_num)
                by_round[rk] = by_round.get(rk, 0) + 1
            kills_out.append(
                {
                    "index": len(kills_out) + 1,
                    "tick": tick,
                    "round": r_num,
                    "attacker_idx": a_idx,
                    "attacker_name": str(att.get("name", "")),
                    "attacker_steamid": str(att.get("steamid", "")),
                    "victim_idx": v_idx,
                    "victim_name": str(vic.get("name", "")) if v_idx is not None else None,
                    "victim_steamid": str(vic.get("steamid", "")) if v_idx is not None else None,
                }
            )

        return (
            200,
            {
                "ok": True,
                "total_kills": len(kills_out),
                "by_round": by_round,
                "kills": kills_out,
            },
        )

    def _dispatch_api_request(self, method: str, path: str, query: dict, payload: dict) -> tuple[int, dict]:
        if path == "/status" and method == "GET":
            return (200, self._build_status_payload())

        if path == "/demo/rounds" and method == "GET":
            return self._build_demo_rounds_payload()

        if path == "/demo/kills" and method == "GET":
            return self._build_demo_kills_payload(query)

        if path == "/settings":
            if method == "GET":
                return (200, self._current_settings_payload())
            if method in ("POST", "PATCH", "PUT"):
                return self._apply_settings_payload(payload)
            return _api_error(405, f"Method {method} not allowed on /settings")

        if path == "/settings/reset_layout" and method == "POST":
            self._reset_hud_layout()
            return (200, self._current_settings_payload())

        if path == "/settings/reset" and method == "POST":
            if "launcher" in payload and not isinstance(payload["launcher"], bool):
                return _api_error(400, "'launcher' must be a boolean")
            self._reset_all_settings(include_launcher=bool(payload.get("launcher", False)))
            return (200, self._current_settings_payload())

        if path == "/presets":
            if method == "GET":
                return (200, {"ok": True, "presets": _load_presets()})
            if method == "POST":
                name = _validate_preset_name(payload.get("name"))
                if name is None:
                    return _api_error(
                        400,
                        "Invalid 'name' (1-64 chars: letters, digits, space, '_', '.', '-')",
                    )
                raw_settings = payload.get("settings")
                if raw_settings is None:
                    cur = self._current_settings_payload()
                    launcher_entry: dict[str, object] = {
                        "insecure": bool(cur["launcher"].get("insecure", True)),
                    }
                    if self._allow_extra_args:
                        launcher_entry["extra_args"] = str(cur["launcher"].get("extra_args", ""))
                    entry = {
                        "launcher": launcher_entry,
                        "overlay": dict(cur["overlay"]),
                    }
                else:
                    clean_launcher, clean_overlay, err = self._validate_settings_payload(raw_settings)
                    if err is not None:
                        return err
                    if "extra_args" in clean_launcher and not self._allow_extra_args:
                        return _api_error(
                            403,
                            'Modifying extra_args via API is disabled. Set "allow_extra_args": true in launcher_config.json and restart TruePOV to enable.',
                        )
                    entry = {}
                    if clean_launcher:
                        entry["launcher"] = clean_launcher
                    if clean_overlay:
                        entry["overlay"] = clean_overlay
                presets = _load_presets()
                presets[name] = entry
                _save_presets(presets)
                return (200, {"ok": True, "name": name, "preset": entry})
            return _api_error(405, f"Method {method} not allowed on /presets")

        if path.startswith("/presets/"):
            rest = path[len("/presets/") :]
            if rest.endswith("/apply") and method == "POST":
                raw_name = urllib.parse.unquote(rest[: -len("/apply")])
                return self._apply_named_preset(raw_name)
            if "/" not in rest and method == "DELETE":
                name = urllib.parse.unquote(rest)
                presets = _load_presets()
                if name not in presets:
                    return _api_error(404, f"Preset not found: {name}")
                del presets[name]
                _save_presets(presets)
                return (200, {"ok": True, "deleted": name})
            return _api_error(405, f"Method {method} not allowed on {path}")

        if path == "/control" and method == "POST":
            return self._handle_control_action(payload)

        return _api_error(404, f"Unknown endpoint: {method} {path}")

    def _apply_named_preset(self, raw_name: str) -> tuple[int, dict]:
        name = str(raw_name or "").strip()
        if not name:
            return _api_error(400, "Missing preset 'name'")
        presets = _load_presets()
        if name not in presets:
            return _api_error(404, f"Preset not found: {name}")
        code, body = self._apply_settings_payload(presets[name], allow_unchanged_extra_args=True)
        if code != 200:
            return (code, body)
        return (200, {"ok": True, "name": name, **body})

    def _handle_control_action(self, payload: dict) -> tuple[int, dict]:
        action = str(payload.get("action") or "").strip()
        if not action:
            return _api_error(400, "Missing 'action'")

        handlers = {
            "load": self._ctl_load,
            "watch": self._ctl_watch,
            "lock_player": self._ctl_lock_player,
            "spec_player": self._ctl_spec_player,
            "jump_round": self._ctl_jump_round,
            "jump_kill": self._ctl_jump_kill,
            "jump_tick": self._ctl_jump_tick,
            "pause": self._ctl_pause_resume,
            "resume": self._ctl_pause_resume,
            "timescale": self._ctl_timescale,
            "set_enemies": self._ctl_enemies,
            "toggle_enemies": self._ctl_enemies,
            "set_calib": self._ctl_calib,
            "toggle_calib": self._ctl_calib,
            "voice": self._ctl_voice,
            "cancel_skip": self._ctl_cancel_skip,
            "skip_now": self._ctl_skip_now,
            "reset_layout": self._ctl_reset_layout,
            "reset_settings": self._ctl_reset_settings,
            "apply_preset": self._ctl_apply_preset,
            "netcon": self._ctl_netcon,
            "disconnect": self._ctl_exit_cs2,
            "quit_cs2": self._ctl_exit_cs2,
            "focus": self._ctl_focus,
            "restore": self._ctl_focus,
            "minimize": self._ctl_minimize,
            "quit": self._ctl_quit,
        }
        handler = handlers.get(action)
        if handler is None:
            return _api_error(400, f"Unknown action: {action}")
        return handler(action, payload)

    @staticmethod
    def _make_pending_watch(lock_q, minimize: bool) -> dict:
        return {"lock_player": str(lock_q).strip() if lock_q else None, "minimize": minimize}

    def _bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _release_spec_lock(self):
        if self.overlay is not None and self.overlay._lock_enabled:
            self.netcon.send_cmd("spec_lock_to_accountid 0")

    def _require_demo_overlay(self) -> tuple[int, dict] | None:
        if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
            return _api_error(409, _NO_DEMO_MSG)
        return None

    def _require_settings_overlay(self) -> tuple[int, dict] | None:
        if not self._ensure_overlay_for_settings() or self.overlay is None:
            return _api_error(409, _NO_OVERLAY_MSG)
        return None

    def _ctl_load(self, action: str, payload: dict) -> tuple[int, dict]:
        demo_raw = payload.get("demo")
        if not demo_raw:
            return _api_error(400, "Missing 'demo' path")
        p = Path(str(demo_raw))
        if not p.exists() or not p.is_file():
            return _api_error(404, f"Demo file not found: {demo_raw}")
        if not _is_demo_filename(p.name):
            return _api_error(400, "Unsupported file type (expected .dem, .dem.zst, or .zip)")
        watch = bool(payload.get("watch", False))
        minimize = bool(payload.get("minimize", False))
        lock_q = str(payload.get("lock_player") or "").strip() or None
        self._pending_remote_watch = self._make_pending_watch(lock_q, minimize) if watch else None
        self._pending_remote_lock = None if watch else lock_q
        self.load_demo(p, from_remote=True)
        if minimize:
            self.showMinimized()
        elif not watch and payload.get("focus", True):
            self._bring_to_front()
        return (200, {"ok": True, "action": "load", "demo": str(p), "queued_watch": watch})

    def _ctl_watch(self, action: str, payload: dict) -> tuple[int, dict]:
        prep = self._prepare_api_watch(payload)
        if isinstance(prep, tuple):
            return prep
        ok, detail = self._execute_watch_stage(
            prep["raw_dem"],
            prep["cs2_dir"],
            prep["radar_on"],
            prep["insecure"],
            prep["extra_args"],
        )
        self._on_watch_finished(prep["gen"], ok, detail)
        if not ok:
            return _api_error(409, detail)
        return (200, {"ok": True, "action": "watch", "mode": detail})

    def _ctl_lock_player(self, action: str, payload: dict) -> tuple[int, dict]:
        ok, err = self._apply_remote_lock(payload)
        if not ok:
            if err == _NO_DEMO_MSG:
                status_code = 409
            elif err.startswith("Player not found"):
                status_code = 404
            else:
                status_code = 400
            return _api_error(status_code, err)
        return (200, {"ok": True, "player_lock": self.overlay.get_status_snapshot()["player_lock"]})

    def _ctl_jump_round(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        if "round" in payload:
            raw_r = payload["round"]
            if isinstance(raw_r, bool):
                return _api_error(400, "'round' must be an integer")
            try:
                r_num = int(raw_r)
            except (TypeError, ValueError):
                return _api_error(400, "'round' must be an integer")
            res = self.overlay.jump_to_round(r_num)
        else:
            raw_d = payload.get("delta", 1)
            if isinstance(raw_d, bool):
                return _api_error(400, "'delta' must be an integer")
            try:
                delta = int(raw_d)
            except (TypeError, ValueError):
                return _api_error(400, "'delta' must be an integer")
            if delta == 0:
                return _api_error(400, "'delta' must be non-zero")
            res = self.overlay.jump_locked_round(delta)
        if res is None:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                return _api_error(409, _NETCON_DISCONNECTED_MSG)
            if st == "at_first":
                return _api_error(409, "Already at first round")
            if st == "at_last":
                return _api_error(409, "Already at last round")
            return _api_error(409, "Demo has no rounds")
        self.overlay.settings_win.refresh_info()
        return (200, {"ok": True, "round": res[0], "total_rounds": res[1]})

    def _ctl_spec_player(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        query = str(payload.get("player") or payload.get("steamid") or "").strip()
        if not query:
            return _api_error(400, "Missing 'player' or 'steamid'")
        pl, err_code = self.overlay.spectate_player(query)
        if pl is None:
            if err_code == "not_found":
                return _api_error(404, f"Player not found: {query}")
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (
            200,
            {
                "ok": True,
                "action": "spec_player",
                "player": {
                    "idx": int(pl["idx"]),
                    "name": str(pl["name"]),
                    "steamid": str(pl["steamid"]),
                    "init_team": int(pl.get("init_team", 0)),
                },
            },
        )

    def _ctl_jump_kill(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        if "kill" in payload:
            raw_k = payload["kill"]
            if isinstance(raw_k, bool):
                return _api_error(400, "'kill' must be an integer")
            try:
                k_num = int(raw_k)
            except (TypeError, ValueError):
                return _api_error(400, "'kill' must be an integer")
            res = self.overlay.jump_to_locked_kill(k_num)
        else:
            raw_d = payload.get("delta", 1)
            if isinstance(raw_d, bool):
                return _api_error(400, "'delta' must be an integer")
            try:
                delta = int(raw_d)
            except (TypeError, ValueError):
                return _api_error(400, "'delta' must be an integer")
            if delta == 0:
                return _api_error(400, "'delta' must be non-zero")
            res = self.overlay.jump_locked_kill(delta)
        if res is None:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                return _api_error(409, _NETCON_DISCONNECTED_MSG)
            return _api_error(409, "No matching kill available (check player lock)")
        self.overlay.settings_win.refresh_info()
        return (200, {"ok": True, "kill": res[0], "total_kills": res[1]})

    def _ctl_jump_tick(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        raw_tick = payload.get("tick")
        if isinstance(raw_tick, bool):
            return _api_error(400, "'tick' must be an integer")
        try:
            tick = int(raw_tick)
        except (TypeError, ValueError):
            return _api_error(400, "'tick' must be an integer")
        if tick < 1:
            return _api_error(400, "'tick' must be >= 1")
        if not self.overlay._jump_locked_to(tick):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        self.overlay._on_manual_seek(tick)
        return (200, {"ok": True, "tick": tick})

    def _ctl_pause_resume(self, action: str, payload: dict) -> tuple[int, dict]:
        cmd = "demo_pause" if action == "pause" else "demo_resume"
        if not self.netcon.send_cmd(cmd):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        ov = self.overlay
        r_info = ov.current_round_info() if ov is not None else None
        return (
            200,
            {
                "ok": True,
                "action": action,
                "tick": int(round(ov._exact_tick)) if ov is not None else None,
                "round": r_info[0] if r_info else None,
            },
        )

    def _ctl_timescale(self, action: str, payload: dict) -> tuple[int, dict]:
        try:
            val = float(payload["value"])
        except (KeyError, TypeError, ValueError):
            return _api_error(400, "'value' must be a number")
        clamped = max(0.1, min(10.0, val))
        if not self.netcon.send_cmd(f"demo_timescale {clamped:g}"):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "value": clamped})

    def _ctl_enemies(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_settings_overlay()
        if err is not None:
            return err
        if action == "set_enemies":
            if "visible" not in payload or not isinstance(payload["visible"], bool):
                return _api_error(400, "'visible' must be a boolean")
            self.overlay.pov_mode = not bool(payload["visible"])
        else:
            self.overlay.pov_mode = not self.overlay.pov_mode
        self.overlay.settings_win.refresh_labels()
        self.overlay.update()
        return (200, {"ok": True, "enemies_visible": not self.overlay.pov_mode})

    def _ctl_calib(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_settings_overlay()
        if err is not None:
            return err
        if action == "set_calib":
            if "enabled" not in payload or not isinstance(payload["enabled"], bool):
                return _api_error(400, "'enabled' must be a boolean")
            if bool(payload["enabled"]) != bool(self.overlay.calib_mode):
                self.overlay._toggle_calib_mode()
        else:
            self.overlay._toggle_calib_mode()
        self._sync_calib_btn_state()
        return (200, {"ok": True, "calib_mode": bool(self.overlay.calib_mode)})

    def _ctl_voice(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_settings_overlay()
        if err is not None:
            return err
        cfg_updates = {dst_k: payload[src_k] for src_k, dst_k in _REMOTE_VOICE_SETTING_KEYS if src_k in payload}
        if cfg_updates:
            _, errs = self.overlay.apply_settings(cfg_updates)
            if errs:
                return _api_validation_error(errs)

        player_ops: list[tuple[str, bool | None, bool | None]] = []
        for key, mute, solo in (
            ("mute", True, None),
            ("unmute", False, None),
            ("solo", None, True),
            ("unsolo", None, False),
        ):
            player_ops.extend((q, mute, solo) for q in _as_str_list(payload.get(key)))
        for q, _, _ in player_ops:
            if self.overlay.resolve_player(q) is None:
                return _api_error(404, f"Player not found: {q}")

        if payload.get("clear_mixer"):
            self.overlay.clear_voice_mixer()
        for q, m, s in player_ops:
            self.overlay.set_voice_player_state(q, mute=m, solo=s)
        return (200, {"ok": True, "voice": self.overlay.get_status_snapshot()["voice"]})

    def _ctl_cancel_skip(self, action: str, payload: dict) -> tuple[int, dict]:
        if self.overlay is None:
            return _api_error(409, _NO_OVERLAY_MSG)
        info = self.overlay.next_round_overlay.active_skip
        mode = info[5] if info is not None else None
        if mode in ("save_skip", "enemy_save_skip"):
            self.overlay.cancel_save_skip_now()
        elif mode == "halftime_skip":
            self.overlay.cancel_halftime_skip_now()
        elif mode == "match_end_pause":
            self.overlay.cancel_final_pause_now()
        elif mode == "death_skip":
            self.overlay.cancel_death_skip_now()
        return (200, {"ok": True, "cancelled": mode})

    def _ctl_skip_now(self, action: str, payload: dict) -> tuple[int, dict]:
        if self.overlay is None:
            return _api_error(409, _NO_OVERLAY_MSG)
        has_active = (
            self.overlay.next_round_overlay.active_skip is not None
            or self.overlay._get_active_death_skip() is not None
        )
        if not has_active:
            return (200, {"ok": True, "skipped": False})
        if not self.overlay.skip_death_wait_now():
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "skipped": True})

    def _ctl_reset_layout(self, action: str, payload: dict) -> tuple[int, dict]:
        self._reset_hud_layout()
        return (200, self._current_settings_payload())

    def _ctl_reset_settings(self, action: str, payload: dict) -> tuple[int, dict]:
        if "launcher" in payload and not isinstance(payload["launcher"], bool):
            return _api_error(400, "'launcher' must be a boolean")
        self._reset_all_settings(include_launcher=bool(payload.get("launcher", False)))
        return (200, self._current_settings_payload())

    def _ctl_apply_preset(self, action: str, payload: dict) -> tuple[int, dict]:
        return self._apply_named_preset(str(payload.get("name") or ""))

    def _ctl_netcon(self, action: str, payload: dict) -> tuple[int, dict]:
        if not self._allow_raw_netcon:
            return _api_error(
                403,
                'Raw netcon is disabled. Set "allow_raw_netcon": true in launcher_config.json and restart TruePOV to enable.',
            )
        cmd = str(payload.get("cmd") or "").strip()
        if not cmd:
            return _api_error(400, "Missing 'cmd'")
        if not self.netcon.send_cmd(cmd):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "cmd": cmd})

    def _ctl_exit_cs2(self, action: str, payload: dict) -> tuple[int, dict]:
        self._release_spec_lock()
        self.netcon.restore_radar()
        self.netcon.restore_voice()
        if not self.netcon.send_cmd("disconnect" if action == "disconnect" else "quit"):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "action": action})

    def _ctl_focus(self, action: str, payload: dict) -> tuple[int, dict]:
        self._bring_to_front()
        return (200, {"ok": True, "action": action})

    def _ctl_minimize(self, action: str, payload: dict) -> tuple[int, dict]:
        self.showMinimized()
        return (200, {"ok": True, "action": "minimize"})

    def _ctl_quit(self, action: str, payload: dict) -> tuple[int, dict]:
        QTimer.singleShot(50, self.close)
        return (200, {"ok": True, "action": "quit"})

    def _on_remote_control(self, payload: dict):
        self._handle_control_action(payload)

    def _start_update_check(self):
        current = self._app_version

        def worker():
            latest = _fetch_latest_release_tag(current)
            if latest and not self._closing and _is_newer_version(current, latest):
                self.update_available.emit(latest)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_available(self, latest_tag: str):
        if self._closing:
            return
        self.update_lbl.setText(f"Update available: {latest_tag}")
        self.update_banner.setVisible(True)
        self._sync_fixed_height()

    def _dismiss_update_banner(self):
        self.update_banner.setVisible(False)
        QTimer.singleShot(0, lambda: self._sync_fixed_height() if not self._closing else None)

    def _cleanup_resources(self):
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._closing = True
        self._flush_args_edit()
        self._status_timer.stop()
        self._release_spec_lock()
        self.netcon.stop_and_restore()
        if hasattr(self, "event_bus"):
            self.event_bus.close()
        if self.gsi_server is not None:
            threading.Thread(target=self.gsi_server.shutdown, daemon=True).start()
        if self.web_overlay_server is not None:
            self.web_overlay_server.stop()
        try:
            if API_TOKEN_PATH.is_file() and API_TOKEN_PATH.read_text(encoding="utf-8") == self._api_token:
                API_TOKEN_PATH.unlink()
        except OSError:
            pass
        try:
            if API_INFO_PATH.is_file():
                existing = json.loads(API_INFO_PATH.read_text(encoding="utf-8"))
                if isinstance(existing, dict) and existing.get("pid") == os.getpid():
                    API_INFO_PATH.unlink()
        except Exception:
            pass

    def closeEvent(self, event):
        self._cleanup_resources()
        if self.overlay is not None:
            self.overlay.quit_overlay()
        QApplication.quit()
        super().closeEvent(event)


def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="TruePOV", add_help=True)
    parser.add_argument("demo", nargs="?", default=None, help="Optional demo file (.dem, .dem.zst, .zip)")
    parser.add_argument("--watch", action="store_true", help="Automatically launch CS2 once demo is ready")
    parser.add_argument("--lock-player", dest="lock_player", default=None, help="Lock onto player name or SteamID")
    parser.add_argument("--minimize", action="store_true", help="Minimize the launcher window")
    parser.add_argument("--preset", default=None, help="Apply a saved settings preset by name")
    return parser.parse_args(argv)


def _send_control_request(api_url: str, token: str, payload: dict) -> tuple[bool, int | None, str]:
    req = urllib.request.Request(
        f"{api_url.rstrip('/')}/control",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=0.8) as resp:
            return (resp.status == 200, int(resp.status), "")
    except urllib.error.HTTPError as e:
        err_msg = f"HTTP {e.code}"
        try:
            body = json.loads(e.read().decode("utf-8", errors="replace"))
            if isinstance(body, dict) and body.get("error"):
                err_msg = f"HTTP {e.code}: {body['error']}"
        except Exception:
            pass
        return (False, int(e.code), err_msg)
    except Exception as e:
        return (False, None, str(e))


def _forward_to_running_instance(
    init_demo: Path | None,
    *,
    auto_watch: bool = False,
    lock_player: str | None = None,
    minimize: bool = False,
    preset: str | None = None,
) -> bool:
    try:
        token = API_TOKEN_PATH.read_text(encoding="utf-8").strip() if API_TOKEN_PATH.is_file() else ""
    except OSError:
        token = ""
    if not token:
        return False

    api_url = f"http://127.0.0.1:{GSI_PORT}"
    try:
        if API_INFO_PATH.is_file():
            info = json.loads(API_INFO_PATH.read_text(encoding="utf-8"))
            if isinstance(info, dict) and info.get("api_url"):
                api_url = str(info["api_url"])
    except Exception:
        pass

    actions: list[dict] = []
    if preset:
        actions.append({"action": "apply_preset", "name": preset})

    if init_demo is not None:
        payload: dict = {"action": "load", "demo": str(init_demo.resolve())}
        if auto_watch:
            payload["watch"] = True
        if lock_player:
            payload["lock_player"] = lock_player
        if minimize:
            payload["minimize"] = True
        actions.append(payload)
    elif auto_watch:
        payload = {"action": "watch"}
        if lock_player:
            payload["lock_player"] = lock_player
        if minimize:
            payload["minimize"] = True
        actions.append(payload)
    elif lock_player:
        actions.append({"action": "lock_player", "enabled": True, "player": lock_player})
        if minimize:
            actions.append({"action": "minimize"})
    elif minimize:
        actions.append({"action": "minimize"})
    elif not preset:
        actions.append({"action": "focus"})

    any_reached = False
    for act in actions:
        ok, status, err = _send_control_request(api_url, token, act)
        if status is None:
            return any_reached
        any_reached = True
        if not ok:
            print(f"TruePOV control request failed ({act.get('action')}): {err}", file=sys.stderr)
            return True
    return any_reached


def main():
    configure_runtime_stability()
    cli = _parse_cli_args(sys.argv[1:])
    demo_path = Path(cli.demo) if cli.demo else None
    init_demo = (
        demo_path
        if demo_path is not None and demo_path.is_file() and _is_demo_filename(demo_path.name)
        else None
    )
    if _forward_to_running_instance(
        init_demo,
        auto_watch=bool(cli.watch),
        lock_player=cli.lock_player,
        minimize=bool(cli.minimize),
        preset=cli.preset,
    ):
        return
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app_icon = _load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    app.setStyle(_FastTooltipStyle(app.style()))
    win = LauncherWindow(
        init_demo,
        auto_watch=bool(cli.watch),
        lock_player=cli.lock_player,
        start_minimized=bool(cli.minimize),
        initial_preset=cli.preset,
    )
    if cli.minimize:
        win.showMinimized()
    else:
        win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
