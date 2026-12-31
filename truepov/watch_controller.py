from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from tools.demo_extractor import (
    ParseCancelled,
    find_cs2_dir,
    find_steam_exe,
    parse_demo,
    resolve_demo_file,
)
from truepov.config import MAPS_DIR, NETCON_PORT, _sanitize_map_name
from truepov.launcher_core import _split_launch_args, install_gsi_cfg, stage_demo_for_cs2
from truepov.overlay import TruePovOverlay, load_overlay_assets, load_preview_overlay_assets
from truepov.ui_theme import STATUS_ERROR, STATUS_WARN, set_dynamic_prop
from truepov.win32 import _is_cs2_running, _is_cs2_running_cached

_resolve_lock = threading.Lock()
_stage_lock = threading.Lock()
_WARN_COLOR = STATUS_WARN
_ERROR_COLOR = STATUS_ERROR
_CS2_RUNNING_WITHOUT_TRUEPOV_MSG = "Close CS2 before launching with TruePOV"
_NO_DEMO_MSG = "No demo loaded"


class WatchControllerMixin:
    def _clear_ready_demo(self):
        self._ready_assets = None
        self._ready_raw_dem = None
        self._ready_cache_json = None

    def load_demo(self, dem_input: Path, from_remote: bool = False):
        if not from_remote:
            self._pending_remote_watch = None
            self._pending_remote_lock = None
        if self._parse_cancel_event is not None:
            self._parse_cancel_event.set()
        cancel_ev = threading.Event()
        self._parse_cancel_event = cancel_ev
        self._load_gen += 1
        gen = self._load_gen
        self._watch_gen += 1
        self._watch_in_progress = False
        self._clear_ready_demo()
        self._ready_input_path = dem_input
        self._last_parse_error = None
        self._ever_watched_current_demo = False
        self._demo_not_yet_watched = True
        self.watch_btn.setEnabled(False)
        self.settings_btn.setEnabled(False)
        self.drop_banner.set_parsing(dem_input.name, 0)
        self._set_status_key("launcher.parsing_progress", pct=0)
        self._emit_parse_event(parsing=True, progress=0)

        max_pct = [0]

        def on_prog(pct: int):
            if cancel_ev.is_set():
                return
            if pct > max_pct[0]:
                max_pct[0] = pct
                self._safe_emit(self.parse_progress, gen, pct)

        def worker():
            try:
                with _resolve_lock:
                    raw_dem = resolve_demo_file(dem_input, progress_cb=on_prog, cancel_event=cancel_ev)
                data, cache_json = parse_demo(raw_dem, progress_cb=on_prog, async_cache=True, cancel_event=cancel_ev)
                if not cancel_ev.is_set():
                    self._safe_emit(self.demo_parsed, gen, data, str(raw_dem), str(cache_json) if cache_json else "")
            except ParseCancelled:
                return
            except Exception as e:
                if not cancel_ev.is_set():
                    self._safe_emit(self.parse_error, gen, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _on_parse_progress(self, gen: int, pct: int):
        if gen != self._load_gen:
            return
        self.drop_banner.set_progress(pct)
        self._set_status_key("launcher.parsing_progress", pct=pct)
        self._emit_parse_event(parsing=True, progress=pct)

    def _on_parse_error(self, gen: int, err: str):
        if gen != self._load_gen:
            return
        self._clear_ready_demo()
        self._last_parse_error = err
        self._pending_remote_watch = None
        self._pending_remote_lock = None
        self.watch_btn.setEnabled(False)
        self.settings_btn.setEnabled(True)
        self.drop_banner.set_state(err, "", None, is_error=True)
        self._set_status_key("launcher.status.parse_failed", _ERROR_COLOR)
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
        safe_map = _sanitize_map_name(map_name)
        bg_path = (MAPS_DIR / f"{safe_map}_bg.jpg") if safe_map else None
        mi = data.get("match_info")
        match_line = ""
        if isinstance(mi, dict) and "team1" in mi and "team2" in mi:
            match_line = f"{mi['team1']}  {mi['score1']} : {mi['score2']}  {mi['team2']}"

        self.drop_banner.set_state(
            data["demo"],
            map_name,
            bg_path if (bg_path is not None and bg_path.exists()) else None,
            match_line=match_line,
        )
        self.watch_btn.setEnabled(True)
        self.settings_btn.setEnabled(True)
        if self.isActiveWindow():
            self.watch_btn.setFocus(Qt.OtherFocusReason)
        if self.overlay is not None and (
            self._watch_state != "watching"
            or bool(getattr(self.overlay, "_is_preview", False))
            or self.overlay.edit_mode
        ):
            self.overlay.reload_demo(data, pixmap, lower_pixmap)
            self._overlay_loaded_gen = gen
        self._set_status_key("launcher.status.ready")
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
                    self._set_lock_error_status(err_lock)
                    return
            self._start_watch()
        elif pending_lock:
            if self._ensure_overlay_for_ready_demo():
                ok_lock, err_lock = self._apply_remote_lock({"enabled": True, "player": pending_lock})
                if not ok_lock:
                    self._set_lock_error_status(err_lock)

    def _set_lock_error_status(self, err_lock: str):
        if err_lock.startswith("Player not found: "):
            self._set_status_key(
                "launcher.status.player_not_found",
                _WARN_COLOR,
                player=err_lock[len("Player not found: ") :],
            )
        else:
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
            on_language_changed=self._set_language,
            on_web_overlay_port_changed=self._set_web_overlay_port,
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

    def _execute_watch_stage(
        self,
        raw_dem: Path,
        cs2_dir: Path,
        radar_on: bool,
        insecure: bool,
        extra_args: str,
        *,
        expected_gen: int | None = None,
    ) -> tuple[bool, str]:
        start_gen = getattr(self, "_watch_gen", None) if expected_gen is None else expected_gen
        try:
            cs2_running = _is_cs2_running()
            netcon_ready = self.netcon.is_connected() or (cs2_running and self.netcon.ensure_connected(timeout=0.8))
            if not netcon_ready and cs2_running:
                return (False, _CS2_RUNNING_WITHOUT_TRUEPOV_MSG)

            with _stage_lock:
                install_gsi_cfg(cs2_dir)
                rel_demo = stage_demo_for_cs2(raw_dem, cs2_dir)

            if start_gen is not None and (getattr(self, "_closing", False) or getattr(self, "_watch_gen", None) != start_gen):
                return (False, "Watch cancelled")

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
                subprocess.Popen([str(steam_exe), *args], close_fds=True)
            else:
                cs2_exe = cs2_dir / "game" / "bin" / "win64" / "cs2.exe"
                if not cs2_exe.is_file():
                    return (False, f"Launch failed: cs2.exe not found at {cs2_exe}")
                subprocess.Popen([str(cs2_exe), "-steam", *args[2:]], close_fds=True)
            return (True, "launching")
        except Exception as e:
            return (False, f"Launch failed: {e}")

    def _apply_watch_outcome(self, ok: bool, detail: str):
        self._watch_in_progress = False
        self.watch_btn.setEnabled(self._ready_assets is not None)
        if not ok:
            if detail == _CS2_RUNNING_WITHOUT_TRUEPOV_MSG:
                self._set_status_key("launcher.status.close_cs2_first", _WARN_COLOR)
            elif detail == "Watch cancelled":
                self._set_status_key("launcher.status.watch_cancelled", _WARN_COLOR)
            elif detail.startswith("Launch failed: cs2.exe not found"):
                self._set_status_key("launcher.status.cs2_not_found", _WARN_COLOR)
            elif detail.startswith("Launch failed: "):
                self._set_status_key("launcher.status.launch_failed", _WARN_COLOR, error=detail[len("Launch failed: "):])
            else:
                self._set_status(detail, _WARN_COLOR)
            return
        self._ever_watched_current_demo = False
        self._demo_not_yet_watched = False
        self._watch_state = "launching"
        self._launch_started_ts = time.monotonic()
        self._set_status_key("launcher.status.switching_demo" if detail == "switching" else "launcher.status.launching_cs2")

    def _on_watch_finished(self, gen: int, ok: bool, detail: str) -> bool:
        if self._closing or gen != self._watch_gen:
            return False
        self._apply_watch_outcome(ok, detail)
        return True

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
            self._set_status_key("launcher.status.cs2_starting", _WARN_COLOR)
            return (None, "CS2 is still starting...")

        cs2_dir = find_cs2_dir()
        if cs2_dir is None:
            self._set_status_key("launcher.status.cs2_not_found", _WARN_COLOR)
            return (None, "CS2 not found")

        if not self._ensure_overlay_for_ready_demo(force_reload=True) or self.overlay is None:
            self._set_status_key("launcher.status.overlay_init_failed", _WARN_COLOR)
            return (None, "Failed to initialize overlay")
        if self.overlay.edit_mode:
            self.overlay._toggle_edit_mode()
        self.settings_btn.setEnabled(True)

        self._flush_args_edit()
        self._watch_in_progress = True
        self._watch_gen += 1
        gen = self._watch_gen
        self.watch_btn.setEnabled(False)
        self._set_status_key("launcher.status.staging_demo")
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
            ok, detail = self._execute_watch_stage(
                raw_dem, cs2_dir, radar_on, insecure, extra_args, expected_gen=gen
            )
            self._on_watch_finished(gen, ok, detail)
            return (ok, detail)

        def worker():
            try:
                ok, detail = self._execute_watch_stage(
                    raw_dem, cs2_dir, radar_on, insecure, extra_args, expected_gen=gen
                )
            except Exception as e:
                ok, detail = (False, f"Launch failed: {e}")
            self._safe_emit(self.watch_finished, gen, ok, detail)

        threading.Thread(target=worker, daemon=True).start()
        return (True, "staging")

    def _sync_settings_btn_state(self):
        active = bool(self.overlay is not None and self.overlay.edit_mode)
        if active != self._last_edit_mode_active:
            self._last_edit_mode_active = active
            set_dynamic_prop(self.settings_btn, "active", "true" if active else "false")

    def _read_sync_state(self):
        return self.sync_state.snapshot()

    def _poll_cs2_status(self):
        self._sync_settings_btn_state()
        if self._watch_state in ("connected", "watching") and not _is_cs2_running_cached():
            self._watch_state = "idle"
            if not self.drop_banner._parsing and not self._watch_in_progress and self._last_parse_error is None and not self._demo_not_yet_watched:
                self._set_status_key("launcher.status.cs2_closed")
            return
        if (
            self._watch_state == "idle"
            or self.drop_banner._parsing
            or self._watch_in_progress
            or self._last_parse_error is not None
            or self._demo_not_yet_watched
        ):
            return

        sync = self._read_sync_state()
        gsi_ok = sync.gsi_fresh
        netcon_ok = sync.netcon_connected
        activity = sync.activity

        if gsi_ok and activity != "menu":
            if self._watch_state != "watching":
                radar_on = True if self.overlay is None else bool(self.overlay.cfg.get("radar_enabled", True))
                self.netcon.sync_radar_cvar(radar_on, in_menu=False)
            self._ever_watched_current_demo = True
            self._watch_state = "watching"
            self._set_status_key("launcher.status.watching_demo")
        elif netcon_ok or gsi_ok:
            if self._watch_state == "watching" and activity == "menu":
                self.netcon.restore_radar()
                self.netcon.restore_voice()
            if self._watch_state == "launching" or (self._watch_state == "watching" and activity == "menu"):
                self._watch_state = "connected"
                self._set_status_key("launcher.status.cs2_connected")
        elif self._watch_state == "launching" and self._launch_started_ts > 0.0:
            elapsed = time.monotonic() - self._launch_started_ts
            if elapsed > 45.0:
                self._watch_state = "idle"
                self.watch_btn.setEnabled(self._ready_assets is not None)
                self._set_status_key("launcher.status.cs2_launch_timeout", _WARN_COLOR)
            elif elapsed > 10.0 and not _is_cs2_running_cached():
                self._watch_state = "idle"
                self.watch_btn.setEnabled(self._ready_assets is not None)
                self._set_status_key("launcher.status.cs2_closed")

    def _toggle_overlay_settings(self):
        if not self._ensure_overlay_for_settings():
            return
        if self.overlay is not None:
            if self.overlay.edit_mode and not self.overlay.settings_win.isActiveWindow():
                self.overlay.settings_win.show()
                self.overlay.settings_win.raise_()
                self.overlay.settings_win.activateWindow()
            else:
                self.overlay._toggle_edit_mode()
            self._sync_settings_btn_state()
