from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import faulthandler
import gc
import os
import sys
import threading
import time
import traceback
from datetime import datetime

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from truepov.config import (
    BASE_DIR,
    GWL_EXSTYLE,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
)

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

MONITOR_DEFAULTTONEAREST = 2
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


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
user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFOEXW)]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL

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
_cached_cs2_hwnd: int | None = None
_last_hwnd_enum_ts: float = -1e9
_MIN_CS2_CLIENT_W = 320
_MIN_CS2_CLIENT_H = 240


def _sync_interactive_cursor(widget: QWidget):
    widget.setCursor(Qt.PointingHandCursor if widget.isEnabled() else Qt.ArrowCursor)


def enable_dark_titlebar(hwnd: int) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        val = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (Win11 / Win10 1903+)
            res = dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                ctypes.c_uint(attr),
                ctypes.byref(val),
                ctypes.sizeof(val),
            )
            if res == 0:
                return
    except Exception:
        pass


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

        orig_thread_excepthook = threading.excepthook

        def _logging_thread_excepthook(args):
            try:
                if _crash_log_file is not None and not _crash_log_file.closed:
                    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    tname = args.thread.name if args.thread is not None else "unknown"
                    _crash_log_file.write(f"\n[{ts}] Unhandled thread exception ({tname}):\n")
                    traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback, file=_crash_log_file)
                    _crash_log_file.flush()
            except Exception:
                pass
            orig_thread_excepthook(args)

        threading.excepthook = _logging_thread_excepthook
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
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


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


def _win32_rect_to_qt_logical(hwnd: int, px: int, py: int, pw: int, ph: int) -> tuple[int, int, int, int]:
    screens = QApplication.screens()
    if not screens:
        return (px, py, pw, ph)
    ml = mt = mr = mb = 0
    mon_device = ""
    have_mon = False
    try:
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = _MONITORINFOEXW()
            mi.cbSize = ctypes.sizeof(_MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                ml, mt, mr, mb = mi.rcMonitor.left, mi.rcMonitor.top, mi.rcMonitor.right, mi.rcMonitor.bottom
                mon_device = str(mi.szDevice or "").strip().lower()
                have_mon = True
    except Exception:
        pass
    if have_mon:
        best_scr = None
        if mon_device:
            for scr in screens:
                if (scr.name() or "").strip().lower() == mon_device:
                    best_scr = scr
                    break
        if best_scr is None:
            mon_w = mr - ml
            mon_h = mb - mt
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
    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    lx, ly, lw, lh = _win32_rect_to_qt_logical(hwnd, pt.x, pt.y, w, h)
    return (lx, ly, lw, lh, user32.GetForegroundWindow() == hwnd)


def find_cs2_client_rect() -> tuple[int, int, int, int, bool] | None:
    global _cached_cs2_hwnd, _last_hwnd_enum_ts

    hwnd = _cached_cs2_hwnd
    if hwnd:
        if user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value and _is_cs2_pid(pid.value):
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


kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL


def _is_cs2_running() -> bool:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return False
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            return False
        while True:
            if entry.szExeFile.lower() == "cs2.exe":
                return True
            if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                break
        return False
    finally:
        kernel32.CloseHandle(snap)


_cs2_running_cache_lock = threading.Lock()
_cs2_running_cache_val = False
_cs2_running_cache_ts = -1e9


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
