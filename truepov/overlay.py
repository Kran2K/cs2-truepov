from __future__ import annotations

import bisect
import json
import math
import sys
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPixmap,
    QRegion,
)
from PySide6.QtWidgets import QApplication, QWidget

from tools.demo_extractor import build_round_facts
from tools.web_overlay_server import WebOverlayServer, start_web_overlay_server
from truepov.config import (
    BASE_DIR,
    DEFAULT_HUD_LAYOUT_CFG,
    DEFAULT_OVERLAY_CFG,
    HOTKEY_ENEMIES,
    HOTKEY_SETTINGS,
    MAPS_DIR,
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    TRUEVIEW_LIVE_WINDOW,
    VK_F7,
    VK_F8,
    VK_TAB,
    WEB_OVERLAY_FPS,
    WEB_OVERLAY_PORT_DEFAULT,
    WEB_OVERLAY_PORT_MAX,
    WEB_OVERLAY_PORT_MIN,
    WM_HOTKEY,
    _SKIP_CANCEL_BASE_VKS,
    _hotkeys_equal,
    _is_safe_global_hotkey,
    _resolve_safe_map_asset,
    _sanitize_map_name,
    format_hotkey,
    load_overlay_cfg_file,
    parse_hotkey,
    save_overlay_cfg_file,
    validate_overlay_cfg_updates,
)
from truepov.http_server import start_local_http_server
from truepov.hud_data import HudDataMixin
from truepov.i18n import (
    get_language,
    read_saved_language,
    register_language_listener,
    set_language,
    unregister_language_listener,
)
from truepov.hud_widgets import (
    HUD_COLOR_BY_ID,
    HUD_PLAYER_COLORS,
    HUD_TEAM_COLORS,
    KeystrokeOverlay,
    SkipBannerOverlay,
    StrafeOverlay,
    UtilityChatOverlay,
    UtilityHitOverlay,
    VoiceOverlay,
    _DraggableHudOverlay,
)
from truepov.lock_engine import PlayerLockMixin
from truepov.models import (
    LockRoundEntry,
    SaveSegment,
    SyncState,
    _skip_banner_cancel_key,
    _skip_banner_paint_sig,
    _utility_chat_paint_sig,
    _utility_hits_paint_sig,
    _voice_speakers_paint_sig,
)
from truepov.netcon import NetconWorker
from truepov.radar_painter import (
    _build_radar_mipmaps,
    draw_c4_pack,
    draw_chevron,
    draw_elev_arrow,
    draw_site_label,
    draw_voice_ring,
    paint_radar,
)
from truepov.settings_window import OverlaySettingsWindow
from truepov.sync_engine import SyncEngineMixin
from truepov.win32 import (
    _apply_win32_overlay_styles,
    _clamp_window_to_screens,
    _configure_overlay_window,
    _detect_widget_refresh_hz,
    _extract_win32_msg,
    _is_cs2_or_self_foreground,
    _reference_rect,
    configure_runtime_stability,
    find_cs2_client_rect,
    user32,
)


class TruePovOverlay(PlayerLockMixin, SyncEngineMixin, HudDataMixin, QWidget):
    def __init__(
        self,
        data: dict,
        radar_pixmap: QPixmap,
        lower_pixmap: QPixmap | None,
        sync_state: SyncState,
        netcon: NetconWorker,
        web_overlay_server: WebOverlayServer | None = None,
        on_quit_callback=None,
        on_language_changed=None,
        on_web_overlay_port_changed=None,
    ):
        super().__init__()
        self.sync_state = sync_state
        self.netcon = netcon
        self._on_quit_callback = on_quit_callback
        self._on_language_changed_cb = on_language_changed
        self._on_web_overlay_port_changed_cb = on_web_overlay_port_changed
        self._quitting = False
        self._cfg_dirty = False
        self._last_jump_status = ""
        self.cfg = load_overlay_cfg_file()
        self.netcon.set_auto_hide_radar(bool(self.cfg.get("radar_enabled", True)))
        if web_overlay_server is None and on_web_overlay_port_changed is None:
            self._owns_web_overlay_server = True
            cfg_web_port = int(self.cfg.get("web_overlay_port", WEB_OVERLAY_PORT_DEFAULT))
            self.web_overlay_server: WebOverlayServer | None = start_web_overlay_server(port=cfg_web_port)
        else:
            self._owns_web_overlay_server = False
            self.web_overlay_server = web_overlay_server

        self.pov_mode = True
        self.edit_mode = False
        self.drag_mode = None
        self.drag_origin = None
        self.resize_start_pos = None
        self.resize_start_size = 0
        self.last_seen: dict[int, dict] = {}
        self.last_seen_c4: dict | None = None
        self.was_spotted_before_death: set[int] = set()
        self.death_ticks: dict[int, int] = {}
        self._last_frame_floor = -1
        self._last_pos_seq = -1
        self._menu_clear_streak = 0
        self._demo_render_tick: float = 0.0
        self._demo_render_ts: float = 0.0
        self._trueview_live_samples: deque[float] = deque(maxlen=TRUEVIEW_LIVE_WINDOW)
        self._trueview_step_buf: list[float] = []
        self._trueview_live_lead: float | None = None
        self._trueview_detected_on: bool | None = None
        self._ticks_per_frame: float = 1.0
        self._display_hz: float = 120.0
        self._last_hz_check_ts: float = 0.0
        self._cs2_foreground: bool = False
        self._web_overlay_next_push_ts: float = 0.0
        self._radar_web_capture_pending: bool = False
        self._radar_web_captured_rgba: tuple[int, int, object, bytes] | None = None
        self._last_painted_radar_sig: object = None
        self._active_skip = None
        self._last_full_scan_ts: float = 0.0
        self._web_overlay_img_bufs: dict[int, QImage] = {}
        self._web_overlay_layer_sigs: dict[int, object] = {}
        self._web_overlay_last_canvas: tuple[int, int] = (0, 0)
        self._web_overlay_last_vmask: int = 0
        self._glyph_path_cache: dict[tuple[str, int], QPainterPath] = {}
        self._radar_bg_cache_key: tuple | None = None
        self._radar_bg_clip: QPainterPath | None = None
        self._radar_bg_brush: QRadialGradient | None = None
        self._hud_strafe_data_key: tuple | None = None
        self._hud_utility_hit_data_key: tuple | None = None
        self._hud_voice_data_key: tuple | None = None
        self._hud_utility_chat_data_key: tuple | None = None
        self._hud_paint_sigs: dict[str, object] = {}
        self._desktop_radar_sig: object = None
        self._lock_enabled: bool = False
        self._lock_target_sid: str = ""
        self._lock_target_idx: int | None = None
        self._lock_target_name: str = ""
        self._lock_target_accid: int | None = None
        self._halftime_scoreboard_targets: dict[int, tuple[int, int]] = {}
        self._halftime_segments: dict[int, tuple[int, int, int]] = {}
        self._cancelled_halftime_skips: set[int] = set()
        self._lock_save_segments: dict[int, list[SaveSegment]] = {}
        self._lock_cancelled_save_skips: set[tuple[int, int]] = set()
        self._lock_cancelled_death_skips: set[tuple[int, int]] = set()
        self._skip_cancel_active_id: tuple | None = None
        self._skip_cancel_prev_down: set[int] = set()
        self._death_skip_shown_key: tuple[int, int] | None = None
        self._death_skip_shown_ts: float = 0.0
        self._final_pause_shown_key: tuple[int, int] | None = None
        self._final_pause_shown_ts: float = 0.0
        self._lock_final_round_info: dict | None = None
        self._lock_final_spec_sid: str = ""
        self._lock_final_spec_attempt: int = 0
        self._lock_final_pause_cancelled: bool = False
        self._lock_final_paused: bool = False
        self._round_entry_cache_key: tuple | None = None
        self._round_entry_cache: list[int] = []
        self._round_facts: list[dict] = []
        self._lock_schedules: dict[int, tuple[list[LockRoundEntry], list[int], list[int], dict[int, list[SaveSegment]], dict | None]] = {}
        self._round_next_starts: list[int | None] = []
        self._round_start_ticks: list[int] = []
        self._lock_rounds: list[LockRoundEntry] = []
        self._lock_kills: list[int] = []
        self._lock_deaths: list[int] = []
        self._lock_last_kill_idx: int | None = None
        self._lock_last_death_idx: int | None = None
        self._lock_jump_cooldown_until: float = 0.0
        self._lock_pending_target_tick: int | None = None
        self._lock_jump_sent_ts: float = 0.0
        self._lock_auto_jumped_target: int | None = None
        self._lock_auto_jumped_ts: float = 0.0
        self._lock_auto_jump_retries: int = 0
        self._lock_last_enforce_ts: float = 0.0
        self._lock_last_mode_ts: float = 0.0
        self._lock_spec_attempt: int = 0
        self._last_voice_mask: tuple[int, int] | None = None
        self._last_voice_netcon: bool = False
        self._last_voice_in_menu: bool = True
        self._voice_muted: set[int] = set()
        self._voice_solo: set[int] = set()
        self._voice_spectating_player: bool = True
        self._radar_size: int = 350
        self._lower_floor_blend: float = 0.0
        self._lower_floor_initialized: bool = False
        self._lower_floor_last_ts: float = 0.0
        self._lower_floor_last_pov: int | None = None
        self._lower_floor_last_tick: float | None = None

        self._init_demo_state(data, radar_pixmap, lower_pixmap)

        _configure_overlay_window(self)

        self._apply_saved_placement()
        self.keystroke_overlay = KeystrokeOverlay(self)
        self.strafe_overlay = StrafeOverlay(self)
        self.utility_hit_overlay = UtilityHitOverlay(self)
        self.voice_overlay = VoiceOverlay(self)
        self.skip_banner_overlay = SkipBannerOverlay(self)
        self.utility_chat_overlay = UtilityChatOverlay(self)
        self.settings_win = OverlaySettingsWindow(self)
        int(self.winId())
        if self.cfg.get("radar_enabled", True) and not self._is_preview:
            self.show()
            self._apply_win32_styles(click_through=True)
        else:
            self.hide()
        self._register_hotkeys()

        self._cfg_save_timer = QTimer(self)
        self._cfg_save_timer.setSingleShot(True)
        self._cfg_save_timer.setInterval(250)
        self._cfg_save_timer.timeout.connect(self._save_cfg)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.aboutToQuit.connect(self._flush_cfg_if_dirty)

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._on_tick)
        self._sync_refresh_rate(force=True)
        self.timer.start(max(1, min(16, int(round(1000.0 / self._display_hz)))))
        register_language_listener(self._handle_language_changed)

    def set_ui_language(self, lang: str) -> None:
        if self._on_language_changed_cb is not None:
            self._on_language_changed_cb(lang)
        else:
            set_language(lang)

    def set_web_overlay_port(self, port: int) -> bool:
        clamped = max(WEB_OVERLAY_PORT_MIN, min(WEB_OVERLAY_PORT_MAX, int(port)))
        if self._on_web_overlay_port_changed_cb is not None:
            ok = bool(self._on_web_overlay_port_changed_cb(clamped))
        else:
            if self.web_overlay_server is not None and int(self.web_overlay_server.port) == clamped:
                ok = True
            else:
                new_srv = start_web_overlay_server(port=clamped)
                if new_srv is None:
                    ok = False
                else:
                    old_srv = self.web_overlay_server
                    self.web_overlay_server = new_srv
                    if old_srv is not None and self._owns_web_overlay_server:
                        old_srv.stop()
                    self._owns_web_overlay_server = True
                    ok = True
        if ok:
            self.cfg["web_overlay_port"] = clamped
            self._save_cfg_debounced()
            self._web_overlay_last_vmask = 0
            self._web_overlay_layer_sigs.clear()
            if hasattr(self, "settings_win"):
                self.settings_win.refresh_connection_status()
        return ok

    def _handle_language_changed(self, _lang: str) -> None:
        if self._quitting:
            return
        self._desktop_radar_sig = None
        self._hud_paint_sigs.clear()
        self._web_overlay_layer_sigs.clear()
        if hasattr(self, "settings_win"):
            self.settings_win.retranslate_ui()
        if self.isVisible():
            self.update()
        for child in self._hud_overlays():
            if child.isVisible():
                child.update()

    def _sync_refresh_rate(
        self,
        now: float | None = None,
        force: bool = False,
        cs_rect: tuple[int, int, int, int, bool] | None = None,
    ):
        t_now = time.monotonic() if now is None else now
        if not force and (t_now - self._last_hz_check_ts) < 2.0:
            return
        self._last_hz_check_ts = t_now
        hz = _detect_widget_refresh_hz(self, cs_rect[:4] if cs_rect else None)
        interval_ms = max(1, min(16, int(round(1000.0 / hz))))
        self._display_hz = hz
        if hasattr(self, "timer") and self.timer.interval() != interval_ms:
            self.timer.setInterval(interval_ms)

    def _x_stretch(self) -> float:
        return 1.33 if self.cfg.get("stretch_43", False) else 1.0

    def _active_hud_color_id(self) -> int:
        cid = int(self.cfg.get("hud_color", 1))
        return cid if cid in HUD_COLOR_BY_ID else 1

    def _resolve_hud_color(self, pov_team: int, pov_color: str) -> tuple[QColor, bool]:
        cid = self._active_hud_color_id()
        if cid == 0:
            return (HUD_TEAM_COLORS.get(pov_team, QColor(232, 232, 232)), False)
        if cid == 12:
            return (HUD_PLAYER_COLORS.get(pov_color, HUD_TEAM_COLORS.get(pov_team, QColor(232, 232, 232))), False)
        col = HUD_COLOR_BY_ID.get(cid) or QColor(232, 232, 232)
        return (col, cid in (1, 2))

    @staticmethod
    def _radar_extra_h(base_h: int) -> int:
        return max(32, int(round(base_h * 0.135)))

    def radar_size(self) -> int:
        return int(self._radar_size)

    def _resize_by_height(self, base_h: int):
        h = max(160, min(720, int(base_h)))
        self._radar_size = h
        w = int(round(h * self._x_stretch()))
        self.resize(w, h + self._radar_extra_h(h))

    def _hud_overlays(self) -> tuple[_DraggableHudOverlay, ...]:
        return (
            self.keystroke_overlay,
            self.strafe_overlay,
            self.utility_hit_overlay,
            self.voice_overlay,
            self.skip_banner_overlay,
            self.utility_chat_overlay,
        )

    def _hide_all_overlays(self):
        if self.isVisible():
            self.hide()
        self._desktop_radar_sig = None
        for child in self._hud_overlays():
            if child.isVisible():
                child.hide()
        self._hud_paint_sigs.clear()

    def _ref_rect(self) -> tuple[int, int, int, int]:
        return _reference_rect()

    def _apply_saved_placement(self, cs_rect: tuple[int, int, int, int, bool] | None = None):
        cx, cy, cw, ch = cs_rect[:4] if cs_rect else self._ref_rect()
        psize = max(160, min(720, int(round(ch * float(self.cfg["rel_size"])))))
        pw = int(round(psize * self._x_stretch()))
        ph = psize + self._radar_extra_h(psize)
        px = int(cx + cw * float(self.cfg["rel_x"]))
        py = int(cy + ch * float(self.cfg["rel_y"]))
        px = max(cx, min(px, cx + max(0, cw - pw)))
        py = max(cy, min(py, cy + max(0, ch - ph)))
        self._radar_size = psize
        if self.x() != px or self.y() != py or self.width() != pw or self.height() != ph:
            self.setGeometry(px, py, pw, ph)

    def _reposition_all_overlays(self):
        cs_rect = find_cs2_client_rect()
        self._apply_saved_placement(cs_rect)
        for child in self._hud_overlays():
            child.update_placement(cs_rect)
            if child.isVisible():
                child.update()

    def reset_hud_layout(self):
        self.cfg.update(DEFAULT_HUD_LAYOUT_CFG)
        self._reposition_all_overlays()
        self._save_cfg()
        self.settings_win.refresh_labels()
        self.update()

    def reset_all_settings(self):
        defaults = dict(DEFAULT_OVERLAY_CFG)
        target_port = int(defaults.pop("web_overlay_port", WEB_OVERLAY_PORT_DEFAULT))
        self.apply_settings(defaults)
        if self.set_web_overlay_port(target_port):
            self._save_cfg()

    def _poll_skip_cancel_key(self, cs_rect):
        info = self._get_active_skip_state()
        if self.edit_mode or info is None:
            self._skip_cancel_active_id = None
            self._skip_cancel_prev_down.clear()
            return
        cur_id = (info.mode, info.target_round_idx, info.target_tick, _skip_banner_cancel_key(info))
        ctrl_dn = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
        alt_dn = bool(user32.GetAsyncKeyState(0x12) & 0x8000)
        shift_dn = bool(user32.GetAsyncKeyState(0x10) & 0x8000)
        cur_mods = (MOD_CONTROL if ctrl_dn else 0) | (MOD_ALT if alt_dn else 0) | (MOD_SHIFT if shift_dn else 0)
        excluded_vks = {vk for mods, vk in self._excluded_hotkey_specs() if mods == cur_mods}
        down_now = {
            vk
            for vk in _SKIP_CANCEL_BASE_VKS
            if vk not in excluded_vks and (user32.GetAsyncKeyState(vk) & 0x8000)
        }
        if cur_id != self._skip_cancel_active_id:
            self._skip_cancel_active_id = cur_id
            self._skip_cancel_prev_down = down_now
            return
        newly_pressed = down_now - self._skip_cancel_prev_down
        self._skip_cancel_prev_down = down_now
        active_win = QApplication.activeWindow()
        overlay_focused = active_win is not None and active_win in (self, self.settings_win, *self._hud_overlays())
        focused = bool(cs_rect and cs_rect[4]) or overlay_focused
        if newly_pressed and focused:
            self.cancel_active_skip()
            self._skip_cancel_active_id = None
            self._skip_cancel_prev_down.clear()

    def _init_demo_state(self, data: dict, radar_pixmap: QPixmap, lower_pixmap: QPixmap | None):
        self._is_preview = bool(data.get("is_preview", False))
        self.radar_pixmap = radar_pixmap
        self.lower_pixmap = lower_pixmap
        self._radar_mipmaps = _build_radar_mipmaps(radar_pixmap)
        self._lower_mipmaps = _build_radar_mipmaps(lower_pixmap)
        self.frames = data["frames"]
        raw_tr = data.get("tickrate", 64)
        try:
            tr_val = float(raw_tr)
            self.tickrate = tr_val if (math.isfinite(tr_val) and tr_val > 0.0) else 64.0
        except (TypeError, ValueError):
            self.tickrate = 64.0
        self.overview = dict(data["overview"])
        self.players = data["players"]
        self.sid_to_idx = {str(p["steamid"]): p["idx"] for p in self.players}
        self.bomb_events = data.get("bomb_events", [])
        self.rounds = data.get("rounds", [])

        safe_map_name = _sanitize_map_name(self.overview.get("map_name", ""))
        map_meta_path = (MAPS_DIR / f"{safe_map_name}.json") if safe_map_name else None
        if map_meta_path is not None and map_meta_path.exists():
            try:
                m_meta = json.loads(map_meta_path.read_text(encoding="utf-8"))
                for k in ("bombs", "lower_max_z", "lower_image"):
                    if self.overview.get(k) in (None, "", {}) and m_meta.get(k) is not None:
                        self.overview[k] = m_meta[k]
            except Exception:
                pass

        self.pov_idx = int(data.get("default_pov_idx", 0))
        self.keystrokes = data.get("keystrokes") or []
        self.has_keystrokes = bool(data.get("has_keystrokes", False))
        self.shots = data.get("shots") or []
        self._shot_ticks = [[s[0] for s in p_shots] for p_shots in self.shots]
        self.bullet_hits = [
            [int(h[0]) if isinstance(h, (list, tuple)) else int(h) for h in p_hits]
            for p_hits in (data.get("bullet_hits") or [])
        ]
        self.footsteps = data.get("footsteps") or []
        self.smokes = data.get("smokes") or []
        self.fires = data.get("fires") or []
        self.flashes = data.get("flashes") or []
        self._flash_ticks = [[int(fl[0]) for fl in p_fl] for p_fl in self.flashes]
        self.flash_hits = data.get("flash_hits") or []
        self._flash_hit_ticks = [[int(ev[0]) for ev in p_ev] for p_ev in self.flash_hits]
        raw_util_dmg = data.get("util_damage") or []
        self._he_hits: list[list[tuple[int, int, int, int]]] = [[] for _ in range(len(self.players))]
        self._fire_hits: list[list[tuple[int, int, int, int]]] = [[] for _ in range(len(self.players))]
        for p_idx_u, p_uds in enumerate(raw_util_dmg):
            if p_idx_u >= len(self._he_hits):
                break
            for ev in p_uds:
                if not isinstance(ev, (list, tuple)) or len(ev) < 5:
                    continue
                tup = (int(ev[0]), int(ev[2]), int(ev[3]), int(ev[4]))
                if ev[1] == "he":
                    self._he_hits[p_idx_u].append(tup)
                elif ev[1] == "fire":
                    self._fire_hits[p_idx_u].append(tup)
        self._he_hit_ticks: list[list[int]] = [[ev[0] for ev in p_evs] for p_evs in self._he_hits]
        self._fire_hit_ticks: list[list[int]] = [[ev[0] for ev in p_evs] for p_evs in self._fire_hits]
        self.nade_throws = data.get("nade_throws") or []
        self._nade_throw_ticks = [int(ev[0]) for ev in self.nade_throws]
        self.kills = data.get("kills") or []
        raw_kill_events = data.get("kill_events") or []
        self.kill_events: list[list[tuple[int, int]]] = [
            [(int(ev[0]), int(ev[1])) for ev in p_evs if isinstance(ev, (list, tuple)) and len(ev) >= 2]
            for p_evs in raw_kill_events
        ]
        self._kill_event_ticks: list[list[int]] = [[ev[0] for ev in p_evs] for p_evs in self.kill_events]
        n_pl = len(self.players)
        death_sets: list[set[int]] = [set() for _ in range(n_pl)]
        for p_evs in self.kill_events:
            for tk, v_idx in p_evs:
                if 0 <= v_idx < n_pl:
                    death_sets[v_idx].add(int(tk))
        self._player_death_ticks: list[list[int]] = [sorted(s_d) for s_d in death_sets]
        if n_pl > 0 and self.frames:
            prev_alive_by_idx: dict[int, int] = {}
            for ft, _, p_states in self.frames:
                ft_i = int(ft)
                for p in p_states:
                    pid = int(p[0])
                    al = int(p[6])
                    if 0 <= pid < n_pl and prev_alive_by_idx.get(pid) == 1 and al == 0:
                        p_deaths = self._player_death_ticks[pid]
                        pos = bisect.bisect_left(p_deaths, ft_i)
                        has_near = (
                            (pos < len(p_deaths) and abs(p_deaths[pos] - ft_i) <= 24)
                            or (pos > 0 and abs(p_deaths[pos - 1] - ft_i) <= 24)
                        )
                        if not has_near:
                            bisect.insort(p_deaths, ft_i)
                    prev_alive_by_idx[pid] = al
        self.voice_intervals = data.get("voice_intervals") or []
        self.has_voice = bool(data.get("has_voice", False))
        self._voice_starts = [[int(iv[0]) for iv in p_ivs] for p_ivs in self.voice_intervals]
        self.places: list[str] = [str(p) for p in (data.get("places") or [""])]
        self.player_places: list[list[list[int]]] = data.get("player_places") or []
        self._player_place_ticks: list[list[int]] = [[int(ev[0]) for ev in p_evs] for p_evs in self.player_places]
        self._player_names = {int(p["idx"]): str(p.get("name", "Player")) for p in self.players}
        self._player_voice_slots = {
            int(p["idx"]): int(p["voice_slot"])
            for p in self.players
            if isinstance(p.get("voice_slot"), int) and 0 <= int(p["voice_slot"]) < 64
        }
        self._player_pings: dict[int, float] = {
            int(p["idx"]): float(p["ping"])
            for p in self.players
            if isinstance(p.get("ping"), (int, float)) and 0.0 <= float(p["ping"]) <= 500.0
        }
        self._voice_muted.clear()
        self._voice_solo.clear()
        self._voice_spectating_player = True
        self._last_voice_mask = None
        self._noise_circle: tuple[float, float] | None = None
        init_fi = (
            max(0, min(len(self.frames) - 1, int(data.get("default_frame_idx", 0))))
            if self.frames
            else 0
        )
        self.exact_frame = float(init_fi)
        self._frame_ticks = [f[0] for f in self.frames]
        deltas = [b - a for a, b in zip(self._frame_ticks[:256], self._frame_ticks[1:257], strict=False) if b > a]
        if deltas:
            deltas.sort()
            self._ticks_per_frame = max(1.0, float(deltas[len(deltas) // 2]))
        else:
            self._ticks_per_frame = 1.0
        init_tick = float(self.frames[init_fi][0]) if self.frames else 0.0
        self._exact_tick = init_tick
        self._demo_render_tick = init_tick
        self._demo_render_ts = 0.0
        self._anchor_tick = init_tick
        self._anchor_ts = 0.0
        self._pos_match_ts = 0.0
        self._timer_alive_ts = 0.0
        self._playback_rate = 1.0
        self._is_playing = False
        self._death_skip_shown_key = None
        self._death_skip_shown_ts = 0.0
        self._final_pause_shown_key = None
        self._final_pause_shown_ts = 0.0
        self._lock_final_round_info = None
        self._lock_final_spec_sid = ""
        self._lock_final_spec_attempt = 0
        self._lock_final_pause_cancelled = False
        self._lock_final_paused = False
        self.last_seen.clear()
        self.last_seen_c4 = None
        self.was_spotted_before_death.clear()
        self.death_ticks.clear()
        self._last_frame_floor = -1
        self._last_pos_seq = -1
        self._last_timer_seq = -1
        self._reset_trueview_live_state(clear_detected=True)
        self._hud_strafe_data_key = None
        self._hud_utility_hit_data_key = None
        self._hud_voice_data_key = None
        self._hud_utility_chat_data_key = None
        self._hud_paint_sigs.clear()
        self._web_overlay_layer_sigs.clear()
        self._desktop_radar_sig = None
        self._radar_web_capture_pending = False
        self._radar_web_captured_rgba = None
        self._last_painted_radar_sig = None
        self._active_skip = None
        self._last_full_scan_ts = 0.0
        self._lower_floor_blend = 0.0
        self._lower_floor_initialized = False
        self._lower_floor_last_ts = 0.0
        self._lower_floor_last_pov = None
        self._lower_floor_last_tick = None
        raw_facts = data.get("round_facts")
        if isinstance(raw_facts, list) and len(raw_facts) == len(self.rounds):
            self._round_facts = raw_facts
        else:
            self._round_facts = build_round_facts(
                self.rounds,
                self.frames,
                self._frame_ticks,
                self.bomb_events,
                tickrate=self.tickrate,
            )
        self._round_next_starts = [rf.get("next_round_start") for rf in self._round_facts]
        self._round_start_ticks = sorted({t for t in self._round_next_starts if t is not None})
        self._round_entry_cache_key = None
        self._round_entry_cache = []
        self._build_halftime_scoreboard_targets()
        self._build_halftime_segments()
        self._build_c4_timeline(data.get("c4_timeline"))
        if self.frames and init_fi > 0:
            self._last_frame_floor = init_fi
            self._update_last_seen_and_deaths(init_fi)
        self._build_all_lock_schedules()
        self._rebuild_lock_schedule()
        if hasattr(self, "keystroke_overlay"):
            self._refresh_hud_overlays()

    def _register_hotkeys(self, refresh_status: bool = True):
        self._unregister_hotkeys()
        hwnd = int(self.winId())
        reg_ok: dict[str, bool] = {}
        for hk_id, cfg_key, fallback_vk in (
            (HOTKEY_SETTINGS, "key_settings", VK_F8),
            (HOTKEY_ENEMIES, "key_enemies", VK_F7),
        ):
            parsed = parse_hotkey(str(self.cfg.get(cfg_key, "")))
            mods, vk = parsed if parsed is not None else (0, fallback_vk)
            ok = bool(user32.RegisterHotKey(hwnd, hk_id, mods | MOD_NOREPEAT, vk))
            if not ok:
                ok = bool(user32.RegisterHotKey(hwnd, hk_id, mods, vk))
            reg_ok[cfg_key] = ok
        self._hotkey_reg_ok = reg_ok
        if refresh_status and hasattr(self, "settings_win"):
            self.settings_win.refresh_hotkey_status()

    def _unregister_hotkeys(self):
        hwnd = int(self.winId())
        for hk_id in (HOTKEY_SETTINGS, HOTKEY_ENEMIES):
            user32.UnregisterHotKey(hwnd, hk_id)

    def set_hotkey(self, cfg_key: str, new_spec: str):
        parsed = parse_hotkey(new_spec)
        if parsed is None or not _is_safe_global_hotkey(*parsed):
            return
        canonical = format_hotkey(*parsed) or new_spec
        other_key = "key_settings" if cfg_key == "key_enemies" else "key_enemies"
        old_spec = str(self.cfg.get(cfg_key, "F7" if cfg_key == "key_enemies" else "F8"))
        if _hotkeys_equal(self.cfg.get(other_key), canonical):
            self.cfg[other_key] = old_spec
        self.cfg[cfg_key] = canonical
        self._save_cfg()
        self._register_hotkeys()
        self.settings_win.refresh_labels()

    def quit_overlay(self):
        if self._quitting:
            return
        self._quitting = True
        unregister_language_listener(self._handle_language_changed)
        if hasattr(self, "timer"):
            self.timer.stop()
        if self._lock_enabled:
            self.netcon.send_cmd("spec_lock_to_accountid 0")
        self._flush_cfg_if_dirty()
        self._unregister_hotkeys()
        if self.web_overlay_server is not None:
            self.web_overlay_server.clear()
            if self._owns_web_overlay_server:
                self.web_overlay_server.stop()
        self.netcon.stop_and_restore()
        if self._on_quit_callback is not None:
            try:
                self._on_quit_callback()
            except Exception:
                pass
        self.settings_win.close()
        for child in self._hud_overlays():
            child.close()
        self.close()
        QApplication.quit()

    def closeEvent(self, event):
        if not self._quitting:
            self.quit_overlay()
        event.accept()

    def _position_settings_window(self):
        self.settings_win.position_center()

    def set_radar_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self.cfg["radar_enabled"] = enabled
        self._save_cfg()
        if not self._is_preview:
            self.netcon.sync_radar_cvar(enabled, in_menu=self._last_voice_in_menu)
        if enabled:
            if self.edit_mode:
                self._apply_saved_placement(find_cs2_client_rect())
                self.setWindowFlag(Qt.WindowTransparentForInput, False)
                self.show()
                self._apply_win32_styles(click_through=False)
                self._register_hotkeys()
                self.update()
        elif self.isVisible():
            self.hide()
        self.settings_win.refresh_labels()

    def _toggle_edit_mode(self):
        self.edit_mode = not self.edit_mode
        self.drag_mode = None
        if self.edit_mode:
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.unsetCursor()
        radar_on = bool(self.cfg.get("radar_enabled", True))
        if radar_on and (self.edit_mode or (not self._is_preview and self._cs2_foreground)):
            self.setWindowFlag(Qt.WindowTransparentForInput, not self.edit_mode)
            if self.edit_mode:
                self._apply_saved_placement(find_cs2_client_rect())
            self.show()
            self._apply_win32_styles(click_through=not self.edit_mode)
        elif self.isVisible():
            self.hide()
        self._register_hotkeys()
        for child in self._hud_overlays():
            child.sync_edit_mode(self.edit_mode)
        if self.edit_mode:
            self.settings_win.refresh_labels()
            self.settings_win.refresh_state()
            if not self.settings_win._positioned_once:
                self._position_settings_window()
            else:
                _clamp_window_to_screens(self.settings_win)
            self.settings_win.show()
            self.settings_win.raise_()
            self.settings_win.activateWindow()
        else:
            self.settings_win.hide()
            self._save_cfg()
        self._refresh_hud_overlays()
        if not self.edit_mode and not self.has_keystrokes and self.keystroke_overlay.isVisible():
            self.keystroke_overlay.hide()
        if not self.edit_mode and not self.utility_hit_overlay.active_hits and self.utility_hit_overlay.isVisible():
            self.utility_hit_overlay.hide()
        if not self.edit_mode and (not self.voice_overlay.is_enabled() or not self.voice_overlay.active_speakers) and self.voice_overlay.isVisible():
            self.voice_overlay.hide()
        if not self.edit_mode and self.skip_banner_overlay.active_skip is None and self.skip_banner_overlay.isVisible():
            self.skip_banner_overlay.hide()
        if not self.edit_mode and (not self.cfg.get("utility_chat_enabled", True) or not self.utility_chat_overlay.active_messages) and self.utility_chat_overlay.isVisible():
            self.utility_chat_overlay.hide()
        self.update()

    def nativeEvent(self, eventType, message):
        msg = _extract_win32_msg(eventType, message)
        if msg is not None and msg.message == WM_HOTKEY:
            hk_id = msg.wParam
            if hk_id == HOTKEY_SETTINGS:
                if self.edit_mode or _is_cs2_or_self_foreground():
                    QTimer.singleShot(0, self._toggle_edit_mode)
                return (True, 0)
            if hk_id == HOTKEY_ENEMIES:
                if self.edit_mode or _is_cs2_or_self_foreground():
                    self.pov_mode = not self.pov_mode
                    if self.edit_mode:
                        self.settings_win.refresh_labels()
                    self.update()
                return (True, 0)
        return super().nativeEvent(eventType, message)

    def _apply_win32_styles(self, click_through: bool):
        _apply_win32_overlay_styles(int(self.winId()), click_through)

    def _save_cfg(self):
        if hasattr(self, "_cfg_save_timer") and self._cfg_save_timer.isActive():
            self._cfg_save_timer.stop()
        self._cfg_dirty = False
        try:
            save_overlay_cfg_file(self.cfg)
        except OSError:
            pass

    def _save_cfg_debounced(self):
        self._cfg_dirty = True
        if hasattr(self, "_cfg_save_timer"):
            self._cfg_save_timer.start()
        else:
            self._save_cfg()

    def _flush_cfg_if_dirty(self):
        if self._cfg_dirty or (hasattr(self, "_cfg_save_timer") and self._cfg_save_timer.isActive()):
            self._save_cfg()

    def reload_demo(self, data: dict, radar_pixmap: QPixmap, lower_pixmap: QPixmap | None):
        prev_lock_enabled = self._lock_enabled
        prev_lock_sid = self._lock_target_sid
        self._init_demo_state(data, radar_pixmap, lower_pixmap)
        if hasattr(self, "settings_win"):
            self.settings_win.remote_panel.clear_feedback()
        if prev_lock_enabled and prev_lock_sid:
            if prev_lock_sid in self.sid_to_idx:
                self._set_pov_idx(self.sid_to_idx[prev_lock_sid])
                with self.sync_state.lock:
                    observer_slots = dict(self.sync_state.gsi_observer_slots)
                    p_names = dict(self.sync_state.gsi_player_names)
                cmds = self._build_spec_commands(
                    self._lock_target_sid,
                    self._lock_target_name,
                    observer_slots,
                    p_names,
                    attempt=0,
                    lock_accid=self._lock_target_accid,
                )
                self.netcon.send_cmd("; ".join(cmds))
            else:
                self._lock_enabled = False
                self._lock_target_sid = ""
                self._lock_target_idx = None
                self.netcon.send_cmd("spec_lock_to_accountid 0")
        self.settings_win.populate_players(self.players)
        self.settings_win.refresh_state()
        if self.settings_win.isVisible():
            self.settings_win._sync_window_size()
            _clamp_window_to_screens(self.settings_win)
        self.settings_win.refresh_labels()
        self.update()

    def _refresh_hud_overlays(
        self,
        *,
        force: bool = True,
        now: float | None = None,
        tab_held: bool | None = None,
    ):
        t_now = time.monotonic() if now is None else now
        if tab_held is None:
            tab_h = bool(self._cs2_foreground and not self.edit_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        else:
            tab_h = bool(tab_held)
        anim_bucket = int(t_now * 60.0)

        render_tick = self._render_tick()
        display_tick = int(round(render_tick))
        trueview_lead, _, _ = self._trueview_pov_lead_ticks()
        pov_render_tick = render_tick + trueview_lead
        if self._frame_ticks:
            pov_render_tick = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), pov_render_tick))
        pov_display_tick = int(round(pov_render_tick))
        mask = self._get_key_mask_at(self.pov_idx, pov_display_tick)
        spd, max_spd, is_air = self._get_pov_weapon_state(pov_render_tick)
        self._noise_circle = self._compute_noise_circle(pov_display_tick)

        if self.cfg.get("keys_enabled", True):
            self.keystroke_overlay.display_mask = mask
            keys_sig = (
                mask,
                self.cfg.get("keys_style"),
                self.cfg.get("hud_alpha"),
                self.cfg.get("keys_scale"),
                self.cfg.get("strafe_enabled"),
                self.has_keystrokes,
                self.edit_mode,
                tab_h,
                get_language(),
            )
            if force or keys_sig != self._hud_paint_sigs.get("keys_enabled"):
                self._hud_paint_sigs["keys_enabled"] = keys_sig
                if self.keystroke_overlay.isVisible():
                    self.keystroke_overlay.update()
        else:
            self.keystroke_overlay.display_mask = 0
            self._hud_paint_sigs.pop("keys_enabled", None)

        if self.cfg.get("strafe_enabled", True):
            win_ticks = self._strafe_window_ticks()
            strafe_style = self.cfg.get("strafe_style")
            strafe_data_key = (self.pov_idx, pov_display_tick, win_ticks, strafe_style, self.edit_mode)
            spd_int = int(round(spd))
            self.strafe_overlay.display_speed = spd
            self.strafe_overlay.weapon_max_speed = max_spd
            self.strafe_overlay.is_airborne = is_air
            if force or strafe_data_key != self._hud_strafe_data_key:
                self._hud_strafe_data_key = strafe_data_key
                self.strafe_overlay.spans = self._get_strafe_spans(self.pov_idx, pov_display_tick)
                self.strafe_overlay.recent_shots = self._get_recent_shots(self.pov_idx, pov_display_tick)
                self.strafe_overlay.recent_hits = self._get_recent_bullet_hits(self.pov_idx, pov_display_tick)
                self.strafe_overlay.recent_deaths = self._get_recent_deaths(self.pov_idx, pov_display_tick)
                if self.strafe_overlay._is_graph_style():
                    self.strafe_overlay.vel_samples = self._get_velocity_samples(
                        self.pov_idx, pov_display_tick, pov_render_tick
                    )
                else:
                    self.strafe_overlay.vel_samples = []
            elif (
                self.strafe_overlay._is_graph_style()
                and self.strafe_overlay.vel_samples
                and self.strafe_overlay.vel_samples[-1][4]
                and self.strafe_overlay.vel_samples[-1][0] >= 0.999
                and int(round(self.strafe_overlay.vel_samples[-1][1])) != spd_int
            ):
                last_s = self.strafe_overlay.vel_samples[-1]
                self.strafe_overlay.vel_samples[-1] = (last_s[0], spd, max_spd, is_air, last_s[4])

            strafe_sig = (
                pov_display_tick,
                spd_int,
                max_spd,
                is_air,
                strafe_style,
                self.cfg.get("hud_alpha"),
                self.cfg.get("strafe_width"),
                self.cfg.get("strafe_window_sec"),
                self.cfg.get("strafe_scale"),
                self.edit_mode,
                tab_h,
                self.pov_idx,
                get_language(),
            )
            if force or strafe_sig != self._hud_paint_sigs.get("strafe_enabled"):
                self._hud_paint_sigs["strafe_enabled"] = strafe_sig
                if self.strafe_overlay.isVisible():
                    self.strafe_overlay.update()
        else:
            self._hud_strafe_data_key = None
            self.strafe_overlay.spans = []
            self.strafe_overlay.recent_shots = []
            self.strafe_overlay.recent_hits = []
            self.strafe_overlay.recent_deaths = []
            self.strafe_overlay.vel_samples = []
            self._hud_paint_sigs.pop("strafe_enabled", None)

        if self.cfg.get("utility_hit_enabled", True):
            utility_hit_data_key = (self.pov_idx, display_tick)
            if force or utility_hit_data_key != self._hud_utility_hit_data_key:
                self._hud_utility_hit_data_key = utility_hit_data_key
                self.utility_hit_overlay.active_hits = self._get_active_utility_hits(self.pov_idx, display_tick)
            has_burn_pulse = (
                self._is_playing
                and not self.edit_mode
                and any(h.is_burning for h in self.utility_hit_overlay.active_hits)
            )
            utility_hit_sig = (
                _utility_hits_paint_sig(self.utility_hit_overlay.active_hits),
                self.cfg.get("hud_alpha"),
                self.cfg.get("utility_hit_scale"),
                self.edit_mode,
                tab_h,
                anim_bucket if has_burn_pulse else 0,
                get_language(),
            )
            if force or utility_hit_sig != self._hud_paint_sigs.get("utility_hit_enabled"):
                self._hud_paint_sigs["utility_hit_enabled"] = utility_hit_sig
                if self.utility_hit_overlay.isVisible():
                    self.utility_hit_overlay.update()
        else:
            self._hud_utility_hit_data_key = None
            self.utility_hit_overlay.active_hits = []
            self._hud_paint_sigs.pop("utility_hit_enabled", None)

        if self.voice_overlay.is_enabled():
            voice_data_key = (
                self.pov_idx,
                display_tick,
                self.cfg.get("voice_mode"),
                self.cfg.get("voice_enemy_reaction"),
                self.cfg.get("voice_enemy_reaction_sec"),
                frozenset(self._voice_muted),
                frozenset(self._voice_solo),
                self._voice_spectating_player,
            )
            if force or voice_data_key != self._hud_voice_data_key:
                self._hud_voice_data_key = voice_data_key
                self.voice_overlay.active_speakers = self._get_active_speakers(display_tick)
            has_voice_pulse = (
                self._is_playing
                and not self.edit_mode
                and bool(self.voice_overlay.active_speakers)
            )
            voice_sig = (
                _voice_speakers_paint_sig(self.voice_overlay.active_speakers),
                self.cfg.get("hud_alpha"),
                self.cfg.get("voice_scale"),
                self.edit_mode,
                tab_h,
                anim_bucket if has_voice_pulse else 0,
                get_language(),
            )
            if force or voice_sig != self._hud_paint_sigs.get("voice_hud_enabled"):
                self._hud_paint_sigs["voice_hud_enabled"] = voice_sig
                if self.voice_overlay.isVisible():
                    self.voice_overlay.update()
        else:
            self._hud_voice_data_key = None
            self.voice_overlay.active_speakers = []
            self._hud_paint_sigs.pop("voice_hud_enabled", None)

        skip_info = (
            self._get_active_death_skip()
            or self._get_active_final_pause()
            or self._get_active_halftime_skip()
            or self._get_active_save_skip()
        )
        self._active_skip = skip_info
        if self.cfg.get("skip_banner_enabled", True):
            self.skip_banner_overlay.active_skip = skip_info
            skip_norm = _skip_banner_paint_sig(skip_info)
            skip_sig = (
                skip_norm,
                self.cfg.get("hud_alpha"),
                self.cfg.get("skip_banner_scale"),
                self.edit_mode,
                tab_h,
                get_language(),
            )
            if force or skip_sig != self._hud_paint_sigs.get("skip_banner_enabled"):
                self._hud_paint_sigs["skip_banner_enabled"] = skip_sig
                if self.skip_banner_overlay.isVisible():
                    self.skip_banner_overlay.update()
        else:
            self.skip_banner_overlay.active_skip = None
            self._hud_paint_sigs.pop("skip_banner_enabled", None)

        if self.cfg.get("utility_chat_enabled", True):
            utility_chat_data_key = (display_tick, round(render_tick, 1), self.pov_idx)
            if force or utility_chat_data_key != self._hud_utility_chat_data_key:
                self._hud_utility_chat_data_key = utility_chat_data_key
                self.utility_chat_overlay.active_messages = self._get_active_utility_chat(display_tick, render_tick)
            utility_chat_sig = (
                _utility_chat_paint_sig(self.utility_chat_overlay.active_messages),
                self.cfg.get("hud_alpha"),
                self.cfg.get("utility_chat_scale"),
                self.edit_mode,
                tab_h,
                get_language(),
            )
            if force or utility_chat_sig != self._hud_paint_sigs.get("utility_chat_enabled"):
                self._hud_paint_sigs["utility_chat_enabled"] = utility_chat_sig
                if self.utility_chat_overlay.isVisible():
                    self.utility_chat_overlay.update()
        else:
            self._hud_utility_chat_data_key = None
            self.utility_chat_overlay.active_messages = []
            self._hud_paint_sigs.pop("utility_chat_enabled", None)

    def apply_settings(self, updates: dict) -> tuple[dict[str, object], list[str]]:
        clean, errors = validate_overlay_cfg_updates(updates, current_cfg=self.cfg)
        if errors:
            return ({}, errors)
        if not clean:
            return ({}, [])

        if "web_overlay_port" in clean:
            target_port = int(clean["web_overlay_port"])
            if not self.set_web_overlay_port(target_port):
                return ({}, [f"Web overlay port {target_port} is unavailable."])

        for k, val in clean.items():
            if k == "web_overlay_port":
                continue
            elif k == "radar_enabled":
                self.set_radar_enabled(bool(val))
            elif k == "voice_mode":
                self.set_voice_mode(str(val))
            elif k == "voice_hud_enabled":
                self.set_voice_hud_enabled(bool(val))
            elif k == "voice_enemy_reaction":
                self.set_voice_enemy_reaction(bool(val))
            elif k == "voice_enemy_reaction_sec":
                self.set_voice_enemy_reaction_sec(int(val))
            else:
                self.cfg[k] = val

        if "player_lock_round_lead" in clean:
            self._round_entry_cache_key = None
        if "sync_offset_ticks" in clean:
            self._last_frame_floor = -1
        if "trueview_sync" in clean:
            self._desktop_radar_sig = None

        if "key_enemies" in clean or "key_settings" in clean:
            if _hotkeys_equal(self.cfg.get("key_enemies"), self.cfg.get("key_settings")):
                self.cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_enemies"])
                if _hotkeys_equal(self.cfg.get("key_enemies"), self.cfg.get("key_settings")):
                    self.cfg["key_enemies"] = str(DEFAULT_OVERLAY_CFG["key_settings"])
            self._register_hotkeys()

        if "keys_enabled" in clean:
            self.keystroke_overlay.sync_edit_mode(self.edit_mode)
        if "strafe_enabled" in clean:
            self.strafe_overlay.sync_edit_mode(self.edit_mode)
        if "utility_hit_enabled" in clean:
            self.utility_hit_overlay.sync_edit_mode(self.edit_mode)
        if "skip_banner_enabled" in clean:
            self.skip_banner_overlay.sync_edit_mode(self.edit_mode)
        if "utility_chat_enabled" in clean:
            self.utility_chat_overlay.sync_edit_mode(self.edit_mode)

        if "keys_style" in clean or "keys_scale" in clean:
            self.keystroke_overlay.update_placement()
        if "strafe_style" in clean or "strafe_scale" in clean or "strafe_width" in clean:
            self.strafe_overlay.update_placement()
        if "utility_hit_scale" in clean:
            self.utility_hit_overlay.update_placement()
        if "skip_banner_scale" in clean:
            self.skip_banner_overlay.update_placement()
        if "utility_chat_scale" in clean:
            self.utility_chat_overlay.update_placement()
        if "voice_scale" in clean:
            self.voice_overlay.update_placement()

        placement_keys = {
            "rel_x",
            "rel_y",
            "rel_size",
            "stretch_43",
            "keys_rel_x",
            "keys_rel_y",
            "strafe_rel_x",
            "strafe_rel_y",
            "utility_hit_rel_x",
            "utility_hit_rel_y",
            "skip_banner_rel_x",
            "skip_banner_rel_y",
            "utility_chat_rel_x",
            "utility_chat_rel_y",
            "voice_rel_x",
            "voice_rel_y",
        }
        if placement_keys.intersection(clean.keys()):
            self._reposition_all_overlays()

        self._save_cfg()
        self._refresh_hud_overlays()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_labels()
            self.settings_win.refresh_state()
            self.settings_win.refresh_voice_ui()
        self.update()
        return (clean, [])

    def _clear_web_overlay_state(self, has_web_clients: bool):
        if has_web_clients and self.web_overlay_server is not None:
            self.web_overlay_server.clear()
        self._web_overlay_last_vmask = 0
        self._web_overlay_next_push_ts = 0.0
        self._radar_web_capture_pending = False
        self._radar_web_captured_rgba = None

    def _set_pov_idx(self, new_idx: int, *, sync_voice: bool = True) -> bool:
        new_i = int(new_idx)
        if new_i == self.pov_idx:
            return False
        self.pov_idx = new_i
        self._last_frame_floor = -1
        self.last_seen.clear()
        self._last_voice_mask = None
        self._reset_trueview_live_state(clear_detected=False)
        if sync_voice:
            self._sync_voice_cvars(in_menu=self._last_voice_in_menu)
        return True

    def _update_pov_from_lock_or_observer(self, observed_sid: str):
        if self._lock_enabled and self._lock_target_idx is not None:
            desired_pov = (
                self.sid_to_idx[self._lock_final_spec_sid]
                if (self._lock_final_spec_sid and self._lock_final_spec_sid in self.sid_to_idx)
                else self._lock_target_idx
            )
            self._set_pov_idx(desired_pov, sync_voice=False)
        elif observed_sid and observed_sid in self.sid_to_idx:
            self._set_pov_idx(self.sid_to_idx[observed_sid], sync_voice=False)

    def _step_lower_floor_blend(self, rt: float, now: float) -> None:
        raw_lmz = self.overview.get("lower_max_z")
        lower_max_z: float | None = None
        if raw_lmz is not None and not isinstance(raw_lmz, bool):
            try:
                f_lmz = float(raw_lmz)
                if math.isfinite(f_lmz):
                    lower_max_z = f_lmz
            except (TypeError, ValueError):
                lower_max_z = None
        if self.lower_pixmap is None or lower_max_z is None or not self.frames:
            self._lower_floor_blend = 0.0
            self._lower_floor_initialized = False
            return
        fi = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(rt))))
        p_states = self.frames[fi][2]
        if not p_states:
            return
        pov_st = next((p for p in p_states if p[0] == self.pov_idx), p_states[0])
        pov_id = int(pov_st[0])
        pov_z = float(pov_st[3])
        target_lower = 1.0 if pov_z < lower_max_z else 0.0
        snap = (
            not self._lower_floor_initialized
            or self._lower_floor_last_pov != pov_id
            or self._lower_floor_last_tick is None
            or abs(rt - self._lower_floor_last_tick) > self.tickrate * 2.0
            or (now - self._lower_floor_last_ts) > 0.5
        )
        if snap:
            self._lower_floor_blend = target_lower
            self._lower_floor_initialized = True
        else:
            from truepov.config import RADAR_FLOOR_FADE_SEC

            dt_fade = max(0.0, now - self._lower_floor_last_ts)
            step = dt_fade / max(1e-3, RADAR_FLOOR_FADE_SEC)
            if target_lower > self._lower_floor_blend:
                self._lower_floor_blend = min(1.0, self._lower_floor_blend + step)
            elif target_lower < self._lower_floor_blend:
                self._lower_floor_blend = max(0.0, self._lower_floor_blend - step)
        self._lower_floor_last_ts = now
        self._lower_floor_last_pov = pov_id
        self._lower_floor_last_tick = rt

    def _compute_radar_render_sig(self, rt: float, tab_held: bool) -> tuple:
        speaking = self._get_radar_speaking_alphas(int(round(rt)))
        speaking_sig = tuple((pid, round(a, 2)) for pid, a in sorted(speaking.items())) if speaking else ()
        return (
            self.width(),
            self.height(),
            round(rt, 4),
            self.pov_idx,
            self.pov_mode,
            self.edit_mode,
            tab_held,
            self.cfg.get("rotate"),
            self.cfg.get("always_centered"),
            self.cfg.get("square"),
            self.cfg.get("stretch_43"),
            self.cfg.get("radar_scale"),
            self.cfg.get("icon_scale"),
            self.cfg.get("bg_alpha"),
            self.cfg.get("hud_color"),
            self.cfg.get("radar_utility"),
            self.cfg.get("radar_elev_arrows"),
            round(self._trueview_pov_lead_ticks()[0], 2),
            self._noise_circle,
            round(self._lower_floor_blend, 3),
            speaking_sig,
            get_language(),
        )

    @staticmethod
    def _sync_desktop_child(
        child: _DraggableHudOverlay,
        active: bool,
        cs_rect: tuple[int, int, int, int, bool],
        should_show_desktop: bool,
        *,
        click_through: bool = True,
        no_activate: bool | None = None,
    ):
        if active:
            child.update_placement(cs_rect)
            if should_show_desktop and not child.isVisible():
                child.overlay._hud_paint_sigs.pop(child.ENABLED_KEY, None)
                child.show()
                _apply_win32_overlay_styles(int(child.winId()), click_through=click_through, no_activate=no_activate)
        elif child.isVisible():
            child.hide()
            child.overlay._hud_paint_sigs.pop(child.ENABLED_KEY, None)

    def _on_tick(self):
        now = time.monotonic()
        cs_rect = find_cs2_client_rect()
        self._sync_refresh_rate(now, cs_rect=cs_rect)

        with self.sync_state.lock:
            gsi_ok = self.sync_state.gsi_connected and (now - self.sync_state.gsi_last_ts < 5.0)
            activity = self.sync_state.activity
            observed_sid = self.sync_state.observed_steamid
            gsi_live = self.sync_state.gsi_live_poses
            pos_seq = self.sync_state.gsi_pos_seq
            pos_change_ts = self.sync_state.gsi_last_change_ts
            timer_seq = self.sync_state.gsi_timer_seq
            timer_delta_sec = self.sync_state.gsi_timer_delta_sec
            timer_wall_dt = self.sync_state.gsi_timer_wall_dt
            gsi_phase = self.sync_state.gsi_phase
            gsi_phase_ends_in = self.sync_state.gsi_phase_ends_in
            gsi_phase_ts = self.sync_state.gsi_phase_ts
            observer_slots = dict(self.sync_state.gsi_observer_slots)
            p_names = dict(self.sync_state.gsi_player_names)
            netcon_ok = self.sync_state.netcon_connected
        gsi_phase_fresh = bool(gsi_ok and gsi_phase_ts > 0.0 and (now - gsi_phase_ts) < 1.5)
        in_menu = gsi_ok and (activity == "menu")
        just_connected = netcon_ok and not self._last_voice_netcon
        just_entered_demo = (gsi_ok and not in_menu) and self._last_voice_in_menu
        self._last_voice_netcon = netcon_ok
        self._last_voice_in_menu = in_menu or not gsi_ok
        self._voice_spectating_player = bool(self._lock_enabled or not gsi_ok or (observed_sid and observed_sid in self.sid_to_idx))

        self._cs2_foreground = bool(cs_rect and cs_rect[4])
        has_web_clients = bool(self.web_overlay_server is not None and self.web_overlay_server.has_clients())

        if not self.edit_mode:
            if self._is_preview:
                self._hide_all_overlays()
                self._clear_web_overlay_state(has_web_clients)
                return
            if in_menu:
                self._menu_clear_streak = 0
            else:
                self._menu_clear_streak = min(10, self._menu_clear_streak + 1)

            in_game = bool(cs_rect and not in_menu and self._menu_clear_streak >= 2)
            should_show_desktop = bool(in_game and cs_rect[4])
            should_show_web = bool(has_web_clients and in_game)
            if not should_show_desktop:
                self._hide_all_overlays()
            if not should_show_web:
                self._clear_web_overlay_state(has_web_clients)
            if not should_show_desktop and not should_show_web:
                if not (gsi_ok and not in_menu):
                    self._sync_voice_cvars(netcon_ok=netcon_ok, in_menu=True)
                    return

            if should_show_desktop or should_show_web:
                if self.cfg.get("radar_enabled", True):
                    self._apply_saved_placement(cs_rect)
                    if should_show_desktop and not self.isVisible():
                        self.show()
                        self._apply_win32_styles(click_through=True)
                elif self.isVisible():
                    self.hide()

                self._sync_desktop_child(
                    self.keystroke_overlay,
                    bool(self.cfg.get("keys_enabled", True) and self.has_keystrokes),
                    cs_rect,
                    should_show_desktop,
                )
                self._sync_desktop_child(
                    self.strafe_overlay,
                    bool(self.cfg.get("strafe_enabled", True)),
                    cs_rect,
                    should_show_desktop,
                )
        else:
            fg_ok = _is_cs2_or_self_foreground()
            should_show_desktop = fg_ok
            should_show_web = has_web_clients
            if not fg_ok:
                self._hide_all_overlays()
            else:
                if self.cfg.get("radar_enabled", True):
                    if not self.isVisible():
                        self._apply_saved_placement(cs_rect)
                        self.show()
                        self._apply_win32_styles(click_through=False)
                elif self.isVisible():
                    self.hide()
                for child in self._hud_overlays():
                    if child.is_enabled() and not child.isVisible():
                        child.sync_edit_mode(True)
                    elif not child.is_enabled() and child.isVisible():
                        child.hide()

        self._update_pov_from_lock_or_observer(observed_sid)

        if gsi_ok and gsi_live:
            self._sync_tick_from_gsi(
                now,
                gsi_live,
                pos_seq,
                timer_seq,
                timer_delta_sec,
                timer_wall_dt,
                gsi_phase,
                gsi_phase_ends_in,
                gsi_phase_fresh,
                pos_change_ts,
                observed_sid,
            )

        prev_rt = self._demo_render_ts
        dt_render = min(0.1, max(0.0, now - prev_rt)) if prev_rt > 0.0 else 0.0
        self._demo_render_ts = now
        if self._is_playing and dt_render > 0.0:
            self._demo_render_tick += dt_render * self.tickrate * self._playback_rate
            err = self._exact_tick - self._demo_render_tick
            if abs(err) > 6.0:
                self._demo_render_tick = self._exact_tick
            else:
                self._demo_render_tick += err * min(1.0, dt_render * 10.0)
        else:
            self._demo_render_tick = self._exact_tick
        if self._frame_ticks:
            self._demo_render_tick = max(
                float(self._frame_ticks[0]),
                min(float(self._frame_ticks[-1]), self._demo_render_tick),
            )

        rt = self._render_tick()
        cur_floor = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(rt)))) if self.frames else 0
        if cur_floor != self._last_frame_floor:
            self._last_frame_floor = cur_floor
            self._update_last_seen_and_deaths(cur_floor)

        self._step_lower_floor_blend(rt, now)

        tab_held = bool(self._cs2_foreground and not self.edit_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        self._refresh_hud_overlays(force=False, now=now, tab_held=tab_held)
        self._poll_skip_cancel_key(cs_rect)
        self._sync_voice_cvars(force=just_connected or just_entered_demo, netcon_ok=netcon_ok, in_menu=in_menu)
        self._update_player_lock(
            now,
            gsi_ok,
            activity,
            observed_sid,
            observer_slots,
            p_names,
            gsi_phase,
            gsi_phase_ends_in,
            gsi_phase_fresh,
        )
        self._update_halftime_skip(now, gsi_ok, activity, observer_slots, p_names)
        if self.edit_mode:
            self.settings_win.refresh_info()
            self.settings_win.refresh_voice_ui()
        if not should_show_desktop and not should_show_web:
            return
        if not self.edit_mode and cs_rect:
            self._sync_desktop_child(
                self.utility_hit_overlay,
                bool(self.cfg.get("utility_hit_enabled", True) and self.utility_hit_overlay.active_hits),
                cs_rect,
                should_show_desktop,
            )
            self._sync_desktop_child(
                self.voice_overlay,
                bool(self.voice_overlay.is_enabled() and self.voice_overlay.active_speakers),
                cs_rect,
                should_show_desktop,
            )
            self._sync_desktop_child(
                self.skip_banner_overlay,
                bool(self.cfg.get("skip_banner_enabled", True) and self.skip_banner_overlay.active_skip is not None),
                cs_rect,
                should_show_desktop,
                click_through=False,
                no_activate=True,
            )
            self._sync_desktop_child(
                self.utility_chat_overlay,
                bool(self.cfg.get("utility_chat_enabled", True) and self.utility_chat_overlay.active_messages),
                cs_rect,
                should_show_desktop,
            )
        radar_sig = self._compute_radar_render_sig(rt, tab_held)
        if should_show_web:
            ref_rect = cs_rect[:4] if cs_rect else self._ref_rect()
            self._push_web_overlay_frame(now, ref_rect, radar_sig=radar_sig)
        if should_show_web and self.isVisible() and self.cfg.get("radar_enabled", True):
            if self._web_overlay_last_vmask == 0 or now >= (self._web_overlay_next_push_ts - 0.006):
                self._radar_web_capture_pending = True
        else:
            self._radar_web_capture_pending = False
            self._radar_web_captured_rgba = None
        if self.isVisible():
            if self._radar_web_capture_pending or radar_sig != self._desktop_radar_sig:
                self._desktop_radar_sig = radar_sig
                self.update()
        else:
            self._desktop_radar_sig = None

    def _render_widget_rgba(self, layer_id: int, widget: QWidget) -> tuple[int, int, bytes] | None:
        w = widget.width()
        h = widget.height()
        if w <= 0 or h <= 0:
            return None
        buf = self._web_overlay_img_bufs.get(layer_id)
        if buf is None or buf.width() != w or buf.height() != h:
            buf = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
            self._web_overlay_img_bufs[layer_id] = buf
        buf.fill(0)
        if layer_id == 0:
            bp = QPainter(buf)
            self._paint_radar(bp)
            bp.end()
        else:
            widget.render(buf, QPoint(0, 0), QRegion(), QWidget.DrawWindowBackground | QWidget.DrawChildren)
        rgba = buf.convertToFormat(QImage.Format_RGBA8888)
        nbytes = w * h * 4
        return (w, h, bytes(rgba.constBits())[:nbytes])

    def _push_web_overlay_frame(
        self,
        now: float,
        ref_rect: tuple[int, int, int, int],
        *,
        radar_sig: tuple | None = None,
    ):
        if self.web_overlay_server is None:
            return
        period = 1.0 / WEB_OVERLAY_FPS
        if self._web_overlay_last_vmask != 0 and now < self._web_overlay_next_push_ts:
            return
        if self._web_overlay_next_push_ts <= 0.0 or (now - self._web_overlay_next_push_ts) > period * 2.0:
            self._web_overlay_next_push_ts = now + period
        else:
            self._web_overlay_next_push_ts += period

        cx, cy, cw, ch = ref_rect
        cw = max(1, min(65535, int(cw)))
        ch = max(1, min(65535, int(ch)))
        rt = self._render_tick()
        trueview_lead, _, _ = self._trueview_pov_lead_ticks()
        pov_rt = rt + trueview_lead
        if self._frame_ticks:
            pov_rt = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), pov_rt))
        pov_display_tick = int(round(pov_rt))
        tab_hidden = bool(self._cs2_foreground and not self.edit_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        eff_radar_sig = radar_sig if radar_sig is not None else self._compute_radar_render_sig(rt, tab_hidden)
        anim_bucket = int(now * 60.0)
        lang_code = get_language()
        has_burn_pulse = (
            self._is_playing
            and not self.edit_mode
            and any(h.is_burning for h in self.utility_hit_overlay.active_hits)
        )
        has_voice_pulse = (
            self._is_playing
            and not self.edit_mode
            and bool(self.voice_overlay.active_speakers)
        )

        layer_specs: list[tuple[int, QWidget, bool, object]] = [
            (
                0,
                self,
                bool(self.cfg.get("radar_enabled", True) and not tab_hidden),
                eff_radar_sig,
            ),
            (
                1,
                self.keystroke_overlay,
                bool(self.cfg.get("keys_enabled", True) and (self.edit_mode or self.has_keystrokes)),
                (
                    self.keystroke_overlay.width(),
                    self.keystroke_overlay.height(),
                    self.keystroke_overlay.display_mask,
                    self.cfg.get("keys_style"),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("keys_scale"),
                    self.cfg.get("strafe_enabled"),
                    self.has_keystrokes,
                    self.edit_mode,
                    lang_code,
                ),
            ),
            (
                2,
                self.strafe_overlay,
                bool(self.cfg.get("strafe_enabled", True)),
                (
                    self.strafe_overlay.width(),
                    self.strafe_overlay.height(),
                    round(self.strafe_overlay.display_speed, 1),
                    self.strafe_overlay.weapon_max_speed,
                    self.strafe_overlay.is_airborne,
                    pov_display_tick,
                    self.pov_idx,
                    len(self.strafe_overlay.spans),
                    len(self.strafe_overlay.recent_shots),
                    len(self.strafe_overlay.recent_hits),
                    len(self.strafe_overlay.recent_deaths),
                    len(self.strafe_overlay.vel_samples),
                    self.cfg.get("strafe_style"),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("strafe_width"),
                    self.cfg.get("strafe_window_sec"),
                    self.cfg.get("strafe_scale"),
                    self.edit_mode,
                    lang_code,
                ),
            ),
            (
                3,
                self.utility_hit_overlay,
                bool(self.cfg.get("utility_hit_enabled", True) and (self.edit_mode or bool(self.utility_hit_overlay.active_hits))),
                (
                    self.utility_hit_overlay.width(),
                    self.utility_hit_overlay.height(),
                    _utility_hits_paint_sig(self.utility_hit_overlay.active_hits),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("utility_hit_scale"),
                    self.edit_mode,
                    anim_bucket if has_burn_pulse else 0,
                    lang_code,
                ),
            ),
            (
                4,
                self.voice_overlay,
                bool(self.voice_overlay.is_enabled() and (self.edit_mode or bool(self.voice_overlay.active_speakers))),
                (
                    self.voice_overlay.width(),
                    self.voice_overlay.height(),
                    _voice_speakers_paint_sig(self.voice_overlay.active_speakers),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("voice_scale"),
                    self.edit_mode,
                    anim_bucket if has_voice_pulse else 0,
                    lang_code,
                ),
            ),
            (
                5,
                self.skip_banner_overlay,
                bool(
                    self.cfg.get("skip_banner_enabled", True)
                    and (self.edit_mode or self.skip_banner_overlay.active_skip is not None)
                ),
                (
                    self.skip_banner_overlay.width(),
                    self.skip_banner_overlay.height(),
                    _skip_banner_paint_sig(self.skip_banner_overlay.active_skip),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("skip_banner_scale"),
                    self.edit_mode,
                    lang_code,
                ),
            ),
            (
                6,
                self.utility_chat_overlay,
                bool(
                    self.cfg.get("utility_chat_enabled", True)
                    and (self.edit_mode or bool(self.utility_chat_overlay.active_messages))
                ),
                (
                    self.utility_chat_overlay.width(),
                    self.utility_chat_overlay.height(),
                    _utility_chat_paint_sig(self.utility_chat_overlay.active_messages),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("utility_chat_scale"),
                    self.edit_mode,
                    lang_code,
                ),
            ),
        ]

        vmask = 0
        updated: dict[int, tuple[int, int, int, int, bytes | None]] = {}
        for lid, widget, active, sig in layer_specs:
            if not active or tab_hidden:
                continue
            rx = widget.x() - cx
            ry = widget.y() - cy
            w = widget.width()
            h = widget.height()
            if w <= 0 or h <= 0:
                continue
            vmask |= 1 << lid
            prev = self._web_overlay_layer_sigs.get(lid)
            if prev is None or prev[0] != sig:
                cap = self._radar_web_captured_rgba
                if lid == 0 and cap is not None and cap[0] == w and cap[1] == h and cap[2] == sig:
                    rendered: tuple[int, int, bytes] | None = (cap[0], cap[1], cap[3])
                    self._radar_web_captured_rgba = None
                else:
                    rendered = self._render_widget_rgba(lid, widget)
                if rendered is not None:
                    rw, rh, rgba = rendered
                    updated[lid] = (rx, ry, rw, rh, rgba)
                    self._web_overlay_layer_sigs[lid] = (sig, rx, ry)
            elif prev[1] != rx or prev[2] != ry:
                updated[lid] = (rx, ry, w, h, None)
                self._web_overlay_layer_sigs[lid] = (sig, rx, ry)
        self._radar_web_captured_rgba = None

        if updated or self._web_overlay_last_canvas != (cw, ch) or self._web_overlay_last_vmask != vmask:
            self._web_overlay_last_canvas = (cw, ch)
            self._web_overlay_last_vmask = vmask
            self.web_overlay_server.publish_frame(cw, ch, vmask, updated)

    def _clear_drag_state(self):
        self.drag_mode = None
        self.drag_origin = None
        self._drag_ref_rect = None
        self.resize_start_pos = None

    def _is_in_resize_zone(self, pos: QPointF) -> bool:
        w, h = float(self.width()), float(self.height())
        return pos.x() >= w - 34 and pos.y() >= h - 34

    def _update_edit_cursor(self, pos: QPointF):
        if not self.edit_mode:
            return
        self.setCursor(Qt.SizeFDiagCursor if self._is_in_resize_zone(pos) else Qt.SizeAllCursor)

    def enterEvent(self, event):
        if self.edit_mode:
            self._update_edit_cursor(event.position())
        super().enterEvent(event)

    def mousePressEvent(self, event):
        if self.edit_mode and event.button() == Qt.LeftButton:
            pos = event.position()
            self._drag_ref_rect = self._ref_rect()
            if self._is_in_resize_zone(pos):
                self.drag_mode = "resize"
                self.resize_start_pos = event.globalPosition().toPoint()
                self.resize_start_size = self.radar_size()
            else:
                self.drag_mode = "move"
                self.drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if not self.edit_mode:
            self._clear_drag_state()
            return
        if self.drag_mode is not None and not (event.buttons() & Qt.LeftButton):
            self._clear_drag_state()
            self._update_edit_cursor(event.position())
            return
        if self.drag_mode == "move" and self.drag_origin is not None:
            cx, cy, cw, ch = self._drag_ref_rect or self._ref_rect()
            raw_pos = event.globalPosition().toPoint() - self.drag_origin
            nx = max(cx, min(raw_pos.x(), cx + max(0, cw - self.width())))
            ny = max(cy, min(raw_pos.y(), cy + max(0, ch - self.height())))
            self.move(nx, ny)
            self.cfg["rel_x"] = (nx - cx) / max(1, cw)
            self.cfg["rel_y"] = (ny - cy) / max(1, ch)
        elif self.drag_mode == "resize" and self.resize_start_pos is not None:
            gp = event.globalPosition().toPoint()
            dx_s = (gp.x() - self.resize_start_pos.x()) / max(0.01, self._x_stretch())
            dy_s = gp.y() - self.resize_start_pos.y()
            delta = int(round(dx_s if abs(dx_s) >= abs(dy_s) else dy_s))
            new_h = max(160, min(720, self.resize_start_size + delta))
            self._resize_by_height(new_h)
            self.settings_win.refresh_labels()
            _, _, _, ch = self._drag_ref_rect or self._ref_rect()
            self.cfg["rel_size"] = new_h / max(1, ch)
        else:
            self._update_edit_cursor(event.position())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            had_drag = self.drag_mode is not None
            self._clear_drag_state()
            if had_drag:
                self._save_cfg_debounced()
        if self.edit_mode:
            self._update_edit_cursor(event.position())

    def focusOutEvent(self, event):
        self._clear_drag_state()
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._clear_drag_state()
        super().hideEvent(event)

    def wheelEvent(self, event):
        if not self.edit_mode:
            return
        dy = event.angleDelta().y()
        if dy == 0:
            return
        accum = getattr(self, "_wheel_accum", 0.0) + dy / 120.0
        delta = int(round(accum * 16.0))
        if delta == 0:
            self._wheel_accum = accum
            return
        self._wheel_accum = 0.0
        new_h = max(160, min(720, self.radar_size() + delta))
        self._resize_by_height(new_h)
        self.settings_win.refresh_labels()
        _, _, _, ch = self._ref_rect()
        self.cfg["rel_size"] = new_h / max(1, ch)
        self._save_cfg_debounced()
        self.update()

    def _draw_chevron(self, painter: QPainter, x: float, y: float, yaw: float, dist: float, size: float, color: QColor):
        draw_chevron(painter, x, y, yaw, dist, size, color)

    def _draw_voice_ring(self, painter: QPainter, mx: float, my: float, dot_r: float, alpha: float):
        draw_voice_ring(painter, mx, my, dot_r, alpha)

    def _draw_c4_pack(
        self,
        painter: QPainter,
        x: float,
        y: float,
        size: float,
        style: str,
        tick: float,
        carrier_color: QColor | None = None,
        alpha: float = 1.0,
        show_pulse: bool = True,
    ):
        draw_c4_pack(
            painter,
            x,
            y,
            size,
            style,
            tick,
            self.tickrate,
            carrier_color=carrier_color,
            alpha=alpha,
            show_pulse=show_pulse,
        )

    def _draw_elev_arrow(self, painter: QPainter, mx: float, my: float, pz: float, pov_z: float, dot_r: float, rot_deg: float, ref_zoom: float):
        draw_elev_arrow(
            painter,
            bool(self.cfg.get("radar_elev_arrows", False)),
            mx,
            my,
            pz,
            pov_z,
            dot_r,
            rot_deg,
            ref_zoom,
        )

    def _get_glyph_path(self, text: str, pt_size: int) -> QPainterPath:
        key = (text, pt_size)
        cached = self._glyph_path_cache.get(key)
        if cached is not None:
            return cached
        f = QFont("Segoe UI", pt_size, QFont.Bold)
        f.setHintingPreference(QFont.PreferNoHinting)
        path = QPainterPath()
        path.addText(0.0, 0.0, f, text)
        br = path.boundingRect()
        if not br.isEmpty():
            path.translate(-br.center().x(), -br.center().y())
        self._glyph_path_cache[key] = path
        return path

    def _draw_site_label(self, painter: QPainter, x: float, y: float, label: str, pt_size: int, clamped: bool):
        draw_site_label(painter, self._get_glyph_path(label, pt_size), x, y, clamped)

    def paintEvent(self, event):
        if not self.cfg.get("radar_enabled", True):
            return
        tab_held = bool(self._cs2_foreground and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        if tab_held and not self.edit_mode:
            return
        if self._radar_web_capture_pending:
            self._radar_web_capture_pending = False
            w = self.width()
            h = self.height()
            if w > 0 and h > 0:
                buf = self._web_overlay_img_bufs.get(0)
                if buf is None or buf.width() != w or buf.height() != h:
                    buf = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
                    self._web_overlay_img_bufs[0] = buf
                buf.fill(0)
                bp = QPainter(buf)
                self._paint_radar(bp)
                bp.end()
                rgba = buf.convertToFormat(QImage.Format_RGBA8888)
                cap_sig = self._compute_radar_render_sig(self._render_tick(), tab_held and not self.edit_mode)
                self._radar_web_captured_rgba = (w, h, cap_sig, bytes(rgba.constBits())[: w * h * 4])
                if self.devicePixelRatioF() <= 1.01:
                    sp = QPainter(self)
                    sp.drawImage(0, 0, buf)
                    sp.end()
                    return
        painter = QPainter(self)
        self._paint_radar(painter)
        painter.end()

    def _paint_radar(self, painter: QPainter):
        paint_radar(self, painter)


def _load_map_pixmaps(overview: dict, map_name: str) -> tuple[QPixmap, QPixmap | None, Path]:
    safe_name = _sanitize_map_name(map_name) or "unknown"
    img_path = _resolve_safe_map_asset(overview.get("image"), f"{safe_name}_radar.png")
    pixmap = QPixmap(str(img_path))

    lower_pixmap = None
    lower_path = _resolve_safe_map_asset(overview.get("lower_image"), f"{safe_name}_lower_radar.png")
    if lower_path.exists():
        lp = QPixmap(str(lower_path))
        if not lp.isNull():
            lower_pixmap = lp
    return pixmap, lower_pixmap, img_path


def load_overlay_assets(source: Path | dict):
    data = source if isinstance(source, dict) else json.loads(source.read_text(encoding="utf-8"))
    overview = data["overview"]
    map_name = overview.get("map_name", "de_cache")
    pixmap, lower_pixmap, img_path = _load_map_pixmaps(overview, map_name)
    if pixmap.isNull():
        raise RuntimeError(f"Failed to load radar image: {img_path}")
    return data, pixmap, lower_pixmap


def load_preview_overlay_assets() -> tuple[dict, QPixmap, QPixmap | None]:
    overview: dict | None = None
    pixmap: QPixmap | None = None
    lower_pixmap: QPixmap | None = None

    candidates: list[Path] = []
    mirage_json = MAPS_DIR / "de_mirage.json"
    if mirage_json.exists():
        candidates.append(mirage_json)
    if MAPS_DIR.exists():
        for p in sorted(MAPS_DIR.glob("*.json")):
            if p != mirage_json:
                candidates.append(p)

    for meta_path in candidates:
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            map_name = loaded.get("map_name") or meta_path.stem
            pm, lpm, _ = _load_map_pixmaps(loaded, map_name)
            if pm.isNull():
                continue
            overview = dict(loaded)
            overview.setdefault("map_name", map_name)
            pixmap = pm
            lower_pixmap = lpm
            break
        except Exception:
            continue

    if overview is None or pixmap is None:
        overview = {
            "map_name": "preview",
            "pos_x": -2560.0,
            "pos_y": 2560.0,
            "scale": 5.0,
            "bombs": {"A": [0.35, 0.35], "B": [0.70, 0.65]},
        }
        pixmap = QPixmap(1024, 1024)
        pixmap.fill(QColor(22, 26, 32))

    pos_x = float(overview.get("pos_x", -2560.0))
    pos_y = float(overview.get("pos_y", 2560.0))
    scale = float(overview.get("scale", 5.0))
    bombs = overview.get("bombs") or {}
    a_frac = bombs.get("A") or [0.54, 0.76]
    ax = float(a_frac[0]) * 1024.0
    ay = float(a_frac[1]) * 1024.0

    def to_world(rx: float, ry: float) -> tuple[float, float]:
        return pos_x + rx * scale, pos_y - ry * scale

    pov_wx, pov_wy = to_world(ax - 88.0, ay + 16.0)
    mate_elev_wx, mate_elev_wy = to_world(ax - 35.0, ay - 96.0)
    mate_dead_wx, mate_dead_wy = to_world(ax + 24.0, ay - 48.0)
    enemy_spot_wx, enemy_spot_wy = to_world(ax + 58.0, ay + 14.0)
    enemy_q0_wx, enemy_q0_wy = to_world(ax + 68.0, ay - 62.0)
    enemy_q1_wx, enemy_q1_wy = to_world(ax + 86.0, ay - 56.0)
    c4_wx, c4_wy = to_world(ax, ay - 4.0)
    smoke_wx, smoke_wy = to_world(ax - 56.0, ay - 44.0)
    fire_wx, fire_wy = to_world(ax + 12.0, ay + 30.0)

    frame0_players = [
        [0, pov_wx, pov_wy, 0.0, 20.0, 3, 1, "yellow", 0, []],
        [1, mate_elev_wx, mate_elev_wy, 220.0, 285.0, 3, 1, "blue", 0, []],
        [2, mate_dead_wx, mate_dead_wy, 0.0, 190.0, 3, 1, "green", 0, []],
        [3, enemy_spot_wx, enemy_spot_wy, 0.0, 205.0, 2, 1, "red", 0, [0]],
        [4, enemy_q0_wx, enemy_q0_wy, 0.0, 175.0, 2, 1, "orange", 0, [0]],
    ]
    frame1_players = [
        [0, pov_wx, pov_wy, 0.0, 20.0, 3, 1, "yellow", 0, []],
        [1, mate_elev_wx, mate_elev_wy, 220.0, 285.0, 3, 1, "blue", 0, []],
        [2, mate_dead_wx, mate_dead_wy, 0.0, 190.0, 3, 0, "green", 0, []],
        [3, enemy_spot_wx, enemy_spot_wy, 0.0, 205.0, 2, 1, "red", 0, [0]],
        [4, enemy_q1_wx, enemy_q1_wy, 0.0, 170.0, 2, 1, "orange", 0, []],
    ]
    data = {
        "demo": "Preview",
        "is_preview": True,
        "tickrate": 64,
        "overview": overview,
        "players": [],
        "frames": [
            [20, 0, frame0_players],
            [52, 0, frame1_players],
        ],
        "c4_timeline": [
            [20, "planted", c4_wx, c4_wy, 0.0, -1, [0]],
            [52, "planted", c4_wx, c4_wy, 0.0, -1, [0]],
        ],
        "smokes": [[0, 600, smoke_wx, smoke_wy, 0.0]],
        "fires": [[0, 600, fire_wx, fire_wy, 0.0]],
        "places": ["", "Bombsite A"],
        "player_places": [[[0, 1]]],
        "rounds": [],
        "bomb_events": [],
        "default_pov_idx": 0,
        "default_frame_idx": 1,
        "has_keystrokes": False,
        "has_voice": False,
    }
    return data, pixmap, lower_pixmap


def main():
    configure_runtime_stability()
    set_language(read_saved_language())
    if len(sys.argv) < 2:
        print("Usage: python truepov_overlay.py <demo.dem|cached.json>")
        sys.exit(1)
    arg = Path(sys.argv[1])
    app = QApplication(sys.argv)
    roots = [BASE_DIR, *((Path(sys._MEIPASS),) if getattr(sys, "_MEIPASS", None) else ())]
    for root in roots:
        found = False
        for name in ("icon.ico", "icon.png"):
            candidate = root / name
            if candidate.exists():
                icon = QIcon(str(candidate))
                if not icon.isNull():
                    app.setWindowIcon(icon)
                    found = True
                    break
        if found:
            break
    if arg.suffix.lower() in (".dem", ".zst", ".zip"):
        from tools.demo_extractor import parse_demo

        print(f"Parsing demo: {arg} ...")
        source, _ = parse_demo(arg, async_cache=True)
    else:
        source = arg

    data, pixmap, lower_pixmap = load_overlay_assets(source)

    sync_state = SyncState()
    start_local_http_server(sync_state)
    netcon = NetconWorker(sync_state, auto_cvars=True)
    netcon.start()

    overlay = TruePovOverlay(data, pixmap, lower_pixmap, sync_state, netcon)

    def _log_status():
        with sync_state.lock:
            gsi = sync_state.gsi_connected
            nc = sync_state.netcon_connected
            observed_sid = sync_state.observed_steamid
            rd = sync_state.round_num
        f_cur = int(overlay.exact_frame)
        t_cur = overlay.frames[f_cur][0] if overlay.frames else 0
        state_tup = (gsi, nc, observed_sid, rd)
        if getattr(_log_status, "prev", None) != state_tup:
            _log_status.prev = state_tup
            print(f"[Sync] GSI={gsi} | Netcon={nc} | Round={rd} | Tick={t_cur} | POV={observed_sid or '-'}")

    status_timer = QTimer()
    status_timer.timeout.connect(_log_status)
    status_timer.start(500)

    print(
        f"Overlay ready ({data['overview'].get('map_name')}) | "
        f"{overlay.cfg['key_enemies']}: enemies, {overlay.cfg['key_settings']}: settings"
    )
    sys.exit(app.exec())
