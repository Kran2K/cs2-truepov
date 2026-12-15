from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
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
    QStyle,
    QVBoxLayout,
    QWidget,
)

from tools.extract_poc_data import (
    find_cs2_dir,
    find_steam_exe,
    get_app_dir,
    parse_demo,
    resolve_demo_file,
)
from tools.obs_server import start_obs_server
from truepov_overlay import (
    DEFAULT_HUD_LAYOUT_CFG,
    GSI_PORT,
    NETCON_PORT,
    NetconWorker,
    SyncState,
    TruePovOverlay,
    configure_runtime_stability,
    find_cs2_client_rect,
    load_overlay_assets,
    load_overlay_cfg_file,
    load_preview_overlay_assets,
    save_overlay_cfg_file,
    start_gsi_server,
    validate_overlay_cfg_updates,
)

APP_DIR = get_app_dir()
MAPS_DIR = APP_DIR / "maps"
LAUNCHER_CFG_PATH = APP_DIR / "launcher_config.json"
API_TOKEN_PATH = APP_DIR / "api_token"
GITHUB_LATEST_RELEASE_URL = "https://api.github.com/repos/Kran2K/cs2-truepov/releases/latest"
UPDATE_DOWNLOAD_URL = "https://truepov.app/"
_VERSION_RE = re.compile(r"^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-.](.+))?$")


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


def ensure_gsi_installed(cs2_dir: Path | None = None):
    target_dir = cs2_dir or find_cs2_dir()
    if target_dir is None:
        return
    gsi_path = target_dir / "game" / "csgo" / "cfg" / "gamestate_integration_truepov.cfg"
    if gsi_path.parent.exists():
        txt = gsi_path.read_text(encoding="utf-8", errors="ignore") if gsi_path.exists() else ""
        if (
            '"throttle" "0.01"' not in txt
            or '"bomb"' not in txt
            or '"allplayers_weapons"' not in txt
            or '"player_weapons"' not in txt
            or '"phase_countdowns"' not in txt
        ):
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


class DemoDropBanner(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(96)
        self._title = "Drop .dem file here"
        self._subtitle = ""
        self._match_line = ""
        self._bg_pixmap: QPixmap | None = None
        self._drag_active = False
        self._parsing = False
        self._progress = 0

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
        self._progress = max(0, min(100, int(pct)))
        self.update()

    def set_progress(self, pct: int):
        clamped = max(0, min(100, int(pct)))
        if self._parsing and clamped != self._progress:
            self._progress = clamped
            self.update()

    def set_state(self, title: str, subtitle: str = "", bg_path: Path | None = None, match_line: str = ""):
        self._parsing = False
        self._progress = 0
        self._title = title
        self._subtitle = subtitle
        self._match_line = match_line
        if bg_path is not None and bg_path.exists():
            pm = QPixmap(str(bg_path))
            self._bg_pixmap = pm if not pm.isNull() else None
        else:
            self._bg_pixmap = None
        self.update()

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
        border_col = QColor("#487bb0") if self._drag_active else QColor("#2e333c")
        painter.setPen(QPen(border_col, 1.5 if self._drag_active else 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, 6.0, 6.0)

        text_w = max(40, int(w - 28))

        if self._parsing:
            title_font = QFont("Segoe UI", 12)
            title_font.setPixelSize(13)
            title_font.setWeight(QFont.DemiBold)
            painter.setFont(title_font)
            elided_title = QFontMetrics(title_font).elidedText(self._title, Qt.ElideMiddle, text_w)
            painter.setPen(QColor("#f0f4f8"))
            painter.drawText(QRectF(14.0, h * 0.5 - 22.0, float(text_w), 22.0), Qt.AlignCenter, elided_title)

            sub_font = QFont("Segoe UI", 11)
            sub_font.setPixelSize(11)
            painter.setFont(sub_font)
            painter.setPen(QColor("#b8c6d8"))
            painter.drawText(QRectF(14.0, h * 0.5 + 2.0, float(text_w), 20.0), Qt.AlignCenter, f"Parsing... {self._progress}%")
            return

        if self._match_line:
            f_name = QFont("Segoe UI", 11)
            f_name.setPixelSize(11)
            painter.setFont(f_name)
            painter.setPen(QColor("#9aa4b2"))
            elided_name = QFontMetrics(f_name).elidedText(self._title, Qt.ElideMiddle, text_w)
            painter.drawText(QRectF(14.0, h * 0.5 - 30.0, float(text_w), 18.0), Qt.AlignCenter, elided_name)

            f_match = QFont("Segoe UI", 14)
            f_match.setPixelSize(14)
            f_match.setWeight(QFont.DemiBold)
            painter.setFont(f_match)
            painter.setPen(QColor("#f4f7fb"))
            elided_match = QFontMetrics(f_match).elidedText(self._match_line, Qt.ElideMiddle, text_w)
            painter.drawText(QRectF(14.0, h * 0.5 - 10.0, float(text_w), 22.0), Qt.AlignCenter, elided_match)

            f_map = QFont("Segoe UI", 11)
            f_map.setPixelSize(11)
            painter.setFont(f_map)
            painter.setPen(QColor("#b8c6d8"))
            painter.drawText(QRectF(14.0, h * 0.5 + 14.0, float(text_w), 18.0), Qt.AlignCenter, self._subtitle)
            return

        has_sub = bool(self._subtitle)
        is_idle = self._title == "Drop .dem file here" and not has_sub
        title_font = QFont("Segoe UI", 12)
        title_font.setPixelSize(13 if has_sub else 12)
        title_font.setWeight(QFont.DemiBold if not is_idle else QFont.Normal)
        painter.setFont(title_font)
        elided_title = QFontMetrics(title_font).elidedText(self._title, Qt.ElideMiddle, text_w)
        painter.setPen(QColor("#9aa2ae") if is_idle else QColor("#f0f4f8"))

        if has_sub:
            painter.drawText(QRectF(14.0, h * 0.5 - 22.0, float(text_w), 22.0), Qt.AlignCenter, elided_title)
            sub_font = QFont("Segoe UI", 11)
            sub_font.setPixelSize(11)
            painter.setFont(sub_font)
            painter.setPen(QColor("#b8c2d0"))
            painter.drawText(QRectF(14.0, h * 0.5 + 2.0, float(text_w), 20.0), Qt.AlignCenter, self._subtitle)
        else:
            painter.drawText(QRectF(14.0, 0.0, float(text_w), h), Qt.AlignCenter, elided_title)


class LauncherWindow(QWidget):
    demo_parsed = Signal(int, object, str, str)
    parse_progress = Signal(int, int)
    parse_error = Signal(int, str)
    remote_control = Signal(dict)
    update_available = Signal(str)
    _api_request = Signal(object)

    def __init__(self, initial_demo: Path | None = None):
        super().__init__()
        self._closing = False
        self._app_version = get_app_version()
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
            QPushButton:disabled { background: #1f2a36; border-color: #293644; color: #5f6c7a; }
            QPushButton.sec { background: #1f2329; border: 1px solid #303640; color: #dcdfe4; font-weight: normal; }
            QPushButton.sec:hover { background: #282d35; }
            QPushButton.sec:disabled { background: #1a1d22; color: #5b626e; border-color: #262a31; }
            QLineEdit { background: #1a1d22; border: 1px solid #2e333c; border-radius: 4px; padding: 4px 8px; }
            QFrame#updateBanner { background: #1b2a3a; border: 1px solid #35587c; border-radius: 5px; }
            QFrame#updateBanner QLabel { background: transparent; border: none; color: #dbe8f5; font-size: 11px; font-weight: 600; }
            QPushButton#updateDownloadBtn {
                background: #335d8a; border: 1px solid #487bb0; border-radius: 4px;
                padding: 3px 10px; font-size: 11px; font-weight: 600; color: #f0f4f8;
            }
            QPushButton#updateDownloadBtn:hover { background: #3d6da1; }
            QPushButton#updateDismissBtn {
                background: transparent; border: none; color: #8fa6bf;
                padding: 0px 4px; font-size: 13px; font-weight: 600;
            }
            QPushButton#updateDismissBtn:hover { color: #e2ecf6; }
            """
        )

        self.cfg = {"insecure": True, "extra_args": ""}
        self._allow_raw_netcon = False
        if LAUNCHER_CFG_PATH.exists():
            try:
                loaded = json.loads(LAUNCHER_CFG_PATH.read_text(encoding="utf-8"))
                self.cfg["insecure"] = bool(loaded.get("insecure", True))
                self.cfg["extra_args"] = str(loaded.get("extra_args", ""))
                self._allow_raw_netcon = bool(loaded.get("allow_raw_netcon", False))
            except Exception:
                pass

        self._api_token = secrets.token_urlsafe(32)
        try:
            API_TOKEN_PATH.write_text(self._api_token, encoding="utf-8")
        except OSError:
            pass

        self.sync_state = SyncState()
        self.remote_control.connect(self._on_remote_control)
        self._api_request.connect(self._on_api_request, Qt.QueuedConnection)
        self.gsi_server = start_gsi_server(
            self.sync_state,
            control_callback=lambda p: self.remote_control.emit(p),
            api_handler=self._handle_http_api,
            api_token=self._api_token,
        )
        self.obs_server = start_obs_server()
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
        self._ever_watched_current_demo: bool = False
        self._watch_state = "idle"
        self._last_status_pair: tuple[str, str] | None = None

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
        dl_btn.setCursor(Qt.PointingHandCursor)
        dl_btn.setToolTip("Open truepov.app")
        dl_btn.clicked.connect(lambda: webbrowser.open(UPDATE_DOWNLOAD_URL))
        banner_row.addWidget(dl_btn)
        dismiss_btn = QPushButton("×")
        dismiss_btn.setObjectName("updateDismissBtn")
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
        pick_btn.clicked.connect(self._pick_file)
        btn_row.addWidget(pick_btn)

        self.watch_btn = QPushButton("Watch")
        self.watch_btn.setEnabled(False)
        self.watch_btn.clicked.connect(self._on_watch_clicked)
        btn_row.addWidget(self.watch_btn)

        self.calib_btn = QPushButton("Settings")
        self.calib_btn.setProperty("class", "sec")
        self.calib_btn.setEnabled(True)
        self.calib_btn.clicked.connect(self._toggle_overlay_calib)
        btn_row.addWidget(self.calib_btn)
        root.addLayout(btn_row)

        opt_row = QHBoxLayout()
        self.chk_insecure = QCheckBox("-insecure")
        self.chk_insecure.setChecked(bool(self.cfg["insecure"]))
        self.chk_insecure.setToolTip(
            "Keep enabled for safety. Close any anti-cheat before watching demos. Uncheck at your own risk."
        )
        self.chk_insecure.toggled.connect(lambda v: self._save_launcher_cfg("insecure", bool(v)))
        opt_row.addWidget(self.chk_insecure)

        opt_row.addWidget(QLabel("Args:"))
        self.args_edit = QLineEdit(self.cfg["extra_args"])
        self.args_edit.setPlaceholderText("e.g. -novid +exec autoexec")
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
        self.status_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status_lbl.setStyleSheet("color: #7c8490; font-size: 11px;")
        footer_row.addWidget(self.status_lbl, 1)
        root.addLayout(footer_row)

        self.demo_parsed.connect(self._on_demo_ready)
        self.parse_progress.connect(self._on_parse_progress)
        self.parse_error.connect(self._on_parse_error)
        self.update_available.connect(self._on_update_available)

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._poll_cs2_status)
        self._status_timer.start(250)

        ensure_gsi_installed()
        if _parse_version(self._app_version) is not None:
            self._start_update_check()
        if initial_demo is not None:
            self.load_demo(initial_demo)

    def _save_launcher_cfg(self, key: str, val):
        self.cfg[key] = val
        to_write = dict(self.cfg)
        if self._allow_raw_netcon:
            to_write["allow_raw_netcon"] = True
        LAUNCHER_CFG_PATH.write_text(json.dumps(to_write, indent=2), encoding="utf-8")

    def _set_status(self, text: str, color: str = "#7c8490"):
        pair = (text, color)
        if self._last_status_pair == pair:
            return
        self._last_status_pair = pair
        self.status_lbl.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.status_lbl.setText(text)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for u in event.mimeData().urls():
                if u.toLocalFile().lower().endswith((".dem", ".zst", ".zip")):
                    self.drop_banner.set_drag_active(True)
                    event.acceptProposedAction()
                    return

    def dragLeaveEvent(self, event):
        self.drop_banner.set_drag_active(False)

    def dropEvent(self, event):
        self.drop_banner.set_drag_active(False)
        for u in event.mimeData().urls():
            p = Path(u.toLocalFile())
            if p.exists() and p.name.lower().endswith((".dem", ".zst", ".zip")):
                self.load_demo(p)
                break

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Demo", str(APP_DIR), "CS2 Demo (*.dem *.dem.zst *.zip)"
        )
        if path:
            self.load_demo(Path(path))

    def load_demo(self, dem_input: Path):
        self._load_gen += 1
        gen = self._load_gen
        self._ready_assets = None
        self._ready_raw_dem = None
        self._ready_input_path = dem_input
        self._ready_cache_json = None
        self._last_parse_error = None
        self._ever_watched_current_demo = False
        self.watch_btn.setEnabled(False)
        self.drop_banner.set_parsing(dem_input.name, 0)
        self._set_status("Parsing... 0%")

        max_pct = [0]

        def on_prog(pct: int):
            if pct > max_pct[0]:
                max_pct[0] = pct
                self.parse_progress.emit(gen, pct)

        def worker():
            try:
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

    def _on_parse_error(self, gen: int, err: str):
        if gen != self._load_gen:
            return
        self._ready_assets = None
        self._ready_raw_dem = None
        self._ready_cache_json = None
        self._last_parse_error = err
        self._pending_remote_watch = None
        self.watch_btn.setEnabled(False)
        self.drop_banner.set_state(f"Error: {err}", "", None)
        self._set_status("Parse failed", "#d87070")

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
        if self.overlay is not None:
            self.overlay.reload_demo(data, pixmap, lower_pixmap)
            self._overlay_loaded_gen = gen
        self._set_status("Ready — click Watch or Settings")

        pending = self._pending_remote_watch
        self._pending_remote_watch = None
        if pending is not None:
            if pending.get("minimize"):
                self.showMinimized()
            lock_q = pending.get("lock_player")
            if lock_q:
                if not self._ensure_overlay_for_ready_demo():
                    return
                ok_lock, err_lock = self._apply_remote_lock({"enabled": True, "player": str(lock_q)})
                if not ok_lock:
                    self._set_status(err_lock, "#e5a95c")
                    return
            self._start_watch()

    def _ensure_overlay_for_ready_demo(self, force_reload: bool = False) -> bool:
        if self._ready_assets is None:
            return False
        data, pixmap, lower_pixmap = self._ready_assets
        if self.overlay is None:
            self.overlay = TruePovOverlay(
                data,
                pixmap,
                lower_pixmap,
                self.sync_state,
                self.netcon,
                obs_server=self.obs_server,
            )
            self._overlay_loaded_gen = self._load_gen
        elif force_reload or self._overlay_loaded_gen != self._load_gen:
            self.overlay.reload_demo(data, pixmap, lower_pixmap)
            self._overlay_loaded_gen = self._load_gen
        return True

    def _ensure_overlay_for_settings(self) -> bool:
        if self._ready_assets is not None:
            return self._ensure_overlay_for_ready_demo()
        if self.overlay is None:
            data, pixmap, lower_pixmap = load_preview_overlay_assets()
            self.overlay = TruePovOverlay(
                data,
                pixmap,
                lower_pixmap,
                self.sync_state,
                self.netcon,
                obs_server=self.obs_server,
            )
            self._overlay_loaded_gen = -1
        return self.overlay is not None

    def _on_watch_clicked(self):
        self._start_watch()

    def _start_watch(self) -> tuple[bool, str]:
        if self._ready_assets is None or self._ready_raw_dem is None:
            return (False, "No demo loaded")

        cs2_dir = find_cs2_dir()
        if cs2_dir is None:
            msg = "CS2 installation not found"
            self._set_status(msg, "#e5a95c")
            return (False, msg)

        cs2_running = _is_cs2_running()
        netcon_ready = self.netcon.is_connected() or (cs2_running and self.netcon.ensure_connected(timeout=0.8))
        if not netcon_ready and cs2_running:
            msg = "CS2 is already running without TruePOV. Close CS2 first, then click Watch."
            self._set_status(msg, "#e5a95c")
            return (False, msg)

        ensure_gsi_installed(cs2_dir)
        rel_demo = stage_demo_for_cs2(self._ready_raw_dem, cs2_dir)

        if not self._ensure_overlay_for_ready_demo(force_reload=True) or self.overlay is None:
            return (False, "Failed to initialize overlay")
        if self.overlay.calib_mode:
            self.overlay._toggle_calib_mode()
        self.calib_btn.setEnabled(True)
        self._ever_watched_current_demo = False

        if netcon_ready:
            radar_on = bool(self.overlay.cfg.get("radar_enabled", True))
            radar_cvar = "cl_drawhud_force_radar -1" if radar_on else "cl_drawhud_force_radar 0"
            cmd = f"cl_demo_predict 1; playdemo {rel_demo}; {radar_cvar}; spec_show_xray 0; cl_spec_show_bindings 0"
            sent = self.netcon.send_cmd(cmd)
            if not sent and _is_cs2_running() and self.netcon.ensure_connected(timeout=0.8):
                sent = self.netcon.send_cmd(cmd)
            if sent:
                if radar_on:
                    self.netcon.mark_radar_hidden()
                self._watch_state = "launching"
                self._set_status("Switching demo...")
                return (True, "switching")
            if _is_cs2_running():
                msg = "CS2 is already running without TruePOV. Close CS2 first, then click Watch."
                self._set_status(msg, "#e5a95c")
                return (False, msg)

        args = ["-applaunch", "730", "-netconport", str(NETCON_PORT)]
        if self.chk_insecure.isChecked():
            args.append("-insecure")
        extra = self.args_edit.text().strip()
        if extra:
            args.extend(extra.split())
        args.extend(["+cl_demo_predict", "1", "+playdemo", rel_demo])

        steam_exe = find_steam_exe()
        if steam_exe is not None:
            subprocess.Popen([str(steam_exe), *args])
        else:
            cs2_exe = cs2_dir / "game" / "bin" / "win64" / "cs2.exe"
            subprocess.Popen([str(cs2_exe), "-steam", *args[2:]])
        self._watch_state = "launching"
        self._set_status("Launching CS2...")
        return (True, "launching")

    def _poll_cs2_status(self):
        if self._watch_state == "idle" or self.drop_banner._parsing:
            return

        now = time.monotonic()
        with self.sync_state.lock:
            gsi_ok = self.sync_state.gsi_connected and (now - self.sync_state.gsi_last_ts < 5.0)
            netcon_ok = self.sync_state.netcon_connected
            activity = self.sync_state.activity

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
        elif self._watch_state in ("connected", "watching") and not _is_cs2_running():
            self._watch_state = "idle"
            self._set_status("CS2 Closed")

    def _toggle_overlay_calib(self):
        if not self._ensure_overlay_for_settings():
            return
        if self.overlay is not None:
            self.overlay._toggle_calib_mode()

    def _handle_http_api(self, method: str, path: str, query: dict, payload: dict) -> tuple[int, dict]:
        if self._closing:
            return (503, {"ok": False, "error": "Launcher is closing"})
        req = {
            "method": method,
            "path": path,
            "query": query,
            "payload": payload,
            "event": threading.Event(),
            "result": None,
        }
        self._api_request.emit(req)
        if not req["event"].wait(timeout=10.0):
            return (504, {"ok": False, "error": "Timed out waiting for UI thread"})
        return req["result"] or (500, {"ok": False, "error": "Empty response"})

    def _on_api_request(self, req: dict):
        try:
            req["result"] = self._dispatch_api_request(
                req["method"], req["path"], req["query"], req["payload"]
            )
        except Exception as e:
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

    def _apply_settings_payload(self, payload: dict) -> tuple[int, dict]:
        if not isinstance(payload, dict):
            return (400, {"ok": False, "error": "Settings payload must be a JSON object"})

        launcher_updates: dict = {}
        overlay_updates: dict = {}

        if "launcher" in payload:
            if not isinstance(payload["launcher"], dict):
                return (400, {"ok": False, "error": "'launcher' must be a JSON object"})
            launcher_updates.update(payload["launcher"])
        if "overlay" in payload:
            if not isinstance(payload["overlay"], dict):
                return (400, {"ok": False, "error": "'overlay' must be a JSON object"})
            overlay_updates.update(payload["overlay"])

        for k, v in payload.items():
            if k in ("launcher", "overlay"):
                continue
            if k in ("insecure", "extra_args", "allow_raw_netcon"):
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
            elif k == "allow_raw_netcon":
                errors.append("'allow_raw_netcon' can only be configured manually in launcher_config.json.")
            else:
                errors.append(f"Unknown launcher setting: {k}")

        clean_overlay, ov_errors = validate_overlay_cfg_updates(overlay_updates)
        errors.extend(ov_errors)
        if errors:
            return (400, {"ok": False, "errors": errors})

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
                    return (400, {"ok": False, "errors": apply_errs})
            else:
                ov_cfg = load_overlay_cfg_file()
                ov_cfg.update(clean_overlay)
                save_overlay_cfg_file(ov_cfg)
                if "radar_enabled" in clean_overlay:
                    self.netcon.set_auto_hide_radar(bool(clean_overlay["radar_enabled"]))

        return (200, self._current_settings_payload())

    def _apply_remote_lock(self, opts: dict) -> tuple[bool, str]:
        if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
            return (False, "No demo loaded")

        enabled = opts.get("enabled", True)
        if not isinstance(enabled, bool):
            return (False, "'enabled' must be a boolean")

        ov_updates: dict = {}
        for k in (
            "player_lock_delay",
            "player_lock_round_lead",
            "player_lock_save_skip",
            "player_lock_enemy_save_skip",
            "halftime_skip",
        ):
            if k in opts:
                ov_updates[k] = opts[k]
        if "death_delay" in opts:
            ov_updates["player_lock_delay"] = opts["death_delay"]
        if "round_lead" in opts:
            ov_updates["player_lock_round_lead"] = opts["round_lead"]
        if "save_skip" in opts:
            ov_updates["player_lock_save_skip"] = opts["save_skip"]
        if "enemy_save_skip" in opts:
            ov_updates["player_lock_enemy_save_skip"] = opts["enemy_save_skip"]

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
        now = time.monotonic()
        with self.sync_state.lock:
            gsi_ok = self.sync_state.gsi_connected and (now - self.sync_state.gsi_last_ts < 5.0)
            netcon_ok = self.sync_state.netcon_connected
            activity = self.sync_state.activity
            gsi_phase = self.sync_state.gsi_phase
            gsi_phase_ends_in = self.sync_state.gsi_phase_ends_in
            observed_sid = self.sync_state.observed_steamid

        returned_to_menu = bool(
            self._ever_watched_current_demo
            and self._watch_state == "connected"
            and gsi_ok
            and activity == "menu"
        )

        cs_rect = find_cs2_client_rect()
        overlay_visible = bool(
            self.overlay is not None
            and (
                self.overlay.isVisible()
                or any(
                    c.isVisible()
                    for c in (
                        self.overlay.keystroke_overlay,
                        self.overlay.strafe_overlay,
                        self.overlay.flash_overlay,
                        self.overlay.voice_overlay,
                        self.overlay.next_round_overlay,
                        self.overlay.nade_chat_overlay,
                    )
                )
            )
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
                "running": _is_cs2_running(),
                "gsi_connected": bool(gsi_ok),
                "netcon_connected": bool(netcon_ok),
                "activity": activity,
                "gsi_phase": gsi_phase,
                "gsi_phase_ends_in": round(float(gsi_phase_ends_in), 2) if gsi_phase_ends_in >= 0.0 else None,
                "observed_steamid": observed_sid,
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
            status["playback"] = None
            status["player_lock"] = None
            status["voice"] = None
        else:
            status["demo"] = None
            status["playback"] = None
            status["player_lock"] = None
            status["voice"] = None
        return status

    def _dispatch_api_request(self, method: str, path: str, query: dict, payload: dict) -> tuple[int, dict]:
        if path == "/status" and method == "GET":
            return (200, self._build_status_payload())

        if path == "/settings":
            if method == "GET":
                return (200, self._current_settings_payload())
            if method in ("POST", "PATCH", "PUT"):
                return self._apply_settings_payload(payload)
            return (405, {"ok": False, "error": f"Method {method} not allowed on /settings"})

        if path == "/settings/reset_layout" and method == "POST":
            if self.overlay is not None:
                self.overlay.reset_hud_layout()
            else:
                ov_cfg = load_overlay_cfg_file()
                ov_cfg.update(DEFAULT_HUD_LAYOUT_CFG)
                save_overlay_cfg_file(ov_cfg)
            return (200, self._current_settings_payload())

        if path == "/control" and method == "POST":
            return self._handle_control_action(payload)

        return (404, {"ok": False, "error": f"Unknown endpoint: {method} {path}"})

    def _handle_control_action(self, payload: dict) -> tuple[int, dict]:
        action = str(payload.get("action") or "").strip()
        if not action:
            return (400, {"ok": False, "error": "Missing 'action'"})

        if action == "load":
            demo_raw = payload.get("demo")
            if not demo_raw:
                return (400, {"ok": False, "error": "Missing 'demo' path"})
            p = Path(str(demo_raw))
            if not p.exists() or not p.is_file():
                return (404, {"ok": False, "error": f"Demo file not found: {demo_raw}"})
            if not p.name.lower().endswith((".dem", ".zst", ".zip")):
                return (400, {"ok": False, "error": "Unsupported file type (expected .dem, .dem.zst, or .zip)"})
            watch = bool(payload.get("watch", False))
            minimize = bool(payload.get("minimize", False))
            lock_q = payload.get("lock_player")
            self._pending_remote_watch = (
                {"lock_player": str(lock_q).strip() if lock_q else None, "minimize": minimize}
                if watch
                else None
            )
            self.load_demo(p)
            if minimize:
                self.showMinimized()
            elif not watch and payload.get("focus", True):
                self.showNormal()
                self.raise_()
                self.activateWindow()
            return (200, {"ok": True, "action": "load", "demo": str(p), "queued_watch": watch})

        if action == "watch":
            minimize = bool(payload.get("minimize", False))
            lock_q = payload.get("lock_player")
            if self.drop_banner._parsing:
                self._pending_remote_watch = {
                    "lock_player": str(lock_q).strip() if lock_q else None,
                    "minimize": minimize,
                }
                return (200, {"ok": True, "action": "watch", "queued": True})
            if self._ready_assets is None or self._ready_raw_dem is None:
                return (409, {"ok": False, "error": "No demo loaded"})
            if minimize:
                self.showMinimized()
            if lock_q:
                ok_lock, err_lock = self._apply_remote_lock({"enabled": True, "player": str(lock_q)})
                if not ok_lock:
                    return (404, {"ok": False, "error": err_lock})
            ok, detail = self._start_watch()
            if not ok:
                return (409, {"ok": False, "error": detail})
            return (200, {"ok": True, "action": "watch", "mode": detail})

        if action == "lock_player":
            ok, err = self._apply_remote_lock(payload)
            if not ok:
                status_code = 404 if err.startswith("Player not found") else 400
                if err == "No demo loaded":
                    status_code = 409
                return (status_code, {"ok": False, "error": err})
            return (200, {"ok": True, "player_lock": self.overlay.get_status_snapshot()["player_lock"]})

        if action == "jump_round":
            if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
                return (409, {"ok": False, "error": "No demo loaded"})
            if "round" in payload:
                try:
                    r_num = int(payload["round"])
                except (TypeError, ValueError):
                    return (400, {"ok": False, "error": "'round' must be an integer"})
                res = self.overlay.jump_to_round(r_num)
            else:
                try:
                    delta = int(payload.get("delta", 1))
                except (TypeError, ValueError):
                    return (400, {"ok": False, "error": "'delta' must be an integer"})
                res = self.overlay.jump_locked_round(delta)
            if res is None:
                return (409, {"ok": False, "error": "Demo has no rounds"})
            self.overlay.settings_win.refresh_info()
            return (200, {"ok": True, "round": res[0], "total_rounds": res[1]})

        if action == "jump_kill":
            if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
                return (409, {"ok": False, "error": "No demo loaded"})
            try:
                delta = int(payload.get("delta", 1))
            except (TypeError, ValueError):
                return (400, {"ok": False, "error": "'delta' must be an integer"})
            res = self.overlay.jump_locked_kill(delta)
            if res is None:
                return (409, {"ok": False, "error": "No matching kill available (check player lock)"})
            self.overlay.settings_win.refresh_info()
            return (200, {"ok": True, "kill": res[0], "total_kills": res[1]})

        if action == "jump_tick":
            if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
                return (409, {"ok": False, "error": "No demo loaded"})
            try:
                tick = int(payload["tick"])
            except (KeyError, TypeError, ValueError):
                return (400, {"ok": False, "error": "'tick' must be an integer"})
            if tick < 1:
                return (400, {"ok": False, "error": "'tick' must be >= 1"})
            self.overlay._jump_locked_to(tick)
            return (200, {"ok": True, "tick": tick})

        if action in ("pause", "resume"):
            cmd = "demo_pause" if action == "pause" else "demo_resume"
            if not self.netcon.send_cmd(cmd):
                return (409, {"ok": False, "error": "CS2 netcon is not connected"})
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

        if action == "timescale":
            try:
                val = float(payload["value"])
            except (KeyError, TypeError, ValueError):
                return (400, {"ok": False, "error": "'value' must be a number"})
            clamped = max(0.1, min(10.0, val))
            if not self.netcon.send_cmd(f"demo_timescale {clamped:g}"):
                return (409, {"ok": False, "error": "CS2 netcon is not connected"})
            return (200, {"ok": True, "value": clamped})

        if action in ("set_enemies", "toggle_enemies"):
            if not self._ensure_overlay_for_settings() or self.overlay is None:
                return (409, {"ok": False, "error": "Overlay not initialized"})
            if action == "set_enemies":
                if "visible" not in payload or not isinstance(payload["visible"], bool):
                    return (400, {"ok": False, "error": "'visible' must be a boolean"})
                self.overlay.pov_mode = not bool(payload["visible"])
            else:
                self.overlay.pov_mode = not self.overlay.pov_mode
            self.overlay.settings_win.refresh_labels()
            self.overlay.update()
            return (200, {"ok": True, "enemies_visible": not self.overlay.pov_mode})

        if action == "voice":
            if not self._ensure_overlay_for_settings() or self.overlay is None:
                return (409, {"ok": False, "error": "Overlay not initialized"})
            cfg_updates: dict = {}
            for src_k, dst_k in (
                ("mode", "voice_mode"),
                ("hud_enabled", "voice_hud_enabled"),
                ("enemy_reaction", "voice_enemy_reaction"),
                ("enemy_reaction_sec", "voice_enemy_reaction_sec"),
            ):
                if src_k in payload:
                    cfg_updates[dst_k] = payload[src_k]
            if cfg_updates:
                _, errs = self.overlay.apply_settings(cfg_updates)
                if errs:
                    return (400, {"ok": False, "errors": errs})

            def _as_list(v) -> list[str]:
                if v is None:
                    return []
                if isinstance(v, list):
                    return [str(x) for x in v]
                return [str(v)]

            player_ops: list[tuple[str, bool | None, bool | None]] = []
            for q in _as_list(payload.get("mute")):
                player_ops.append((q, True, None))
            for q in _as_list(payload.get("unmute")):
                player_ops.append((q, False, None))
            for q in _as_list(payload.get("solo")):
                player_ops.append((q, None, True))
            for q in _as_list(payload.get("unsolo")):
                player_ops.append((q, None, False))
            for q, _, _ in player_ops:
                if self.overlay.resolve_player(q) is None:
                    return (404, {"ok": False, "error": f"Player not found: {q}"})

            if payload.get("clear_mixer"):
                self.overlay.clear_voice_mixer()
            for q, m, s in player_ops:
                self.overlay.set_voice_player_state(q, mute=m, solo=s)
            return (200, {"ok": True, "voice": self.overlay.get_status_snapshot()["voice"]})

        if action == "cancel_skip":
            if self.overlay is None:
                return (409, {"ok": False, "error": "Overlay not initialized"})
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

        if action == "skip_now":
            if self.overlay is None:
                return (409, {"ok": False, "error": "Overlay not initialized"})
            self.overlay.skip_death_wait_now()
            return (200, {"ok": True})

        if action == "reset_layout":
            if self.overlay is not None:
                self.overlay.reset_hud_layout()
            else:
                ov_cfg = load_overlay_cfg_file()
                ov_cfg.update(DEFAULT_HUD_LAYOUT_CFG)
                save_overlay_cfg_file(ov_cfg)
            return (200, self._current_settings_payload())

        if action == "netcon":
            if not self._allow_raw_netcon:
                return (
                    403,
                    {
                        "ok": False,
                        "error": 'Raw netcon is disabled. Set "allow_raw_netcon": true in launcher_config.json and restart TruePOV to enable.',
                    },
                )
            cmd = str(payload.get("cmd") or "").strip()
            if not cmd:
                return (400, {"ok": False, "error": "Missing 'cmd'"})
            if not self.netcon.send_cmd(cmd):
                return (409, {"ok": False, "error": "CS2 netcon is not connected"})
            return (200, {"ok": True, "cmd": cmd})

        if action == "disconnect":
            if self.overlay is not None and self.overlay._lock_enabled:
                self.netcon.send_cmd("spec_lock_to_accountid 0")
            self.netcon.restore_radar()
            self.netcon.restore_voice()
            if not self.netcon.send_cmd("disconnect"):
                return (409, {"ok": False, "error": "CS2 netcon is not connected"})
            return (200, {"ok": True, "action": "disconnect"})

        if action == "quit_cs2":
            if self.overlay is not None and self.overlay._lock_enabled:
                self.netcon.send_cmd("spec_lock_to_accountid 0")
            self.netcon.restore_radar()
            self.netcon.restore_voice()
            if not self.netcon.send_cmd("quit"):
                return (409, {"ok": False, "error": "CS2 netcon is not connected"})
            return (200, {"ok": True, "action": "quit_cs2"})

        if action in ("focus", "restore"):
            self.showNormal()
            self.raise_()
            self.activateWindow()
            return (200, {"ok": True, "action": action})

        if action == "minimize":
            self.showMinimized()
            return (200, {"ok": True, "action": "minimize"})

        if action == "quit":
            QTimer.singleShot(50, self.close)
            return (200, {"ok": True, "action": "quit"})

        return (400, {"ok": False, "error": f"Unknown action: {action}"})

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
        self.resize(self.width(), max(self.height(), self.sizeHint().height()))

    def _dismiss_update_banner(self):
        self.update_banner.setVisible(False)
        QTimer.singleShot(0, lambda: self.resize(self.width(), self.sizeHint().height()))

    def closeEvent(self, event):
        self._closing = True
        self._status_timer.stop()
        if self.overlay is not None and self.overlay._lock_enabled:
            self.netcon.send_cmd("spec_lock_to_accountid 0")
        self.netcon.stop_and_restore()
        if self.gsi_server is not None:
            threading.Thread(target=self.gsi_server.shutdown, daemon=True).start()
        if self.obs_server is not None:
            self.obs_server.stop()
        if self.overlay is not None:
            self.overlay.quit_overlay()
        try:
            if API_TOKEN_PATH.is_file() and API_TOKEN_PATH.read_text(encoding="utf-8") == self._api_token:
                API_TOKEN_PATH.unlink()
        except OSError:
            pass
        QApplication.quit()
        super().closeEvent(event)


def _forward_to_running_instance(init_demo: Path | None) -> bool:
    try:
        token = API_TOKEN_PATH.read_text(encoding="utf-8").strip() if API_TOKEN_PATH.is_file() else ""
    except OSError:
        token = ""
    if not token:
        return False
    payload = {"action": "load", "demo": str(init_demo.resolve())} if init_demo else {"action": "focus"}
    req = urllib.request.Request(
        f"http://127.0.0.1:{GSI_PORT}/control",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def main():
    configure_runtime_stability()
    init_demo = Path(sys.argv[1]) if len(sys.argv) > 1 and Path(sys.argv[1]).exists() else None
    if _forward_to_running_instance(init_demo):
        return
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app_icon = _load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    app.setStyle(_FastTooltipStyle(app.style()))
    win = LauncherWindow(init_demo)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
