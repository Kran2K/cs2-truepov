from __future__ import annotations

import ctypes
import json
import os
import secrets
import sys
import threading
import webbrowser
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from tools.demo_extractor import cancel_all_c4_extractors, find_cs2_dir
from tools.web_overlay_server import WEB_OVERLAY_PORT, start_web_overlay_server
from truepov.config import (
    LOCAL_HTTP_PORT,
    _coerce_bool,
    atomic_write_text,
    get_app_dir,
    load_overlay_cfg_file,
)
from truepov.http_server import EventBroadcaster, start_local_http_server
from truepov.i18n import (
    DEFAULT_LANGUAGE,
    SUPPORTED_LANGUAGES,
    get_language,
    normalize_language,
    register_language_listener,
    set_language,
    t,
    ui_font_css,
    ui_font_families,
    unregister_language_listener,
)
from truepov.launcher_api import LauncherApiMixin
from truepov.launcher_core import (
    UPDATE_DOWNLOAD_URL,
    _fetch_latest_release_tag,
    _is_demo_filename,
    _is_newer_version,
    _parse_cli_args,
    _parse_version,
    _send_control_request,
    forward_to_running_instance,
    get_app_version,
    get_app_version_fast,
    install_gsi_cfg,
)
from truepov.models import SyncState
from truepov.netcon import NetconWorker
from truepov.overlay import TruePovOverlay
from truepov.ui_theme import (
    DarkCheckBox,
    FastTooltipStyle,
    STATUS_ERROR,
    STATUS_WARN,
    StyledComboBox,
    block_signals,
    build_launcher_qss,
)
from truepov.watch_controller import WatchControllerMixin
from truepov.win32 import _sync_interactive_cursor, configure_runtime_stability, enable_dark_titlebar

APP_DIR = get_app_dir()
MAPS_DIR = APP_DIR / "maps"
LAUNCHER_CFG_PATH = APP_DIR / "launcher_config.json"
API_TOKEN_PATH = APP_DIR / "api_token"
API_INFO_PATH = APP_DIR / "api_info.json"
_STATUS_COLOR = "#8c96a6"
_WARN_COLOR = STATUS_WARN
_ERROR_COLOR = STATUS_ERROR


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


def ensure_gsi_installed(cs2_dir: Path | None = None):
    target_dir = cs2_dir or find_cs2_dir()
    if target_dir is None:
        return
    install_gsi_cfg(target_dir)


def _banner_font(pixel_size: int, weight: QFont.Weight | None = None) -> QFont:
    font = QFont()
    font.setFamilies(ui_font_families())
    font.setPixelSize(pixel_size)
    if weight is not None:
        font.setWeight(weight)
    return font


class DemoDropBanner(QWidget):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(96)
        self._idle = True
        self._title = t("launcher.drop_idle_title")
        self._subtitle = t("launcher.drop_idle_subtitle")
        self._match_line = ""
        self._bg_pixmap: QPixmap | None = None
        self._drag_active = False
        self._hovered = False
        self._parsing = False
        self._progress = 0
        self._is_error = False
        self._raw_error = ""
        self._copied_error = False
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.setInterval(1500)
        self._copy_reset_timer.timeout.connect(self._clear_copied_hint)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(t("launcher.drop_idle_tooltip"))

    def _is_idle(self) -> bool:
        return bool(self._idle and not self._parsing and not self._is_error)

    def retranslate(self):
        if self._is_idle():
            self._title = t("launcher.drop_idle_title")
            self._subtitle = t("launcher.drop_idle_subtitle")
            self.setToolTip(t("launcher.drop_idle_tooltip"))
        elif self._is_error:
            self.setToolTip(f"{self._title}\n{t('launcher.error_copy_hint')}")
        self.update()

    def _clear_copied_hint(self):
        if self._copied_error:
            self._copied_error = False
            self.update()

    def set_drag_active(self, active: bool):
        if self._drag_active != active:
            self._drag_active = active
            self.update()

    def set_parsing(self, filename: str, pct: int = 0):
        self._idle = False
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
        self._idle = False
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
            self.setToolTip(f"{title}\n{t('launcher.error_copy_hint')}")
        else:
            self.unsetCursor()
            tip_parts = [p for p in (title, match_line, subtitle) if p]
            self.setToolTip("\n".join(tip_parts))
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        if self._is_idle() or self._is_error:
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        if self._is_idle() or self._is_error:
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self._is_error and self._raw_error:
                cb = QApplication.clipboard()
                if cb is not None:
                    cb.setText(self._raw_error)
                self._copied_error = True
                self._copy_reset_timer.start()
                self.update()
                event.accept()
                return
            if self._is_idle():
                self.clicked.emit()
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

        is_idle = self._is_idle()
        if self._bg_pixmap is not None and not self._bg_pixmap.isNull():
            pw, ph = float(self._bg_pixmap.width()), float(self._bg_pixmap.height())
            scale = max(w / max(1.0, pw), h / max(1.0, ph))
            sw, sh = w / scale, h / scale
            sx, sy = (pw - sw) * 0.5, (ph - sh) * 0.5
            painter.drawPixmap(QRectF(0.0, 0.0, w, h), self._bg_pixmap, QRectF(sx, sy, sw, sh))

            grad = QLinearGradient(0.0, 0.0, 0.0, h)
            grad.setColorAt(0.0, QColor(10, 12, 16, 165))
            grad.setColorAt(1.0, QColor(10, 12, 16, 215))
            painter.fillRect(QRectF(0.0, 0.0, w, h), grad)
        else:
            bg_col = QColor("#1d2128") if (is_idle and self._hovered) else QColor("#191c22")
            painter.fillRect(QRectF(0.0, 0.0, w, h), bg_col)
            if self._parsing and self._progress > 0:
                fill_w = w * (self._progress / 100.0)
                painter.fillRect(QRectF(0.0, 0.0, fill_w, h), QColor(51, 93, 138, 65))
                painter.fillRect(QRectF(0.0, h - 2.0, fill_w, 2.0), QColor(72, 123, 176, 215))

        painter.setClipping(False)
        if self._is_error:
            border_col = QColor("#a6464f") if self._hovered else QColor("#8a3a42")
            pen = QPen(border_col, 1.4)
        elif self._drag_active:
            pen = QPen(QColor("#5b93cc"), 1.5)
        elif is_idle:
            pen = QPen(QColor("#487bb0") if self._hovered else QColor("#323844"), 1.15, Qt.DashLine)
        else:
            pen = QPen(QColor("#2c323d"), 1.0)
        painter.setPen(pen)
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
                Qt.AlignCenter | Qt.TextWordWrap | Qt.TextWrapAnywhere,
                self._title,
            )
            hint = t("launcher.error_copied_hint") if self._copied_error else t("launcher.error_copy_hint")
            draw_line(_banner_font(10), "#b88a8e", h - 24.0, 16.0, hint)
            return

        if self._parsing:
            draw_line(_banner_font(13, QFont.DemiBold), "#f0f4f8", mid - 22.0, 22.0, self._title, elide=True)
            draw_line(_banner_font(11), "#b8c6d8", mid + 2.0, 20.0, t("launcher.parsing_progress", pct=self._progress))
            return

        if self._match_line:
            draw_line(_banner_font(11), "#9aa4b2", mid - 30.0, 18.0, self._title, elide=True)
            draw_line(_banner_font(14, QFont.DemiBold), "#f4f7fb", mid - 10.0, 22.0, self._match_line, elide=True)
            draw_line(_banner_font(11), "#b8c6d8", mid + 14.0, 18.0, self._subtitle, elide=True, elide_mode=Qt.ElideRight)
            return

        if is_idle:
            title_col = "#dbe4f0" if self._hovered else "#b8c2d0"
            draw_line(_banner_font(12, QFont.DemiBold), title_col, mid - 18.0, 20.0, self._title, elide=True)
            draw_line(_banner_font(10), "#788291", mid + 4.0, 16.0, self._subtitle, elide=True)
        elif self._subtitle:
            draw_line(_banner_font(13, QFont.DemiBold), "#f0f4f8", mid - 22.0, 22.0, self._title, elide=True)
            draw_line(_banner_font(11), "#b8c2d0", mid + 2.0, 20.0, self._subtitle, elide=True, elide_mode=Qt.ElideRight)
        else:
            draw_line(_banner_font(12, QFont.DemiBold), "#f0f4f8", 0.0, h, self._title, elide=True)


class LauncherWindow(WatchControllerMixin, LauncherApiMixin, QWidget):
    demo_parsed = Signal(int, object, str, str)
    parse_progress = Signal(int, int)
    parse_error = Signal(int, str)
    watch_finished = Signal(int, bool, str)
    version_loaded = Signal(str)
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
        if app is not None and not isinstance(app.style(), FastTooltipStyle):
            app.setStyle(FastTooltipStyle(app.style()))

        self.setAcceptDrops(True)
        self.setWindowTitle("TruePOV")
        enable_dark_titlebar(int(self.winId()))
        icon = app.windowIcon() if app is not None and not app.windowIcon().isNull() else _load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setMinimumWidth(420)
        self.cfg = {
            "insecure": True,
            "extra_args": "",
            "last_demo_dir": "",
            "language": DEFAULT_LANGUAGE,
        }
        self._allow_raw_netcon = False
        self._allow_extra_args = False
        if LAUNCHER_CFG_PATH.exists():
            try:
                loaded = json.loads(LAUNCHER_CFG_PATH.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    self.cfg["insecure"] = _coerce_bool(loaded.get("insecure", True), True)
                    raw_extra = loaded.get("extra_args", "")
                    self.cfg["extra_args"] = raw_extra if isinstance(raw_extra, str) else ""
                    raw_dir = loaded.get("last_demo_dir", "")
                    self.cfg["last_demo_dir"] = raw_dir if isinstance(raw_dir, str) else ""
                    self.cfg["language"] = normalize_language(loaded.get("language", DEFAULT_LANGUAGE))
                    self._allow_raw_netcon = loaded.get("allow_raw_netcon") is True
                    self._allow_extra_args = loaded.get("allow_extra_args") is True
            except (OSError, ValueError):
                pass
        set_language(str(self.cfg["language"]))

        self._base_qss = build_launcher_qss()
        self.setStyleSheet(self._base_qss.replace('"Segoe UI", sans-serif', ui_font_css()))

        self._api_token = secrets.token_urlsafe(32)
        self._owns_api_files = False

        self.sync_state = SyncState()
        self.event_bus = EventBroadcaster()
        self._event_prev: dict[str, object] = {}
        self._api_request.connect(self._on_api_request, Qt.QueuedConnection)
        startup_warning_key: tuple[str, dict] | None = None
        try:
            self.http_server = start_local_http_server(
                self.sync_state,
                api_handler=self._handle_http_api,
                api_token=self._api_token,
                event_broadcaster=self.event_bus,
            )
        except OSError:
            self.http_server = None
            startup_warning_key = ("launcher.status.port_in_use", {"port": LOCAL_HTTP_PORT})
        try:
            self._web_overlay_port = int(load_overlay_cfg_file().get("web_overlay_port", WEB_OVERLAY_PORT))
        except (TypeError, ValueError):
            self._web_overlay_port = WEB_OVERLAY_PORT
        self.web_overlay_server = start_web_overlay_server(port=self._web_overlay_port)
        if self.http_server is not None:
            self._owns_api_files = True
            try:
                atomic_write_text(API_TOKEN_PATH, self._api_token)
            except OSError:
                pass
            self._write_api_info()
        self.netcon = NetconWorker(self.sync_state, auto_cvars=True)
        self.netcon.start()
        self.overlay: TruePovOverlay | None = None
        self._load_gen = 0
        self._parse_cancel_event: threading.Event | None = None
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
        self._status_full_text = t("launcher.status.ready")
        self._status_spec: tuple[str, dict, str] | None = ("launcher.status.ready", {}, _STATUS_COLOR)
        self._latest_update_tag: str | None = None
        self._last_edit_mode_active: bool | None = None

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
        self.dl_btn = QPushButton(t("launcher.download"))
        self.dl_btn.setObjectName("updateDownloadBtn")
        self.dl_btn.setAutoDefault(True)
        self.dl_btn.setCursor(Qt.PointingHandCursor)
        self.dl_btn.setToolTip(t("launcher.download_tooltip"))
        self.dl_btn.clicked.connect(lambda: webbrowser.open(UPDATE_DOWNLOAD_URL))
        banner_row.addWidget(self.dl_btn)
        self.dismiss_btn = QPushButton("×")
        self.dismiss_btn.setObjectName("updateDismissBtn")
        self.dismiss_btn.setAutoDefault(True)
        self.dismiss_btn.setFixedSize(20, 20)
        self.dismiss_btn.setCursor(Qt.PointingHandCursor)
        self.dismiss_btn.setToolTip(t("launcher.dismiss"))
        self.dismiss_btn.clicked.connect(self._dismiss_update_banner)
        banner_row.addWidget(self.dismiss_btn)
        self.update_banner.setVisible(False)
        root.addWidget(self.update_banner)

        self.drop_banner = DemoDropBanner(self)
        self.drop_banner.clicked.connect(self._pick_file)
        root.addWidget(self.drop_banner)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.pick_btn = QPushButton(t("launcher.open_demo"))
        self.pick_btn.setProperty("class", "sec")
        self.pick_btn.setAutoDefault(True)
        self.pick_btn.setCursor(Qt.PointingHandCursor)
        self.pick_btn.setToolTip(t("launcher.open_demo_tooltip"))
        self.pick_btn.clicked.connect(self._pick_file)
        btn_row.addWidget(self.pick_btn)

        self.watch_btn = QPushButton(t("launcher.watch"))
        self.watch_btn.setAutoDefault(True)
        self.watch_btn.setCursor(Qt.PointingHandCursor)
        self.watch_btn.setToolTip(t("launcher.watch_tooltip"))
        self.watch_btn.setEnabled(False)
        self.watch_btn.installEventFilter(self)
        _sync_interactive_cursor(self.watch_btn)
        self.watch_btn.clicked.connect(self._on_watch_clicked)
        btn_row.addWidget(self.watch_btn)

        self.settings_btn = QPushButton(t("launcher.settings"))
        self.settings_btn.setProperty("class", "sec")
        self.settings_btn.setAutoDefault(True)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip(t("launcher.settings_tooltip"))
        self.settings_btn.setEnabled(True)
        self.settings_btn.clicked.connect(self._toggle_overlay_settings)
        btn_row.addWidget(self.settings_btn)
        root.addLayout(btn_row)

        opt_row = QHBoxLayout()
        opt_row.setSpacing(8)
        self.chk_insecure = DarkCheckBox("-insecure")
        self.chk_insecure.setChecked(bool(self.cfg["insecure"]))
        self.chk_insecure.setToolTip(t("launcher.insecure_tooltip"))
        self.chk_insecure.toggled.connect(lambda v: self._save_launcher_cfg("insecure", bool(v)))
        opt_row.addWidget(self.chk_insecure)

        opt_row.addSpacing(4)
        self.lbl_args = QLabel(t("launcher.args_label"))
        self.lbl_args.setStyleSheet("color: #9aa4b2;")
        opt_row.addWidget(self.lbl_args)
        self.args_edit = QLineEdit(self.cfg["extra_args"])
        self.args_edit.setAcceptDrops(False)
        self.args_edit.setPlaceholderText("-novid +exec autoexec")
        self.args_edit.setToolTip(t("launcher.args_tooltip"))
        self.lbl_args.setBuddy(self.args_edit)
        self.args_edit.editingFinished.connect(
            lambda: self._save_launcher_cfg("extra_args", self.args_edit.text().strip())
        )
        self.args_edit.returnPressed.connect(self.args_edit.clearFocus)
        opt_row.addWidget(self.args_edit, 1)
        root.addLayout(opt_row)

        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 2, 0, 0)
        footer_row.setSpacing(8)
        self.version_lbl = QLabel(self._app_version or "dev")
        self.version_lbl.setStyleSheet("color: #636b78; font-size: 11px;")
        footer_row.addWidget(self.version_lbl)
        self.lang_combo = StyledComboBox()
        self.lang_combo.setObjectName("langCombo")
        self.lang_combo.setSizeAdjustPolicy(StyledComboBox.AdjustToContents)
        self.lang_combo.setToolTip(t("launcher.language_tooltip"))
        for code, native_name in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(native_name, code)
        lang_idx = self.lang_combo.findData(get_language())
        if lang_idx >= 0:
            self.lang_combo.setCurrentIndex(lang_idx)
        self.lang_combo.currentIndexChanged.connect(self._on_lang_combo_changed)
        footer_row.addWidget(self.lang_combo)
        self.status_lbl = QLabel(t("launcher.status.ready"))
        self.status_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status_lbl.setStyleSheet(f"color: {_STATUS_COLOR}; font-size: 11px;")
        footer_row.addWidget(self.status_lbl, 1)
        root.addLayout(footer_row)

        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._pick_file)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self._toggle_overlay_settings)

        self.demo_parsed.connect(self._on_demo_ready)
        self.parse_progress.connect(self._on_parse_progress)
        self.parse_error.connect(self._on_parse_error)
        self.watch_finished.connect(self._on_watch_finished)
        self.version_loaded.connect(self._on_version_loaded)
        self.update_available.connect(self._on_update_available)
        register_language_listener(self._on_language_changed)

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
        if startup_warning_key:
            self._set_status_key(startup_warning_key[0], _WARN_COLOR, **startup_warning_key[1])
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

    def _configured_web_overlay_url(self) -> str:
        if self.web_overlay_server is not None:
            return self.web_overlay_server.url
        port = int(getattr(self, "_web_overlay_port", WEB_OVERLAY_PORT))
        return f"http://127.0.0.1:{port}"

    def _set_web_overlay_port(self, port: int) -> bool:
        target = int(port)
        if self.web_overlay_server is not None and int(self.web_overlay_server.port) == target:
            self._web_overlay_port = target
            return True
        new_srv = start_web_overlay_server(port=target)
        if new_srv is None:
            return False
        old_srv = self.web_overlay_server
        self.web_overlay_server = new_srv
        self._web_overlay_port = int(new_srv.port)
        if old_srv is not None:
            old_srv.stop()
        if self.overlay is not None:
            self.overlay.web_overlay_server = new_srv
            self.overlay._web_overlay_last_vmask = 0
            self.overlay._web_overlay_next_push_ts = 0.0
            self.overlay._radar_web_captured_rgba = None
            self.overlay._web_overlay_layer_sigs.clear()
        self._write_api_info()
        return True

    def _write_api_info(self):
        if self.http_server is None:
            return
        api_port = int(self.http_server.server_port)
        web_url = self._configured_web_overlay_url()
        info = {
            "pid": os.getpid(),
            "version": self._app_version or "dev",
            "api_url": f"http://127.0.0.1:{api_port}",
            "api_port": api_port,
            "web_overlay_url": web_url,
            "web_overlay_setup_url": f"{web_url}/setup",
            "token_path": str(API_TOKEN_PATH),
        }
        try:
            atomic_write_text(API_INFO_PATH, json.dumps(info, indent=2))
        except OSError:
            pass

    def _safe_emit(self, signal, *args):
        if getattr(self, "_closing", False):
            return
        try:
            signal.emit(*args)
        except RuntimeError:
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
                self._safe_emit(self.version_loaded, ver)

        threading.Thread(target=worker, daemon=True).start()

    def _on_version_loaded(self, ver: str):
        if self._closing or not ver:
            return
        self._app_version = ver
        self._write_api_info()
        self.version_lbl.setText(ver)
        self.version_lbl.adjustSize()
        if self.layout() is not None:
            self.layout().activate()
        self._refresh_status_elision()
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
            self._set_status_key("launcher.status.save_cfg_failed", _WARN_COLOR)

    def _on_lang_combo_changed(self, idx: int):
        code = self.lang_combo.itemData(idx)
        if isinstance(code, str) and code:
            self._set_language(code)

    def _set_language(self, code: str, *, emit_event: bool = True):
        norm = normalize_language(code)
        changed = str(self.cfg.get("language", DEFAULT_LANGUAGE)) != norm
        if changed:
            self._save_launcher_cfg("language", norm)
        prev_lang = get_language()
        set_language(norm)
        if prev_lang == norm:
            self._on_language_changed(norm)
        if changed and emit_event:
            self._emit_settings_changed()

    def _on_language_changed(self, code: str):
        if self._closing:
            return
        self.setStyleSheet(self._base_qss.replace('"Segoe UI", sans-serif', ui_font_css(code)))
        lang_idx = self.lang_combo.findData(code)
        if lang_idx >= 0 and self.lang_combo.currentIndex() != lang_idx:
            with block_signals(self.lang_combo):
                self.lang_combo.setCurrentIndex(lang_idx)
        self.lang_combo.setToolTip(t("launcher.language_tooltip"))
        self.dl_btn.setText(t("launcher.download"))
        self.dl_btn.setToolTip(t("launcher.download_tooltip"))
        self.dismiss_btn.setToolTip(t("launcher.dismiss"))
        if self._latest_update_tag:
            self.update_lbl.setText(t("launcher.update_available", tag=self._latest_update_tag))
        self.pick_btn.setText(t("launcher.open_demo"))
        self.pick_btn.setToolTip(t("launcher.open_demo_tooltip"))
        self.watch_btn.setText(t("launcher.watch"))
        self.watch_btn.setToolTip(t("launcher.watch_tooltip"))
        self.settings_btn.setText(t("launcher.settings"))
        self.settings_btn.setToolTip(t("launcher.settings_tooltip"))
        self.chk_insecure.setToolTip(t("launcher.insecure_tooltip"))
        self.lbl_args.setText(t("launcher.args_label"))
        self.args_edit.setToolTip(t("launcher.args_tooltip"))
        self.drop_banner.retranslate()
        if self._status_spec is not None:
            s_key, s_kw, s_col = self._status_spec
            self._last_status_pair = None
            self._set_status(t(s_key, **s_kw), s_col, keep_spec=True)
        min_w = max(420, self.layout().sizeHint().width() if self.layout() is not None else 420)
        if self.minimumWidth() != min_w:
            self.setMinimumWidth(min_w)
        if self.width() < min_w:
            self.resize(min_w, self.height())
        self._sync_fixed_height()
        QTimer.singleShot(0, lambda: self._refresh_status_elision() if not self._closing else None)

    def _flush_args_edit(self):
        val = self.args_edit.text().strip()
        if val != str(self.cfg.get("extra_args", "")):
            self._save_launcher_cfg("extra_args", val)

    def _refresh_status_elision(self):
        avail = max(40, self.status_lbl.width())
        elided = QFontMetrics(self.status_lbl.font()).elidedText(self._status_full_text, Qt.ElideRight, avail)
        self.status_lbl.setText(elided)

    def _set_status(self, text: str, color: str = _STATUS_COLOR, *, keep_spec: bool = False):
        if not keep_spec:
            self._status_spec = None
        pair = (text, color)
        if self._last_status_pair == pair:
            return
        self._last_status_pair = pair
        self._status_full_text = text
        self.status_lbl.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.status_lbl.setToolTip(text)
        self._refresh_status_elision()

    def _set_status_key(self, key: str, color: str = _STATUS_COLOR, **kwargs: object):
        self._status_spec = (key, dict(kwargs), color)
        self._set_status(t(key, **kwargs), color, keep_spec=True)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.EnabledChange and watched is getattr(self, "watch_btn", None):
            try:
                _sync_interactive_cursor(self.watch_btn)
            except RuntimeError:
                pass
        return super().eventFilter(watched, event)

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
                if not u.isLocalFile():
                    continue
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
            if not u.isLocalFile():
                continue
            p = Path(u.toLocalFile())
            if p.is_file() and _is_demo_filename(p.name):
                event.acceptProposedAction()
                self.load_demo(p)
                return

    def _pick_file(self):
        start_dir = str(self.cfg.get("last_demo_dir", "") or "").strip()
        if not start_dir or not Path(start_dir).is_dir():
            if self._ready_input_path is not None and self._ready_input_path.parent.is_dir():
                start_dir = str(self._ready_input_path.parent)
            else:
                start_dir = str(APP_DIR)
        path, _ = QFileDialog.getOpenFileName(
            self,
            t("launcher.file_dialog_title"),
            start_dir,
            t("launcher.file_dialog_filter"),
        )
        if self._closing:
            return
        if path:
            p = Path(path)
            if not _is_demo_filename(p.name):
                self._set_status_key("launcher.status.unsupported_file", _WARN_COLOR)
                return
            if p.parent.is_dir():
                self._save_launcher_cfg("last_demo_dir", str(p.parent))
            self.load_demo(p)

    def _start_update_check(self):
        current = self._app_version

        def worker():
            latest = _fetch_latest_release_tag(current)
            if latest and not self._closing and _is_newer_version(current, latest):
                self._safe_emit(self.update_available, latest)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_available(self, latest_tag: str):
        if self._closing:
            return
        self._latest_update_tag = latest_tag
        self.update_lbl.setText(t("launcher.update_available", tag=latest_tag))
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
        if getattr(self, "_parse_cancel_event", None) is not None:
            self._parse_cancel_event.set()
        cancel_all_c4_extractors()
        unregister_language_listener(self._on_language_changed)
        self._flush_args_edit()
        self._status_timer.stop()
        self._release_spec_lock()
        self.netcon.stop_and_restore()
        if hasattr(self, "event_bus"):
            self.event_bus.close()
        if self.http_server is not None:
            srv = self.http_server

            def _close_http():
                try:
                    srv.shutdown()
                finally:
                    srv.server_close()

            threading.Thread(target=_close_http, daemon=True).start()
        if self.web_overlay_server is not None:
            self.web_overlay_server.stop()
        if getattr(self, "_owns_api_files", False):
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
            except (OSError, ValueError):
                pass

    def closeEvent(self, event):
        self._cleanup_resources()
        if self.overlay is not None:
            self.overlay.quit_overlay()
        QApplication.quit()
        super().closeEvent(event)


def _forward_to_running_instance(
    init_demo: Path | None,
    *,
    auto_watch: bool = False,
    lock_player: str | None = None,
    minimize: bool = False,
    preset: str | None = None,
) -> bool:
    return forward_to_running_instance(
        init_demo,
        auto_watch=auto_watch,
        lock_player=lock_player,
        minimize=minimize,
        preset=preset,
        token_path=API_TOKEN_PATH,
        info_path=API_INFO_PATH,
        send_fn=_send_control_request,
    )


def main():
    cli = _parse_cli_args(sys.argv[1:])
    init_demo: Path | None = None
    if cli.demo:
        demo_path = Path(cli.demo)
        if not demo_path.is_file() or not _is_demo_filename(demo_path.name):
            print(f"Invalid or missing demo file: {cli.demo}", file=sys.stderr)
            sys.exit(2)
        init_demo = demo_path
    if _forward_to_running_instance(
        init_demo,
        auto_watch=bool(cli.watch),
        lock_player=cli.lock_player,
        minimize=bool(cli.minimize),
        preset=cli.preset,
    ):
        return
    configure_runtime_stability()
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app_icon = _load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    app.setStyle(FastTooltipStyle(app.style()))
    win = LauncherWindow(
        init_demo,
        auto_watch=bool(cli.watch),
        lock_player=cli.lock_player,
        start_minimized=bool(cli.minimize),
        initial_preset=cli.preset,
    )
    if not cli.minimize:
        win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
