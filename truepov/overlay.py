from __future__ import annotations

import bisect
import json
import math
import sys
import time
from collections import deque
from pathlib import Path
from typing import Literal, assert_never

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

from tools.demo_extractor import KEY_A, KEY_D, build_round_facts
from tools.web_overlay_server import WebOverlayServer, start_web_overlay_server
from truepov.config import (
    BASE_DIR,
    C4_DECAY_SEC,
    DEATH_SKIP_FADE_IN_SEC,
    DEATH_X_DECAY_SEC,
    DEFAULT_HUD_LAYOUT_CFG,
    DEFAULT_OVERLAY_CFG,
    HALFTIME_MIN_GAP_SEC,
    HALFTIME_MIN_REMAINING_SEC,
    HALFTIME_MIN_SWAP_GAP_SEC,
    HALFTIME_SCOREBOARD_OFFSET_SEC,
    HALFTIME_SKIP_COUNTDOWN_SEC,
    HALFTIME_SKIP_DEFAULT,
    HALFTIME_SKIP_FADE_IN_SEC,
    HALFTIME_SKIP_GRACE_SEC,
    HOTKEY_ENEMIES,
    HOTKEY_SETTINGS,
    MAPS_DIR,
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    NADE_CHAT_FADE_IN_SEC,
    NADE_CHAT_FADE_OUT_END_SEC,
    NADE_CHAT_HOLD_SEC,
    NADE_CHAT_MAX_ROWS,
    PLAYER_LOCK_DEATH_DELAY_DEFAULT,
    PLAYER_LOCK_DEATH_DELAY_MAX,
    PLAYER_LOCK_DEATH_DELAY_MIN,
    PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT,
    PLAYER_LOCK_KILL_LEAD_SEC,
    PLAYER_LOCK_ROUND_LEAD_AUTO,
    PLAYER_LOCK_ROUND_LEAD_DEFAULT,
    PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC,
    PLAYER_LOCK_ROUND_LEAD_MAX,
    PLAYER_LOCK_ROUND_LEAD_VOICE_PRE_SEC,
    PLAYER_LOCK_SAVE_SKIP_DEFAULT,
    Q_DECAY_SEC,
    SAVE_SKIP_COUNTDOWN_SEC,
    SAVE_SKIP_FADE_IN_SEC,
    SAVE_SKIP_GRACE_SEC,
    SAVE_SKIP_LABELS,
    SAVE_SKIP_MIN_END_SEC,
    STRAFE_TIME_DEFAULT,
    STRAFE_TIME_MAX,
    STRAFE_TIME_MIN,
    SYNC_OFFSET_TICKS_DEFAULT,
    TRUEVIEW_FALLBACK_PING_MS,
    TRUEVIEW_INTERP_BASE_TICKS,
    TRUEVIEW_LIVE_MAX_ERR,
    TRUEVIEW_LIVE_MIN_SPAN,
    TRUEVIEW_LIVE_SNAP_DELTA,
    TRUEVIEW_LIVE_SNAP_SAMPLES,
    TRUEVIEW_LIVE_SNAP_SPREAD,
    TRUEVIEW_LIVE_WINDOW,
    TRUEVIEW_LIVE_ZERO_SNAP,
    TRUEVIEW_MAX_LEAD_TICKS,
    TRUEVIEW_SYNC_DEFAULT,
    VK_F7,
    VK_F8,
    VK_TAB,
    VOICE_FADE_SEC,
    VOICE_HOLD_SEC,
    VOICE_MAX_ROWS,
    VOICE_MODES,
    VOICE_PLAYER_RGB,
    VOICE_REACTION_SEC_DEFAULT,
    VOICE_REACTION_SEC_MAX,
    VOICE_REACTION_SEC_MIN,
    WEB_OVERLAY_FPS,
    WM_HOTKEY,
    _SKIP_CANCEL_BASE_VKS,
    _hotkeys_equal,
    _is_safe_global_hotkey,
    _normalize_round_lead,
    _resolve_safe_map_asset,
    _sanitize_map_name,
    _steamid64_to_accountid,
    _u32_to_i32,
    format_hotkey,
    load_overlay_cfg_file,
    parse_hotkey,
    resolve_player_record,
    save_overlay_cfg_file,
    validate_overlay_cfg_updates,
)
from truepov.http_server import start_gsi_server
from truepov.hud_widgets import (
    HUD_COLOR_BY_ID,
    HUD_PLAYER_COLORS,
    HUD_TEAM_COLORS,
    KeystrokeOverlay,
    NadeChatOverlay,
    NextRoundOverlay,
    StrafeOverlay,
    UtilityHitOverlay,
    VoiceOverlay,
    _DraggableHudOverlay,
)
from truepov.models import (
    DeathSkip,
    FinalRoundPause,
    HalftimeSkip,
    LockRoundEntry,
    NadeChatMessage,
    SaveSegment,
    SaveSkip,
    SyncState,
    UtilityHitCard,
    VoiceSpeaker,
    _nade_chat_paint_sig,
    _skip_banner_cancel_key,
    _skip_banner_paint_sig,
    _utility_hits_paint_sig,
    _voice_speakers_paint_sig,
    catmull_rom,
    catmull_rom_angle,
    lerp,
    lerp_angle,
)
from truepov.netcon import (
    NetconWorker,
    build_spec_cmd_for,
    build_spec_commands,
    sanitize_spec_name,
)
from truepov.radar_painter import (
    _build_radar_mipmaps,
    draw_c4_pack,
    draw_chevron,
    draw_elev_arrow,
    draw_site_label,
    draw_voice_ring,
    paint_radar,
)
from truepov.settings_window import RadarSettingsWindow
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


class TruePovOverlay(QWidget):
    def __init__(
        self,
        data: dict,
        radar_pixmap: QPixmap,
        lower_pixmap: QPixmap | None,
        sync_state: SyncState,
        netcon: NetconWorker,
        web_overlay_server: WebOverlayServer | None = None,
        on_quit_callback=None,
    ):
        super().__init__()
        self.sync_state = sync_state
        self.netcon = netcon
        self._on_quit_callback = on_quit_callback
        self._quitting = False
        self._cfg_dirty = False
        self._last_jump_status = ""
        if web_overlay_server is None:
            self._owns_web_overlay_server = True
            self.web_overlay_server: WebOverlayServer | None = start_web_overlay_server()
        else:
            self._owns_web_overlay_server = False
            self.web_overlay_server = web_overlay_server

        self.cfg = load_overlay_cfg_file()
        self.netcon.set_auto_hide_radar(bool(self.cfg.get("radar_enabled", True)))

        self.pov_mode = True
        self.calib_mode = False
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
        self._tv_live_samples: deque[float] = deque(maxlen=TRUEVIEW_LIVE_WINDOW)
        self._tv_step_buf: list[float] = []
        self._tv_live_lead: float | None = None
        self._tv_detected_on: bool | None = None
        self._ticks_per_frame: float = 1.0
        self._display_hz: float = 120.0
        self._last_hz_check_ts: float = 0.0
        self._cs2_foreground: bool = False
        self._web_overlay_next_push_ts: float = 0.0
        self._radar_web_capture_pending: bool = False
        self._radar_web_captured_rgba: tuple[int, int, bytes] | None = None
        self._web_overlay_img_bufs: dict[int, QImage] = {}
        self._web_overlay_layer_sigs: dict[int, object] = {}
        self._web_overlay_last_canvas: tuple[int, int] = (0, 0)
        self._web_overlay_last_vmask: int = 0
        self._glyph_path_cache: dict[tuple[str, int], QPainterPath] = {}
        self._radar_bg_cache_key: tuple | None = None
        self._radar_bg_clip: QPainterPath | None = None
        self._radar_bg_brush: QRadialGradient | None = None
        self._hud_strafe_data_key: tuple | None = None
        self._hud_flash_data_key: tuple | None = None
        self._hud_voice_data_key: tuple | None = None
        self._hud_nade_data_key: tuple | None = None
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
        self._lock_schedules: dict[int, tuple[list[LockRoundEntry], list[int], dict[int, list[SaveSegment]], dict | None]] = {}
        self._round_next_starts: list[int | None] = []
        self._round_start_ticks: list[int] = []
        self._lock_rounds: list[LockRoundEntry] = []
        self._lock_kills: list[int] = []
        self._lock_last_kill_idx: int | None = None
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
        self.flash_overlay = UtilityHitOverlay(self)
        self.voice_overlay = VoiceOverlay(self)
        self.next_round_overlay = NextRoundOverlay(self)
        self.nade_chat_overlay = NadeChatOverlay(self)
        self.settings_win = RadarSettingsWindow(self)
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
            self.flash_overlay,
            self.voice_overlay,
            self.next_round_overlay,
            self.nade_chat_overlay,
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
        self.apply_settings(dict(DEFAULT_OVERLAY_CFG))

    @staticmethod
    def _sanitize_spec_name(name: str) -> str:
        return sanitize_spec_name(name)

    @property
    def _lock_death_delay(self) -> float:
        return float(self.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT))

    @_lock_death_delay.setter
    def _lock_death_delay(self, value: float) -> None:
        try:
            f = float(value)
            if not math.isfinite(f):
                return
        except (TypeError, ValueError):
            return
        clamped = max(
            PLAYER_LOCK_DEATH_DELAY_MIN,
            min(PLAYER_LOCK_DEATH_DELAY_MAX, int(round(f))),
        )
        self.cfg["player_lock_delay"] = clamped

    @property
    def _lock_save_skip(self) -> bool:
        return bool(self.cfg.get("player_lock_save_skip", PLAYER_LOCK_SAVE_SKIP_DEFAULT))

    @_lock_save_skip.setter
    def _lock_save_skip(self, value: bool) -> None:
        self.cfg["player_lock_save_skip"] = bool(value)

    @property
    def _lock_enemy_save_skip(self) -> bool:
        return bool(self.cfg.get("player_lock_enemy_save_skip", PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT))

    @_lock_enemy_save_skip.setter
    def _lock_enemy_save_skip(self, value: bool) -> None:
        self.cfg["player_lock_enemy_save_skip"] = bool(value)

    @property
    def _halftime_skip(self) -> bool:
        return bool(self.cfg.get("halftime_skip", HALFTIME_SKIP_DEFAULT))

    @_halftime_skip.setter
    def _halftime_skip(self, value: bool) -> None:
        self.cfg["halftime_skip"] = bool(value)

    @property
    def _lock_round_lead_auto(self) -> bool:
        norm = _normalize_round_lead(self.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT))
        return norm == PLAYER_LOCK_ROUND_LEAD_AUTO

    @_lock_round_lead_auto.setter
    def _lock_round_lead_auto(self, value: bool) -> None:
        if value:
            self.cfg["player_lock_round_lead"] = PLAYER_LOCK_ROUND_LEAD_AUTO
        elif self._lock_round_lead_auto:
            self.cfg["player_lock_round_lead"] = PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC

    @property
    def _lock_round_lead(self) -> float:
        norm = _normalize_round_lead(self.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT))
        return float(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC) if norm == PLAYER_LOCK_ROUND_LEAD_AUTO else float(norm)

    @_lock_round_lead.setter
    def _lock_round_lead(self, value: str | int | float) -> None:
        self.cfg["player_lock_round_lead"] = _normalize_round_lead(value)

    def _compute_round_save_segments(self, ri: int, t_idx: int) -> list[SaveSegment]:
        if ri < 0 or ri + 1 >= len(self.rounds) or ri >= len(self._round_facts):
            return []
        r = self.rounds[ri]
        rf = self._round_facts[ri]
        tr = max(1.0, self.tickrate)
        fe = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
        re_act = int(r["end_tick"]) - 128
        if re_act <= fe + int(20.0 * tr):
            return []

        winner = int(rf.get("winner", 0))
        reason = str(rf.get("reason", "unknown"))
        plant_t = rf.get("plant_tick")
        ct_end = int(rf.get("ct_end", 0))
        t_end = int(rf.get("t_end", 0))

        pf = rf.get("players", {}).get(str(t_idx))
        if not pf:
            return []
        pov_team = int(pf.get("fe_team", 0))
        ever_alive = bool(pf.get("fe_ever_alive", False))
        death_tick = pf.get("fe_death_tick")
        en_outnumbered_tick = pf.get("en_outnumbered_tick")
        spot_ticks = pf.get("spot_ticks") or ()

        if not ever_alive or winner == 0:
            return []

        is_enemy_save = pov_team == winner
        source: Literal["self", "enemy"] = "enemy" if is_enemy_save else "self"

        combat_death_tick = int(death_tick) if death_tick is not None else None
        if combat_death_tick is not None and reason == "exploded" and combat_death_tick >= re_act - 8:
            combat_death_tick = None

        if combat_death_tick is not None:
            return []

        if not is_enemy_save:
            if pov_team == 3 and reason == "exploded" and plant_t is not None:
                save_gate = int(plant_t)
            else:
                return []
        else:
            if pov_team == 2 and reason == "exploded" and plant_t is not None and ct_end > 0:
                save_gate = int(plant_t)
            elif pov_team == 3 and reason == "time_expired" and t_end > 0:
                save_gate = int(en_outnumbered_tick) if en_outnumbered_tick is not None else (fe + int(30.0 * tr))
            else:
                return []

        end_tick_lim = re_act

        combat_ticks: list[int] = []
        if 0 <= t_idx < len(self.kills):
            for tk in self.kills[t_idx]:
                if fe <= int(tk) <= end_tick_lim:
                    combat_ticks.append(int(tk))

        def _collect_fight_ticks(ticks_list: list[int]):
            lo = bisect.bisect_left(ticks_list, fe)
            hi = bisect.bisect_right(ticks_list, end_tick_lim)
            for tk in ticks_list[lo:hi]:
                combat_ticks.append(int(tk))

        if 0 <= t_idx < len(self._shot_ticks):
            _collect_fight_ticks(self._shot_ticks[t_idx])
        if 0 <= t_idx < len(self.bullet_hits):
            _collect_fight_ticks(self.bullet_hits[t_idx])
        if 0 <= t_idx < len(self._flash_hit_ticks):
            _collect_fight_ticks(self._flash_hit_ticks[t_idx])
        if 0 <= t_idx < len(self._he_hit_ticks):
            _collect_fight_ticks(self._he_hit_ticks[t_idx])
        if 0 <= t_idx < len(self._fire_hit_ticks):
            _collect_fight_ticks(self._fire_hit_ticks[t_idx])

        nade_ticks_p: list[int] = []
        n_lo = bisect.bisect_left(self._nade_throw_ticks, fe)
        n_hi = bisect.bisect_right(self._nade_throw_ticks, end_tick_lim)
        for ev in self.nade_throws[n_lo:n_hi]:
            if int(ev[1]) == t_idx:
                nade_ticks_p.append(int(ev[0]))

        team_act_ticks: list[int] = []
        if is_enemy_save:
            team_cut = end_tick_lim - int(3.0 * tr)
            for p_kills in self.kills:
                for tk in p_kills:
                    itk = int(tk)
                    if fe <= itk <= team_cut:
                        team_act_ticks.append(itk)
            for be in self.bomb_events:
                if be.get("type") == "bomb_defused":
                    bt = int(be["tick"])
                    if fe <= bt <= end_tick_lim:
                        team_act_ticks.append(bt)

        activity = (
            combat_ticks
            + nade_ticks_p
            + [int(tk) for tk in spot_ticks if int(tk) <= end_tick_lim]
            + team_act_ticks
        )

        grace = int(round(SAVE_SKIP_GRACE_SEC * tr))
        cd = int(round((SAVE_SKIP_FADE_IN_SEC + SAVE_SKIP_COUNTDOWN_SEC) * tr))
        min_skip_end = int(round(SAVE_SKIP_MIN_END_SEC * tr))

        last_act = max((a for a in activity if save_gate <= a < end_tick_lim), default=save_gate)
        trig = last_act + grace
        exec_t = trig + cd
        if (re_act - exec_t) >= min_skip_end:
            return [SaveSegment(trigger_tick=trig, execute_tick=exec_t, source=source)]
        return []

    def _build_player_lock_schedule(
        self,
        t_idx: int,
    ) -> tuple[
        list[LockRoundEntry],
        list[int],
        dict[int, list[SaveSegment]],
        dict | None,
    ]:
        lock_rounds: list[LockRoundEntry] = []
        lock_kills = list(self.kills[t_idx]) if 0 <= t_idx < len(self.kills) else []
        lock_save_segments: dict[int, list[SaveSegment]] = {}
        t_key = str(t_idx)

        for ri, r in enumerate(self.rounds):
            r_start = int(r["start_tick"])
            r_end = int(r["end_tick"])
            rf = self._round_facts[ri] if ri < len(self._round_facts) else None
            next_rs = rf.get("next_round_start") if rf is not None else None
            pf = rf.get("players", {}).get(t_key) if rf is not None else None
            death_tick = int(pf["death_tick"]) if (pf and pf.get("death_tick") is not None) else None
            ever_alive = bool(pf.get("ever_alive", False)) if pf else False
            lock_rounds.append(
                LockRoundEntry(
                    start_tick=r_start,
                    end_tick=r_end,
                    death_tick=death_tick,
                    ever_alive=ever_alive,
                    next_round_start=next_rs,
                )
            )
            segs = self._compute_round_save_segments(ri, t_idx)
            if segs:
                lock_save_segments[ri] = segs

        final_info: dict | None = None
        if lock_rounds and len(self._round_facts) >= len(lock_rounds):
            last_ri = len(lock_rounds) - 1
            last_round = lock_rounds[last_ri]
            if last_round.ever_alive and last_round.death_tick is not None:
                rf_last = self._round_facts[last_ri]
                winner = int(rf_last.get("winner", 0))
                players_facts = rf_last.get("players", {})
                pf_last = players_facts.get(t_key)
                pov_team = int(pf_last.get("team", 0)) if pf_last else 0
                sid_by_idx = {int(p["idx"]): str(p.get("steamid", "")) for p in self.players}
                scored_tm: list[tuple[tuple[int, int, int], str]] = []
                if pov_team in (2, 3):
                    for pid_s, p_fact in players_facts.items():
                        pid = int(pid_s)
                        last_tk = int(p_fact.get("last_alive_tick", -1))
                        if pid == t_idx or int(p_fact.get("team", 0)) != pov_team or last_tk < 0:
                            continue
                        sid = sid_by_idx.get(pid, "")
                        if not sid:
                            continue
                        k_list = self.kills[pid] if 0 <= pid < len(self.kills) else ()
                        last_k = max(
                            (int(kt) for kt in k_list if int(last_round.death_tick) <= int(kt) <= last_round.end_tick),
                            default=-1,
                        )
                        end_al = 1 if p_fact.get("end_alive") else 0
                        scored_tm.append(((end_al, last_k, last_tk), sid))
                scored_tm.sort(key=lambda item: item[0], reverse=True)
                final_info = {
                    "ri": last_ri,
                    "death_tick": int(last_round.death_tick),
                    "r_end": int(last_round.end_tick),
                    "pov_team": pov_team,
                    "won": bool(winner != 0 and pov_team == winner),
                    "priority_sids": [sid for _, sid in scored_tm],
                }

        return (lock_rounds, lock_kills, lock_save_segments, final_info)

    def _build_all_lock_schedules(self):
        self._lock_schedules = {}
        for p in self.players:
            p_idx = int(p["idx"])
            self._lock_schedules[p_idx] = self._build_player_lock_schedule(p_idx)

    def _rebuild_lock_schedule(self):
        self._lock_rounds = []
        self._lock_kills = []
        self._lock_save_segments = {}
        self._lock_cancelled_save_skips = set()
        self._lock_cancelled_death_skips = set()
        self._skip_cancel_active_id = None
        self._skip_cancel_prev_down.clear()
        self._lock_last_kill_idx = None
        self._lock_jump_cooldown_until = 0.0
        self._lock_pending_target_tick = None
        self._lock_jump_sent_ts = 0.0
        self._lock_auto_jumped_target = None
        self._lock_auto_jumped_ts = 0.0
        self._lock_auto_jump_retries = 0
        self._lock_spec_attempt = 0
        self._lock_final_round_info = None
        self._lock_final_spec_sid = ""
        self._lock_final_spec_attempt = 0
        self._lock_final_pause_cancelled = False
        self._lock_final_paused = False
        self._final_pause_shown_key = None
        self._final_pause_shown_ts = 0.0
        self._lock_target_idx = self.sid_to_idx.get(self._lock_target_sid) if self._lock_target_sid else None
        if self._lock_target_idx is None:
            self._lock_target_name = ""
            self._lock_target_accid = None
            return
        pl = next((p for p in self.players if p["idx"] == self._lock_target_idx), None)
        self._lock_target_name = str(pl.get("name", "")) if pl else ""
        self._lock_target_accid = _steamid64_to_accountid(self._lock_target_sid)

        t_idx = self._lock_target_idx
        sched = self._lock_schedules.get(t_idx)
        if sched is None:
            sched = self._build_player_lock_schedule(t_idx)
            self._lock_schedules[t_idx] = sched
        rounds, kills, save_segs, final_info = sched
        self._lock_rounds = list(rounds)
        self._lock_kills = list(kills)
        self._lock_save_segments = {k: list(v) for k, v in save_segs.items()}
        if final_info is not None:
            fi_copy = dict(final_info)
            fi_copy["priority_sids"] = list(final_info.get("priority_sids", ()))
            self._lock_final_round_info = fi_copy
        else:
            self._lock_final_round_info = None

    def _current_round_start_tick(self, tick: int) -> int:
        if not self._round_start_ticks:
            return 0
        pos = bisect.bisect_right(self._round_start_ticks, tick) - 1
        return self._round_start_ticks[pos] if pos >= 0 else 0

    def _skip_freezetime_enabled(self) -> bool:
        return self._lock_round_lead_auto or self._lock_round_lead < float(PLAYER_LOCK_ROUND_LEAD_MAX)

    def _round_freeze_window(self, ri: int) -> tuple[int, int]:
        r = self.rounds[ri]
        freeze_end = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
        max_lead = int(round(PLAYER_LOCK_ROUND_LEAD_MAX * self.tickrate))
        freeze_start = max(1, freeze_end - max_lead)
        if ri > 0:
            prev_nrs = self._round_next_starts[ri - 1] if (ri - 1) < len(self._round_next_starts) else None
            if prev_nrs is not None and prev_nrs < freeze_end:
                freeze_start = max(freeze_start, prev_nrs)
            else:
                freeze_start = max(freeze_start, int(self.rounds[ri - 1]["end_tick"]) + 32)
        return (freeze_start, freeze_end)

    def _round_auto_voice_pidxs(self, ri: int, freeze_end: int) -> set[int]:
        mode = str(self.cfg.get("voice_mode", "team"))
        if mode == "off":
            return set()
        if self._voice_solo:
            return set(self._voice_solo)
        if mode == "all":
            return {int(p["idx"]) for p in self.players} - self._voice_muted
        ref_idx = self._lock_target_idx if (self._lock_enabled and self._lock_target_idx is not None) else self.pov_idx
        team_pidxs: set[int] = set()
        if self.frames and self._frame_ticks:
            fi = min(bisect.bisect_left(self._frame_ticks, freeze_end), len(self.frames) - 1)
            p_states = self.frames[fi][2]
            ref_st = next((p for p in p_states if int(p[0]) == ref_idx), None)
            if ref_st is not None:
                ref_team = int(ref_st[5])
                team_pidxs = {int(p[0]) for p in p_states if int(p[5]) == ref_team}
        if not team_pidxs:
            ref_pl = next((p for p in self.players if int(p.get("idx", -1)) == ref_idx), None)
            ref_team = int(ref_pl.get("init_team", 0)) if ref_pl else 0
            if ref_team in (2, 3):
                team_pidxs = {int(p["idx"]) for p in self.players if int(p.get("init_team", 0)) == ref_team}
        team_pidxs.add(ref_idx)
        return team_pidxs - self._voice_muted

    def _compute_round_entry_tick(self, ri: int) -> int:
        freeze_start, freeze_end = self._round_freeze_window(ri)
        if not self._lock_round_lead_auto:
            lead = int(round(self._lock_round_lead * self.tickrate))
            return max(freeze_start, freeze_end - lead)
        fallback_lead = int(round(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC * self.tickrate))
        fallback_entry = max(freeze_start, freeze_end - fallback_lead)
        if not self.has_voice or not self.voice_intervals or freeze_start >= freeze_end:
            return fallback_entry
        eligible = self._round_auto_voice_pidxs(ri, freeze_end)
        if not eligible:
            return fallback_entry
        carry_min_ticks = int(round(0.5 * self.tickrate))
        first_voice: int | None = None
        for p_idx in eligible:
            if not (0 <= p_idx < len(self.voice_intervals)) or p_idx >= len(self._voice_starts):
                continue
            starts = self._voice_starts[p_idx]
            if not starts:
                continue
            p_ivs = self.voice_intervals[p_idx]
            pos = bisect.bisect_left(starts, freeze_start)
            if pos > 0 and int(p_ivs[pos - 1][1]) >= freeze_start + carry_min_ticks:
                return freeze_start
            if pos < len(starts):
                v_start = int(starts[pos])
                if v_start < freeze_end and (first_voice is None or v_start < first_voice):
                    first_voice = v_start
        if first_voice is None:
            return fallback_entry
        pre_ticks = int(round(PLAYER_LOCK_ROUND_LEAD_VOICE_PRE_SEC * self.tickrate))
        return max(freeze_start, first_voice - pre_ticks)

    def _round_entry_tick(self, ri: int) -> int:
        if ri < 0 or ri >= len(self.rounds):
            return 1
        if self._lock_round_lead_auto:
            ref_idx = self._lock_target_idx if (self._lock_enabled and self._lock_target_idx is not None) else self.pov_idx
            cache_key: tuple = (
                True,
                ref_idx,
                str(self.cfg.get("voice_mode", "team")),
                frozenset(self._voice_muted),
                frozenset(self._voice_solo),
                len(self.rounds),
            )
        else:
            cache_key = (False, self._lock_round_lead, len(self.rounds))
        if self._round_entry_cache_key != cache_key or len(self._round_entry_cache) != len(self.rounds):
            self._round_entry_cache = [self._compute_round_entry_tick(i) for i in range(len(self.rounds))]
            self._round_entry_cache_key = cache_key
        return self._round_entry_cache[ri]

    def _round_lead_sec(self, ri: int) -> float:
        if not self._lock_round_lead_auto:
            return self._lock_round_lead
        if ri < 0 or ri >= len(self.rounds):
            return float(PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC)
        freeze_end = int(self.rounds[ri].get("freeze_end_tick", int(self.rounds[ri]["start_tick"]) + 192))
        return max(0.0, (freeze_end - self._round_entry_tick(ri)) / max(1.0, self.tickrate))

    def _jump_locked_to(
        self,
        target_tick: int,
        now: float | None = None,
        obs_slots: dict[str, int] | None = None,
        p_names: dict[str, str] | None = None,
    ) -> bool:
        if now is None:
            now = time.monotonic()
        tick_i = max(1, int(target_tick))
        cmds = [f"demo_gototick {tick_i}", "demo_resume"]
        if self._lock_enabled and self._lock_target_idx is not None:
            if obs_slots is None or p_names is None:
                with self.sync_state.lock:
                    if obs_slots is None:
                        obs_slots = dict(self.sync_state.gsi_observer_slots)
                    if p_names is None:
                        p_names = dict(self.sync_state.gsi_player_names)
            cmds.extend(
                self._build_spec_commands(
                    self._lock_target_sid,
                    self._lock_target_name,
                    obs_slots,
                    p_names,
                    attempt=0,
                    lock_accid=self._lock_target_accid,
                )
            )
        sent = bool(self.netcon.send_cmd("; ".join(cmds)))
        if not sent:
            self._last_jump_status = "disconnected"
            return False
        self._last_jump_status = "ok"
        self._lock_pending_target_tick = target_tick
        self._lock_jump_sent_ts = now
        self._lock_jump_cooldown_until = now + 3.0
        self._lock_last_enforce_ts = 0.0
        self._lock_final_spec_sid = ""
        self._lock_final_spec_attempt = 0
        self._lock_final_pause_cancelled = False
        self._lock_final_paused = False
        self._final_pause_shown_key = None
        return True

    def locked_kill_count(self) -> int:
        return len(self._lock_kills) if (self._lock_enabled and self._lock_target_idx is not None) else 0

    def _effective_display_tick(self, now: float | None = None) -> int:
        if now is None:
            now = time.monotonic()
        cur_tick = int(round(self._exact_tick))
        pending = self._lock_pending_target_tick
        if pending is not None and now < self._lock_jump_cooldown_until:
            arrived = self._pos_match_ts > self._lock_jump_sent_ts and (pending - 96) <= cur_tick <= (pending + 450)
            if not arrived:
                return pending
        return cur_tick

    def current_round_info(self) -> tuple[int, int] | None:
        if not self.rounds:
            return None
        n_rounds = len(self.rounds)
        base_tick = self._effective_display_tick()
        post_round_ticks = int(round(5.0 * self.tickrate))
        cur_ri = 0
        for i in range(1, n_rounds):
            prev_end = int(self.rounds[i - 1]["end_tick"])
            entry_i = self._round_entry_tick(i)
            next_rs = self._round_next_starts[i - 1] if (i - 1) < len(self._round_next_starts) else None
            if next_rs is not None:
                boundary = min(entry_i, next_rs)
            else:
                boundary = max(prev_end + 1, min(entry_i - 64, prev_end + post_round_ticks))
            if base_tick >= boundary:
                cur_ri = i
            else:
                break
        return (cur_ri + 1, n_rounds)

    def current_locked_kill_info(self) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None:
            return None
        kills = self._lock_kills
        total = len(kills)
        if total == 0:
            return (0, 0)
        now = time.monotonic()
        base_tick = self._effective_display_tick(now)
        lead_ticks = int(round(PLAYER_LOCK_KILL_LEAD_SEC * self.tickrate))
        ki = self._lock_last_kill_idx
        ki_in_lead = (
            ki is not None
            and 0 <= ki < total
            and base_tick < kills[ki]
            and (
                (self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until)
                or (kills[ki] - lead_ticks - 96 <= base_tick)
            )
        )
        if ki_in_lead:
            return (ki + 1, total)
        return (bisect.bisect_right(kills, base_tick), total)

    def jump_locked_round(self, delta: int) -> tuple[int, int] | None:
        if not self.rounds:
            self._last_jump_status = "no_rounds"
            return None
        if delta == 0:
            self._last_jump_status = "ok"
            return None
        n_rounds = len(self.rounds)
        now = time.monotonic()
        if self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until:
            base_tick = self._lock_pending_target_tick
        else:
            base_tick = int(round(self._exact_tick))
        if base_tick < self._round_entry_tick(0) - 32:
            cur_ri = -1
        else:
            cur_ri = 0
            for i in range(n_rounds):
                if self._round_entry_tick(i) <= base_tick + 32:
                    cur_ri = i
                else:
                    break
        if delta > 0 and cur_ri >= n_rounds - 1:
            self._last_jump_status = "at_last"
            return None
        if delta < 0 and cur_ri <= 0:
            self._last_jump_status = "at_first"
            return None
        target_ri = max(0, min(n_rounds - 1, cur_ri + delta))
        target_tick = self._round_entry_tick(target_ri)
        if not self._jump_locked_to(target_tick, now):
            return None
        self._lock_last_kill_idx = None
        self._on_manual_seek(target_tick)
        return (target_ri + 1, n_rounds)

    def _jump_to_locked_kill_index(self, target_ki: int, now: float) -> tuple[int, int] | None:
        kills = self._lock_kills
        lead_ticks = int(round(PLAYER_LOCK_KILL_LEAD_SEC * self.tickrate))
        k_tick = kills[target_ki]
        target_tick = max(1, k_tick - lead_ticks)
        for ri, r in enumerate(self.rounds):
            nrs = self._round_next_starts[ri] if ri < len(self._round_next_starts) else None
            upper = max(int(r["end_tick"]) + 192, nrs - 1) if nrs is not None else int(r["end_tick"]) + 192
            if int(r["start_tick"]) - 320 <= k_tick <= upper:
                if ri > 0:
                    target_tick = max(target_tick, int(self.rounds[ri - 1]["end_tick"]) + 32)
                break
        if not self._jump_locked_to(target_tick, now):
            return None
        self._lock_last_kill_idx = target_ki
        self._on_manual_seek(target_tick)
        return (target_ki + 1, len(kills))

    def jump_to_locked_kill(self, kill_num_1based: int) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None or not self._lock_kills:
            self._last_jump_status = "no_kill"
            return None
        target_ki = max(0, min(len(self._lock_kills) - 1, int(kill_num_1based) - 1))
        return self._jump_to_locked_kill_index(target_ki, time.monotonic())

    def jump_locked_kill(self, delta: int) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None or not self._lock_kills:
            self._last_jump_status = "no_kill"
            return None
        if delta == 0:
            self._last_jump_status = "ok"
            return None
        now = time.monotonic()
        kills = self._lock_kills
        lead_ticks = int(round(PLAYER_LOCK_KILL_LEAD_SEC * self.tickrate))
        cur_tick = int(round(self._exact_tick))
        ki = self._lock_last_kill_idx
        ki_active = (
            ki is not None
            and 0 <= ki < len(kills)
            and (
                (self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until)
                or (kills[ki] - lead_ticks - 96 <= cur_tick <= kills[ki] + 64)
            )
        )
        if ki_active:
            target_ki = ki + delta
            if target_ki < 0 or target_ki >= len(kills):
                self._last_jump_status = "no_kill"
                return None
        elif delta > 0:
            pos = bisect.bisect_right(kills, cur_tick + 32) + (delta - 1)
            if pos >= len(kills):
                self._last_jump_status = "no_kill"
                return None
            target_ki = pos
        else:
            pos = bisect.bisect_left(kills, cur_tick - 32) + delta
            if pos < 0:
                self._last_jump_status = "no_kill"
                return None
            target_ki = pos

        return self._jump_to_locked_kill_index(target_ki, now)

    def set_player_lock(
        self,
        enabled: bool,
        target_sid: str = "",
        death_delay_sec: float | None = None,
        round_lead: str | int | float | None = None,
        save_skip: bool | None = None,
        enemy_save_skip: bool | None = None,
        halftime_skip: bool | None = None,
    ):
        prev_enabled = self._lock_enabled
        prev_sid = self._lock_target_sid
        prev_lead_pair = (self._lock_round_lead_auto, self._lock_round_lead)

        want_enabled = bool(enabled)
        self._lock_target_sid = str(target_sid or "") if want_enabled else ""
        if death_delay_sec is not None:
            self._lock_death_delay = float(death_delay_sec)
        if save_skip is not None:
            self._lock_save_skip = bool(save_skip)
        if enemy_save_skip is not None:
            self._lock_enemy_save_skip = bool(enemy_save_skip)
        if halftime_skip is not None:
            self._halftime_skip = bool(halftime_skip)
        if round_lead is not None:
            self.cfg["player_lock_round_lead"] = _normalize_round_lead(round_lead)
        if (self._lock_round_lead_auto, self._lock_round_lead) != prev_lead_pair:
            self._round_entry_cache_key = None

        target_changed = self._lock_target_sid != prev_sid
        if target_changed or (want_enabled and not prev_enabled) or (want_enabled and not self._lock_rounds and bool(self._lock_target_sid)):
            self._rebuild_lock_schedule()

        self._lock_enabled = bool(want_enabled and self._lock_target_idx is not None)
        enabled_changed = self._lock_enabled != prev_enabled

        if target_changed or enabled_changed:
            self._lock_last_enforce_ts = 0.0
            self._lock_last_mode_ts = 0.0
            if self._lock_enabled and self._lock_target_idx is not None:
                if self.pov_idx != self._lock_target_idx:
                    self.pov_idx = self._lock_target_idx
                    self._reset_trueview_live_state(clear_detected=False)
                self._last_frame_floor = -1
                if self.frames:
                    cur_floor = max(0, min(len(self.frames) - 1, int(self.exact_frame)))
                    self._update_last_seen_and_deaths(cur_floor)
                self._sync_voice_cvars(in_menu=self._last_voice_in_menu)
                self._refresh_hud_overlays(force=True)
                self.update()
                with self.sync_state.lock:
                    obs_slots = dict(self.sync_state.gsi_observer_slots)
                    p_names = dict(self.sync_state.gsi_player_names)
                cmds = self._build_spec_commands(
                    self._lock_target_sid,
                    self._lock_target_name,
                    obs_slots,
                    p_names,
                    attempt=0,
                    lock_accid=self._lock_target_accid,
                )
                self.netcon.send_cmd("; ".join(cmds))
            elif prev_enabled:
                self.netcon.send_cmd("spec_lock_to_accountid 0")
        elif self._lock_enabled and self._lock_target_idx is not None:
            self._refresh_hud_overlays(force=True)
            self.update()

    def _build_spec_cmd_for(
        self,
        target_sid: str,
        target_name: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        attempt: int,
    ) -> str:
        return build_spec_cmd_for(target_sid, target_name, obs_slots, p_names, attempt)

    def _build_spec_commands(
        self,
        target_sid: str,
        target_name: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        attempt: int = 0,
        *,
        lock_accid: int | None = None,
        force_lock_zero: bool = False,
    ) -> list[str]:
        return build_spec_commands(
            target_sid,
            target_name,
            obs_slots,
            p_names,
            attempt,
            lock_accid=lock_accid,
            force_lock_zero=force_lock_zero,
        )

    def _build_spec_player_cmd(self, obs_slots: dict[str, int], p_names: dict[str, str], attempt: int) -> str:
        return self._build_spec_cmd_for(self._lock_target_sid, self._lock_target_name, obs_slots, p_names, attempt)

    def _pick_alive_teammate(
        self,
        fi: int,
        pov_team: int,
        priority_sids: list[str],
        current_sid: str = "",
    ) -> tuple[str, int | None, str] | None:
        if not self.frames or not (0 <= fi < len(self.frames)) or pov_team not in (2, 3):
            return None
        alive_by_sid: dict[str, str] = {}
        for p in self.frames[fi][2]:
            pid, tm, al = int(p[0]), int(p[5]), int(p[6])
            if pid == self._lock_target_idx or al != 1 or tm != pov_team:
                continue
            pl = next((item for item in self.players if int(item.get("idx", -1)) == pid), None)
            if pl is None:
                continue
            sid = str(pl.get("steamid", ""))
            if sid:
                alive_by_sid[sid] = str(pl.get("name", ""))
        if not alive_by_sid:
            return None
        chosen_sid = current_sid if current_sid in alive_by_sid else ""
        if not chosen_sid:
            chosen_sid = next((s for s in priority_sids if s in alive_by_sid), "")
        if not chosen_sid:
            chosen_sid = next(iter(alive_by_sid))
        accid = _steamid64_to_accountid(chosen_sid)
        return (chosen_sid, accid, alive_by_sid[chosen_sid])

    def _is_enemy_sid(self, sid: str, fi: int, pov_team: int) -> bool:
        if not sid or pov_team not in (2, 3) or not self.frames or not (0 <= fi < len(self.frames)):
            return False
        idx = self.sid_to_idx.get(sid)
        if idx is None:
            return False
        pst = next((p for p in self.frames[fi][2] if int(p[0]) == idx), None)
        return bool(pst is not None and int(pst[5]) != pov_team)

    def _enforce_teammate_spec(
        self,
        now: float,
        fi: int,
        pov_team: int,
        priority_sids: list[str],
        obs_sid: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        only_if_enemy: bool = False,
    ):
        picked = self._pick_alive_teammate(fi, pov_team, priority_sids, self._lock_final_spec_sid)
        if picked is None:
            self._lock_final_spec_sid = ""
            return
        if only_if_enemy and not self._is_enemy_sid(obs_sid, fi, pov_team):
            return
        tm_sid, tm_accid, tm_name = picked
        self._lock_final_spec_sid = tm_sid
        if obs_sid != tm_sid:
            if now - self._lock_last_enforce_ts >= 0.15:
                cmds = self._build_spec_commands(
                    tm_sid,
                    tm_name,
                    obs_slots,
                    p_names,
                    attempt=self._lock_final_spec_attempt,
                    lock_accid=tm_accid,
                    force_lock_zero=True,
                )
                self.netcon.send_cmd("; ".join(cmds))
                self._lock_last_enforce_ts = now
                self._lock_last_mode_ts = now
                self._lock_final_spec_attempt += 1
        else:
            self._lock_final_spec_attempt = 0
            if now - self._lock_last_mode_ts >= 0.25:
                self.netcon.send_cmd("spec_mode 2")
                self._lock_last_mode_ts = now

    def _find_lock_round_index(self, cur_tick: int) -> int:
        ri = 0
        for idx_r, item in enumerate(self._lock_rounds):
            round_floor = min(item.start_tick, self._round_entry_tick(idx_r)) - 64
            if round_floor <= cur_tick:
                ri = idx_r
            else:
                break
        return ri

    def _clear_skip_banner(self):
        self.next_round_overlay.active_skip = None
        self._hud_paint_sigs.pop("next_round_enabled", None)
        if not self.calib_mode and self.next_round_overlay.isVisible():
            self.next_round_overlay.hide()

    def _on_manual_seek(self, new_tick: int, *, clear_pending: bool = False):
        if clear_pending:
            self._lock_pending_target_tick = None
        self._lock_auto_jumped_target = None
        self._lock_auto_jump_retries = 0
        self._death_skip_shown_key = None
        self._final_pause_shown_key = None
        self._skip_cancel_active_id = None
        self._skip_cancel_prev_down.clear()

        cur_ri = self._find_lock_round_index(new_tick) if self._lock_rounds else -1
        delay_ticks = int(round(self._lock_death_delay * self.tickrate))

        # Reconcile death skip cancellations; guard against silent skip past deadline.
        new_cancelled_death: set[tuple[int, int]] = {
            (ri, dt)
            for ri, dt in self._lock_cancelled_death_skips
            if ri == cur_ri and new_tick >= dt + delay_ticks
        }
        if 0 <= cur_ri < len(self._lock_rounds):
            lr = self._lock_rounds[cur_ri]
            if lr.ever_alive and lr.death_tick is not None and new_tick >= int(lr.death_tick) + delay_ticks:
                new_cancelled_death.add((cur_ri, int(lr.death_tick)))
        self._lock_cancelled_death_skips = new_cancelled_death

        # Reconcile save/enemy save skip cancellations; guard against silent skip past exec_t.
        save_exec_by_key: dict[tuple[int, int], int] = {
            (cur_ri, seg.trigger_tick): seg.execute_tick
            for seg in self._lock_save_segments.get(cur_ri, ())
        }
        new_cancelled_save: set[tuple[int, int]] = {
            key
            for key in self._lock_cancelled_save_skips
            if key in save_exec_by_key and new_tick >= save_exec_by_key[key]
        }
        for key, exec_t in save_exec_by_key.items():
            if new_tick >= exec_t:
                new_cancelled_save.add(key)
        self._lock_cancelled_save_skips = new_cancelled_save

        # Reconcile halftime skip cancellations; guard against silent skip past exec_t.
        new_cancelled_ht: set[int] = {
            ri
            for ri in self._cancelled_halftime_skips
            if ri in self._halftime_segments
            and self._halftime_segments[ri][1] <= new_tick < self._halftime_segments[ri][2]
        }
        for ri, (_, exec_t, next_rs) in self._halftime_segments.items():
            if exec_t <= new_tick < next_rs:
                new_cancelled_ht.add(ri)
        self._cancelled_halftime_skips = new_cancelled_ht

        # Reconcile final match-end pause state.
        fin = self._lock_final_round_info
        if fin is not None:
            fin_dt = int(fin["death_tick"])
            if cur_ri != fin["ri"] or new_tick < fin_dt + delay_ticks:
                self._lock_final_pause_cancelled = False
                self._lock_final_paused = False
            elif new_tick >= fin_dt + delay_ticks:
                self._lock_final_pause_cancelled = True

    def _advance_pending_auto_jump_state(self, cur_tick: int, now: float) -> bool:
        if self._lock_pending_target_tick is not None:
            pending = self._lock_pending_target_tick
            if (pending - 96) <= cur_tick <= (pending + 450):
                self._lock_pending_target_tick = None
                self._lock_last_enforce_ts = 0.0
                self._lock_auto_jumped_target = None
                self._lock_auto_jump_retries = 0
            elif now < self._lock_jump_cooldown_until + 2.5:
                return False
            else:
                self._lock_pending_target_tick = None

        if self._lock_auto_jumped_target is not None and (
            cur_tick >= self._lock_auto_jumped_target + 128 or cur_tick < self._lock_auto_jumped_target - 5000
        ):
            self._lock_auto_jumped_target = None
            self._lock_auto_jump_retries = 0
        return True

    def _trigger_auto_jump(
        self,
        target_tick: int,
        now: float,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        in_freeze_lead: bool = False,
    ) -> bool:
        is_retry = target_tick == self._lock_auto_jumped_target
        if is_retry:
            if (
                self._lock_pending_target_tick is not None
                or self._lock_auto_jump_retries >= 1
                or (now - self._lock_auto_jumped_ts) < max(5.0, self._lock_death_delay + 2.0)
                or in_freeze_lead
            ):
                return False
        if not self._jump_locked_to(target_tick, now, obs_slots, p_names):
            return False
        if is_retry:
            self._lock_auto_jump_retries += 1
        else:
            self._lock_auto_jumped_target = target_tick
            self._lock_auto_jump_retries = 0
        self._lock_auto_jumped_ts = now
        self._lock_last_kill_idx = None
        return True

    def _compute_smoothstep_fade(
        self, elapsed_ticks: float, total_ticks: float, shown_ts: float, now: float
    ) -> tuple[float, float, float]:
        tr = max(1.0, self.tickrate)
        progress = max(0.0, min(1.0, elapsed_ticks / total_ticks))
        rem_sec = max(0.0, (total_ticks - elapsed_ticks) / tr)
        elapsed_sec = elapsed_ticks / tr
        fade_sec = min(float(DEATH_SKIP_FADE_IN_SEC), max(0.25, float(self._lock_death_delay) * 0.45))
        wall_elapsed = max(0.0, now - shown_ts)
        vis_elapsed = min(elapsed_sec, wall_elapsed) if self._is_playing else elapsed_sec
        t_fade = max(0.0, min(1.0, vis_elapsed / max(0.05, fade_sec)))
        fade_alpha = t_fade * t_fade * (3.0 - 2.0 * t_fade)
        return (progress, rem_sec, fade_alpha)

    def _compute_fade_countdown(
        self, trig: int, exec_t: int, fade_sec: float, count_sec: float
    ) -> tuple[float, float, float]:
        tr = max(1.0, self.tickrate)
        elapsed_sec = (self._exact_tick - float(trig)) / tr
        if elapsed_sec < fade_sec:
            t_fade = max(0.0, min(1.0, elapsed_sec / max(0.05, fade_sec)))
            fade_alpha = 1.0 - (1.0 - t_fade) * (1.0 - t_fade)
            return (0.0, count_sec, fade_alpha)
        cd_elapsed = elapsed_sec - fade_sec
        progress = max(0.0, min(1.0, cd_elapsed / max(0.1, count_sec)))
        rem_sec = max(0.0, (float(exec_t) - self._exact_tick) / tr)
        return (progress, rem_sec, 1.0)

    def _update_player_lock(
        self,
        now: float,
        gsi_ok: bool,
        activity: str,
        obs_sid: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
        gsi_phase: str = "",
        gsi_phase_ends_in: float = -1.0,
        gsi_phase_fresh: bool = False,
    ):
        if not self._lock_enabled or self._lock_target_idx is None or not gsi_ok or activity == "menu" or not self.frames:
            return
        fi = max(0, min(len(self.frames) - 1, int(self.exact_frame)))
        pst = next((p for p in self.frames[fi][2] if p[0] == self._lock_target_idx), None)
        target_alive_now = bool(pst and pst[6] == 1)

        if target_alive_now and not self.calib_mode:
            self._lock_final_spec_sid = ""
            if obs_sid != self._lock_target_sid:
                if now - self._lock_last_enforce_ts >= 0.12:
                    cmds = self._build_spec_commands(
                        self._lock_target_sid,
                        self._lock_target_name,
                        obs_slots,
                        p_names,
                        attempt=self._lock_spec_attempt,
                        lock_accid=self._lock_target_accid if self._lock_spec_attempt == 0 else None,
                    )
                    self.netcon.send_cmd("; ".join(cmds))
                    self._lock_last_enforce_ts = now
                    self._lock_last_mode_ts = now
                    self._lock_spec_attempt += 1
            else:
                self._lock_spec_attempt = 0
                if now - self._lock_last_mode_ts >= 0.25:
                    self.netcon.send_cmd("spec_mode 2")
                    self._lock_last_mode_ts = now

        if not self._is_playing or self.calib_mode or not self._lock_rounds:
            return

        cur_tick = int(round(self._exact_tick))
        if not self._advance_pending_auto_jump_state(cur_tick, now):
            return

        if now < self._lock_jump_cooldown_until:
            return

        skip_freezetime = self._skip_freezetime_enabled()

        def _in_freeze_lead(target_ri: int, pad: float = 1.5) -> bool:
            return (
                gsi_phase_fresh
                and gsi_phase == "freezetime"
                and 0.0 <= gsi_phase_ends_in <= (self._round_lead_sec(target_ri) + pad)
            )

        jump_target: int | None = None
        jump_target_ri: int | None = None
        first_entry = self._round_entry_tick(0)
        if skip_freezetime and cur_tick < first_entry - 192:
            if not _in_freeze_lead(0, 1.5):
                jump_target = first_entry
                jump_target_ri = 0
        else:
            ri = self._find_lock_round_index(cur_tick)
            lr = self._lock_rounds[ri]
            r_start = lr.start_tick
            death_tick = lr.death_tick
            ever_alive = lr.ever_alive
            next_round_start = lr.next_round_start
            if ri + 1 < len(self._lock_rounds):
                next_ri = ri + 1
                next_entry = self._round_entry_tick(next_ri)
                in_next_freeze_lead = _in_freeze_lead(next_ri, 1.5)
                delay_ticks = int(round(self._lock_death_delay * self.tickrate))
                death_target, death_is_ht, death_raw_end = self._round_post_skip_target(ri)
                if not ever_alive and cur_tick >= r_start + 64:
                    if death_is_ht:
                        if cur_tick < death_raw_end and (death_target - cur_tick) > 128:
                            jump_target = death_target
                            jump_target_ri = None
                    else:
                        jump_target = next_entry
                        jump_target_ri = next_ri
                elif (
                    (death_is_ht or not in_next_freeze_lead)
                    and death_tick is not None
                    and (ri, int(death_tick)) not in self._lock_cancelled_death_skips
                    and cur_tick >= death_tick + delay_ticks
                    and (not death_is_ht or cur_tick < death_raw_end)
                    and (death_target - cur_tick) > 128
                ):
                    jump_target = death_target
                    jump_target_ri = None if death_is_ht else next_ri
                elif (
                    skip_freezetime
                    and not in_next_freeze_lead
                    and next_round_start is not None
                    and cur_tick >= next_round_start + 16
                    and (next_entry - cur_tick) > 160
                ):
                    jump_target = next_entry
                    jump_target_ri = next_ri

            if jump_target is None and (self._lock_save_skip or self._lock_enemy_save_skip) and target_alive_now:
                for seg in self._lock_save_segments.get(ri, ()):
                    if (seg.source == "self" and not self._lock_save_skip) or (
                        seg.source == "enemy" and not self._lock_enemy_save_skip
                    ):
                        continue
                    if (ri, seg.trigger_tick) in self._lock_cancelled_save_skips or cur_tick < seg.execute_tick:
                        continue
                    if ri + 1 >= len(self._lock_rounds):
                        continue
                    dest_t, dest_is_ht, dest_raw_end = self._round_post_skip_target(ri)
                    if dest_is_ht:
                        if cur_tick >= dest_raw_end:
                            continue
                        dest_ri = None
                    else:
                        if _in_freeze_lead(ri + 1, 1.5):
                            continue
                        dest_ri = ri + 1
                    if (dest_t - cur_tick) > 128:
                        jump_target = dest_t
                        jump_target_ri = dest_ri
                        break

            fin = self._lock_final_round_info
            if jump_target is None and fin is not None:
                if ri != fin["ri"] or cur_tick < fin["death_tick"] - 64:
                    self._lock_final_spec_sid = ""
                    self._lock_final_paused = False
                    self._lock_final_pause_cancelled = False
                elif not target_alive_now and cur_tick >= fin["death_tick"]:
                    def _enforce_final(only_if_enemy: bool):
                        self._enforce_teammate_spec(
                            now,
                            fi,
                            fin["pov_team"],
                            fin["priority_sids"],
                            obs_sid,
                            obs_slots,
                            p_names,
                            only_if_enemy=only_if_enemy,
                        )

                    elapsed_sec = (self._exact_tick - float(fin["death_tick"])) / max(1.0, self.tickrate)
                    if fin["won"]:
                        _enforce_final(only_if_enemy=(elapsed_sec < 2.5))
                    elif not self._lock_final_pause_cancelled and not self._lock_final_paused:
                        delay_ticks = int(round(self._lock_death_delay * self.tickrate))
                        _enforce_final(only_if_enemy=True)
                        if cur_tick >= fin["death_tick"] + delay_ticks:
                            if self.netcon.send_cmd("demo_pause"):
                                self._lock_final_paused = True
                                self._clear_skip_banner()
                    elif self._lock_final_pause_cancelled:
                        _enforce_final(only_if_enemy=False)

        if jump_target is not None:
            in_lead = jump_target_ri is not None and _in_freeze_lead(jump_target_ri, 2.0)
            self._trigger_auto_jump(jump_target, now, obs_slots, p_names, in_freeze_lead=in_lead)

    def _get_active_death_skip(self) -> DeathSkip | None:
        if (
            not self._lock_enabled
            or self._lock_target_idx is None
            or not self._lock_rounds
            or not self.frames
            or self._lock_death_delay <= 0.0
        ):
            self._death_skip_shown_key = None
            return None
        if self._lock_pending_target_tick is not None:
            self._death_skip_shown_key = None
            return None
        cur_tick = int(round(self._exact_tick))
        ri = self._find_lock_round_index(cur_tick)
        if ri + 1 >= len(self._lock_rounds):
            self._death_skip_shown_key = None
            return None
        lr = self._lock_rounds[ri]
        if not lr.ever_alive or lr.death_tick is None:
            self._death_skip_shown_key = None
            return None
        death_tick = lr.death_tick
        key = (ri, int(death_tick))
        if key in self._lock_cancelled_death_skips:
            self._death_skip_shown_key = None
            return None
        next_ri = ri + 1
        target_tick, is_ht, raw_end = self._round_post_skip_target(ri)
        if self._lock_auto_jumped_target == target_tick:
            self._death_skip_shown_key = None
            return None
        tr = max(1.0, self.tickrate)
        total_ticks = max(1.0, self._lock_death_delay * tr)
        elapsed_ticks = self._exact_tick - float(death_tick)
        if (
            elapsed_ticks < 0.0
            or elapsed_ticks >= total_ticks
            or (target_tick - cur_tick) <= 128
            or (is_ht and (cur_tick >= raw_end or (target_tick - int(round(death_tick + total_ticks))) <= 128))
        ):
            self._death_skip_shown_key = None
            return None
        now = time.monotonic()
        if self._death_skip_shown_key != key:
            self._death_skip_shown_key = key
            self._death_skip_shown_ts = now
        progress, rem_sec, fade_alpha = self._compute_smoothstep_fade(
            elapsed_ticks, total_ticks, self._death_skip_shown_ts, now
        )
        label = "Halftime" if is_ht else "Next Round"
        target_ri = ri if is_ht else next_ri
        return DeathSkip(
            target_round_idx=target_ri,
            target_tick=target_tick,
            progress=progress,
            remaining_sec=rem_sec,
            total_sec=float(self._lock_death_delay),
            label=label,
            cancel_key=key,
            fade_alpha=fade_alpha,
        )

    def _get_active_final_pause(self) -> FinalRoundPause | None:
        fin = self._lock_final_round_info
        if (
            not self._lock_enabled
            or fin is None
            or fin.get("won", True)
            or self._lock_final_pause_cancelled
            or self._lock_final_paused
            or self._lock_death_delay <= 0.0
            or not self.frames
            or self._lock_pending_target_tick is not None
        ):
            self._final_pause_shown_key = None
            return None
        cur_tick = int(round(self._exact_tick))
        ri = self._find_lock_round_index(cur_tick)
        if ri != fin["ri"]:
            self._final_pause_shown_key = None
            return None
        death_tick = int(fin["death_tick"])
        tr = max(1.0, self.tickrate)
        total_ticks = max(1.0, self._lock_death_delay * tr)
        elapsed_ticks = self._exact_tick - float(death_tick)
        if elapsed_ticks < 0.0 or elapsed_ticks >= total_ticks:
            self._final_pause_shown_key = None
            return None
        key = (ri, death_tick)
        now = time.monotonic()
        if self._final_pause_shown_key != key:
            self._final_pause_shown_key = key
            self._final_pause_shown_ts = now
        progress, rem_sec, fade_alpha = self._compute_smoothstep_fade(
            elapsed_ticks, total_ticks, self._final_pause_shown_ts, now
        )
        return FinalRoundPause(
            target_round_idx=ri,
            target_tick=death_tick,
            progress=progress,
            remaining_sec=rem_sec,
            total_sec=float(self._lock_death_delay),
            label="Pausing Demo",
            fade_alpha=fade_alpha,
        )

    def cancel_final_pause_now(self):
        self._lock_final_pause_cancelled = True
        self._clear_skip_banner()

    def _get_active_save_skip(self) -> SaveSkip | None:
        if (
            not self._lock_enabled
            or not (self._lock_save_skip or self._lock_enemy_save_skip)
            or self._lock_target_idx is None
            or not self._lock_rounds
            or not self.frames
        ):
            return None
        if self._lock_pending_target_tick is not None:
            return None
        cur_tick = int(round(self._exact_tick))
        ri = self._find_lock_round_index(cur_tick)
        segs = self._lock_save_segments.get(ri)
        if not segs or ri + 1 >= len(self._lock_rounds):
            return None
        fade_sec = float(SAVE_SKIP_FADE_IN_SEC)
        count_sec = float(SAVE_SKIP_COUNTDOWN_SEC)
        for seg in segs:
            if (seg.source == "self" and not self._lock_save_skip) or (
                seg.source == "enemy" and not self._lock_enemy_save_skip
            ):
                continue
            if (ri, seg.trigger_tick) in self._lock_cancelled_save_skips:
                continue
            if not (seg.trigger_tick <= self._exact_tick < seg.execute_tick):
                continue
            target_tick, is_ht, raw_end = self._round_post_skip_target(ri)
            if is_ht and (cur_tick >= raw_end or (target_tick - seg.execute_tick) <= 128):
                continue
            if self._lock_auto_jumped_target == target_tick or (target_tick - cur_tick) <= 128:
                continue
            target_ri = ri if is_ht else ri + 1
            label = "Skip to Halftime" if is_ht else SAVE_SKIP_LABELS.get("next_round", "Skip to Next Round")
            progress, rem_sec, fade_alpha = self._compute_fade_countdown(
                seg.trigger_tick, seg.execute_tick, fade_sec, count_sec
            )
            mode: Literal["save_skip", "enemy_save_skip"] = (
                "enemy_save_skip" if seg.source == "enemy" else "save_skip"
            )
            return SaveSkip(
                target_round_idx=target_ri,
                target_tick=target_tick,
                progress=progress,
                remaining_sec=rem_sec,
                total_sec=count_sec,
                mode=mode,
                label=label,
                cancel_key=(ri, seg.trigger_tick),
                fade_alpha=fade_alpha,
            )
        return None

    def _build_halftime_scoreboard_targets(self):
        self._halftime_scoreboard_targets = {}
        if not self.rounds or not self._round_next_starts or not self.frames or not self._frame_ticks:
            return
        tr = max(1.0, self.tickrate)
        min_gap = int(round(HALFTIME_MIN_SWAP_GAP_SEC * tr))
        offset = int(round(HALFTIME_SCOREBOARD_OFFSET_SEC * tr))
        min_before_next = int(round(3.0 * tr))
        for ri in range(len(self.rounds) - 1):
            r = self.rounds[ri]
            next_r = self.rounds[ri + 1]
            raw_end = max(int(r["start_tick"]), int(r["end_tick"]) - 128)
            next_rs = self._round_next_starts[ri] if ri < len(self._round_next_starts) else None
            if next_rs is None or (int(next_rs) - raw_end) < min_gap:
                continue
            fe1 = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
            fe2 = int(next_r.get("freeze_end_tick", int(next_r["start_tick"]) + 192))
            fi1 = min(bisect.bisect_left(self._frame_ticks, fe1), len(self.frames) - 1)
            fi2 = min(bisect.bisect_left(self._frame_ticks, fe2), len(self.frames) - 1)
            t1 = {int(p[0]): int(p[5]) for p in self.frames[fi1][2] if int(p[5]) in (2, 3)}
            t2 = {int(p[0]): int(p[5]) for p in self.frames[fi2][2] if int(p[5]) in (2, 3)}
            common = [pid for pid in t1 if pid in t2]
            swapped = sum(1 for pid in common if t1[pid] != t2[pid])
            if len(common) < 2 or swapped < len(common) * 0.7:
                continue
            target = max(raw_end, min(raw_end + offset, int(next_rs) - min_before_next))
            self._halftime_scoreboard_targets[ri] = (raw_end, int(target))

    def _round_post_skip_target(self, ri: int) -> tuple[int, bool, int]:
        if ri in self._halftime_scoreboard_targets:
            raw_end, target = self._halftime_scoreboard_targets[ri]
            return (target, True, raw_end)
        return (self._round_entry_tick(ri + 1), False, 0)

    def _build_halftime_segments(self):
        self._halftime_segments = {}
        self._cancelled_halftime_skips = set()
        if not self.rounds or not self._round_next_starts:
            return
        tr = max(1.0, self.tickrate)
        min_gap = int(round(HALFTIME_MIN_GAP_SEC * tr))
        grace = int(round(HALFTIME_SKIP_GRACE_SEC * tr))
        cd = int(round((HALFTIME_SKIP_FADE_IN_SEC + HALFTIME_SKIP_COUNTDOWN_SEC) * tr))
        min_rem = int(round(HALFTIME_MIN_REMAINING_SEC * tr))
        for ri in range(len(self.rounds) - 1):
            r = self.rounds[ri]
            raw_end = max(int(r["start_tick"]), int(r["end_tick"]) - 128)
            next_rs = self._round_next_starts[ri] if ri < len(self._round_next_starts) else None
            if next_rs is None or (next_rs - raw_end) < min_gap:
                continue
            trig = raw_end + grace
            exec_t = trig + cd
            if (next_rs - exec_t) >= min_rem:
                self._halftime_segments[ri] = (trig, exec_t, int(next_rs))

    def _get_active_halftime_skip(self) -> HalftimeSkip | None:
        if (
            not self._halftime_skip
            or not self._halftime_segments
            or not self.rounds
            or not self.frames
            or self._lock_pending_target_tick is not None
        ):
            return None
        cur_tick = int(round(self._exact_tick))
        fade_sec = float(HALFTIME_SKIP_FADE_IN_SEC)
        count_sec = float(HALFTIME_SKIP_COUNTDOWN_SEC)
        for ri, (trig, exec_t, _) in self._halftime_segments.items():
            if ri in self._cancelled_halftime_skips or ri + 1 >= len(self.rounds):
                continue
            if not (trig <= self._exact_tick < exec_t):
                continue
            target_ri = ri + 1
            target_tick = self._round_entry_tick(target_ri)
            if self._lock_auto_jumped_target == target_tick or (target_tick - cur_tick) <= 128:
                continue
            progress, rem_sec, fade_alpha = self._compute_fade_countdown(trig, exec_t, fade_sec, count_sec)
            return HalftimeSkip(
                target_round_idx=target_ri,
                target_tick=target_tick,
                progress=progress,
                remaining_sec=rem_sec,
                total_sec=count_sec,
                label="Skip to Next Round",
                cancel_key=(ri, trig),
                fade_alpha=fade_alpha,
            )
        return None

    def cancel_halftime_skip_now(self):
        info = self.next_round_overlay.active_skip or self._get_active_halftime_skip()
        if not isinstance(info, HalftimeSkip):
            return
        self._cancelled_halftime_skips.add(int(info.cancel_key[0]))
        self._clear_skip_banner()

    def _update_halftime_skip(
        self,
        now: float,
        gsi_ok: bool,
        activity: str,
        obs_slots: dict[str, int],
        p_names: dict[str, str],
    ):
        if (
            not self._halftime_skip
            or not self._halftime_segments
            or not gsi_ok
            or activity == "menu"
            or not self._is_playing
            or self.calib_mode
            or not self.rounds
            or not self.frames
        ):
            return
        cur_tick = int(round(self._exact_tick))
        lock_advancing = bool(self._lock_enabled and self._lock_target_idx is not None and self._lock_rounds)
        if not lock_advancing and not self._advance_pending_auto_jump_state(cur_tick, now):
            return
        if self._lock_pending_target_tick is not None or now < self._lock_jump_cooldown_until:
            return
        for ri, (_, exec_t, next_rs) in self._halftime_segments.items():
            if ri in self._cancelled_halftime_skips or ri + 1 >= len(self.rounds):
                continue
            if not (exec_t <= cur_tick < next_rs - 64):
                continue
            dest_t = self._round_entry_tick(ri + 1)
            if (dest_t - cur_tick) <= 128:
                continue
            self._trigger_auto_jump(dest_t, now, obs_slots, p_names)
            return

    def cancel_save_skip_now(self):
        info = self.next_round_overlay.active_skip or self._get_active_save_skip()
        if not isinstance(info, SaveSkip):
            return
        self._lock_cancelled_save_skips.add(info.cancel_key)
        self._clear_skip_banner()

    def cancel_death_skip_now(self):
        info = self.next_round_overlay.active_skip or self._get_active_death_skip()
        if not isinstance(info, DeathSkip):
            return
        self._lock_cancelled_death_skips.add(info.cancel_key)
        self._death_skip_shown_key = None
        self._clear_skip_banner()

    def cancel_active_skip(self) -> str | None:
        info = self.next_round_overlay.active_skip
        if info is None:
            return None
        match info:
            case SaveSkip():
                self.cancel_save_skip_now()
            case HalftimeSkip():
                self.cancel_halftime_skip_now()
            case FinalRoundPause():
                self.cancel_final_pause_now()
            case DeathSkip():
                self.cancel_death_skip_now()
            case _:
                assert_never(info)
        return info.mode

    def _excluded_hotkey_specs(self) -> list[tuple[int, int]]:
        specs: list[tuple[int, int]] = []
        for cfg_key, fallback_vk in (("key_enemies", VK_F7), ("key_settings", VK_F8)):
            parsed = parse_hotkey(str(self.cfg.get(cfg_key, "")))
            specs.append(parsed if parsed is not None else (0, fallback_vk))
        return specs

    def _poll_skip_cancel_key(self, cs_rect):
        info = self.next_round_overlay.active_skip
        if self.calib_mode or info is None:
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

    def skip_death_wait_now(self) -> bool:
        info = self.next_round_overlay.active_skip or self._get_active_death_skip()
        if info is None:
            return False
        match info:
            case FinalRoundPause():
                if not self.netcon.send_cmd("demo_pause"):
                    return False
                self._lock_final_paused = True
                self._clear_skip_banner()
                return True
            case DeathSkip() | SaveSkip() | HalftimeSkip():
                next_entry = info.target_tick
                now = time.monotonic()
                if not self._jump_locked_to(next_entry, now):
                    return False
                self._lock_auto_jumped_target = next_entry
                self._lock_auto_jumped_ts = now
                self._lock_auto_jump_retries = 0
                self._lock_last_kill_idx = None
                self._clear_skip_banner()
                return True
            case _:
                assert_never(info)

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
        self._hud_flash_data_key = None
        self._hud_voice_data_key = None
        self._hud_nade_data_key = None
        self._hud_paint_sigs.clear()
        self._web_overlay_layer_sigs.clear()
        self._desktop_radar_sig = None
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

    def _build_c4_timeline(self, c4_timeline: list | None = None):
        self.c4_per_frame: list[tuple[str, float, float, float, int, tuple[int, ...]] | None] = [None] * len(self.frames)
        if c4_timeline:
            ordered = sorted(c4_timeline, key=lambda ev: int(ev[0]))
            c4_ticks = [int(ev[0]) for ev in ordered]
            c4_round_floors: list[int] = []
            for ri, r in enumerate(self.rounds[:-1]):
                next_r = self.rounds[ri + 1]
                next_fe = int(next_r.get("freeze_end_tick", int(next_r["start_tick"]) + 192))
                raw_end = max(int(r["start_tick"]), int(r["end_tick"]) - 128)
                hint_nrs = r.get("next_round_start_tick")
                if hint_nrs is not None and raw_end < int(hint_nrs) < next_fe:
                    c4_round_floors.append(int(hint_nrs))
                else:
                    c4_round_floors.append(raw_end + 1)
            c4_round_floors.sort()
            for fi, (t, _, p_states) in enumerate(self.frames):
                pos = bisect.bisect_right(c4_ticks, t) - 1
                if pos < 0:
                    continue
                ev_tick, st, bx, by, bz, c_idx, sp_idxs = ordered[pos]
                floor_pos = bisect.bisect_right(c4_round_floors, t) - 1
                floor_tick = c4_round_floors[floor_pos] if floor_pos >= 0 else 0
                if int(ev_tick) < floor_tick:
                    continue
                if st == "none":
                    continue
                if st == "carried" and c_idx >= 0:
                    cp = next((p for p in p_states if p[0] == c_idx and p[6] == 1), None)
                    if cp is not None:
                        bx, by, bz = cp[1], cp[2], cp[3]
                self.c4_per_frame[fi] = (st, float(bx), float(by), float(bz), int(c_idx), tuple(int(s) for s in sp_idxs))
            return

        plant_ticks = {
            e["tick"]: e["user_sid"]
            for e in self.bomb_events
            if e.get("type", "bomb_planted") == "bomb_planted"
        }
        last_xyz: tuple[float, float, float] | None = None
        last_state = "none"
        last_carrier = -1
        prev_round_id = -1
        prev_round_start = 0
        r_idx = 0
        n_rounds = len(self.rounds)

        for fi, f in enumerate(self.frames):
            t, is_planted, p_states = f
            cur_round_start = self._current_round_start_tick(t)
            if cur_round_start != prev_round_start:
                last_xyz = None
                last_state = "none"
                last_carrier = -1
                prev_round_start = cur_round_start
            while r_idx < n_rounds and t > self.rounds[r_idx]["end_tick"]:
                r_idx += 1
            rid = self.rounds[r_idx]["id"] if (r_idx < n_rounds and self.rounds[r_idx]["start_tick"] <= t) else -1
            if rid != prev_round_id and rid != -1:
                last_xyz = None
                last_state = "none"
                last_carrier = -1
                prev_round_id = rid

            carrier = next((p for p in p_states if p[8] == 1 and p[6] == 1), None)
            if carrier is not None:
                last_xyz = (carrier[1], carrier[2], carrier[3])
                last_state = "carried"
                last_carrier = carrier[0]
            elif is_planted:
                if last_state != "planted":
                    nearest = min(plant_ticks.keys(), key=lambda pt: abs(pt - t), default=None)
                    if nearest is not None and abs(nearest - t) <= 128:
                        p_idx = self.sid_to_idx.get(plant_ticks[nearest], -1)
                        pl = next((p for p in p_states if p[0] == p_idx), None)
                        if pl:
                            last_xyz = (pl[1], pl[2], pl[3])
                    last_state = "planted"
                    last_carrier = -1
            elif last_state == "carried":
                last_state = "dropped"
                last_carrier = -1
            elif last_state == "planted":
                last_xyz = None
                last_state = "none"
                last_carrier = -1

            if last_xyz is not None and last_state != "none":
                self.c4_per_frame[fi] = (last_state, last_xyz[0], last_xyz[1], last_xyz[2], last_carrier, ())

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

    def _position_calib_windows(self):
        self.settings_win.position_center()

    def set_radar_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self.cfg["radar_enabled"] = enabled
        self._save_cfg()
        if not self._is_preview:
            self.netcon.sync_radar_cvar(enabled, in_menu=self._last_voice_in_menu)
        if enabled:
            if self.calib_mode:
                self._apply_saved_placement(find_cs2_client_rect())
                self.setWindowFlag(Qt.WindowTransparentForInput, False)
                self.show()
                self._apply_win32_styles(click_through=False)
                self._register_hotkeys()
                self.update()
        elif self.isVisible():
            self.hide()
        self.settings_win.refresh_labels()

    def _toggle_calib_mode(self):
        self.calib_mode = not self.calib_mode
        self.drag_mode = None
        if self.calib_mode:
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.unsetCursor()
        radar_on = bool(self.cfg.get("radar_enabled", True))
        if radar_on and (self.calib_mode or (not self._is_preview and self._cs2_foreground)):
            self.setWindowFlag(Qt.WindowTransparentForInput, not self.calib_mode)
            if self.calib_mode:
                self._apply_saved_placement(find_cs2_client_rect())
            self.show()
            self._apply_win32_styles(click_through=not self.calib_mode)
        elif self.isVisible():
            self.hide()
        self._register_hotkeys()
        for child in self._hud_overlays():
            child.sync_calib_mode(self.calib_mode)
        if self.calib_mode:
            self.settings_win.refresh_labels()
            self.settings_win.refresh_state()
            if not self.settings_win._positioned_once:
                self._position_calib_windows()
            else:
                _clamp_window_to_screens(self.settings_win)
            self.settings_win.show()
            self.settings_win.raise_()
            self.settings_win.activateWindow()
        else:
            self.settings_win.hide()
            self._save_cfg()
        self._refresh_hud_overlays()
        if not self.calib_mode and not self.has_keystrokes and self.keystroke_overlay.isVisible():
            self.keystroke_overlay.hide()
        if not self.calib_mode and not self.flash_overlay.active_hits and self.flash_overlay.isVisible():
            self.flash_overlay.hide()
        if not self.calib_mode and (not self.voice_overlay.is_enabled() or not self.voice_overlay.active_speakers) and self.voice_overlay.isVisible():
            self.voice_overlay.hide()
        if not self.calib_mode and self.next_round_overlay.active_skip is None and self.next_round_overlay.isVisible():
            self.next_round_overlay.hide()
        if not self.calib_mode and (not self.cfg.get("nade_chat_enabled", True) or not self.nade_chat_overlay.active_messages) and self.nade_chat_overlay.isVisible():
            self.nade_chat_overlay.hide()
        self.update()

    def nativeEvent(self, eventType, message):
        msg = _extract_win32_msg(eventType, message)
        if msg is not None and msg.message == WM_HOTKEY:
            hk_id = msg.wParam
            if hk_id == HOTKEY_SETTINGS:
                if self.calib_mode or _is_cs2_or_self_foreground():
                    QTimer.singleShot(0, self._toggle_calib_mode)
                return (True, 0)
            if hk_id == HOTKEY_ENEMIES:
                if self.calib_mode or _is_cs2_or_self_foreground():
                    self.pov_mode = not self.pov_mode
                    if self.calib_mode:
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
        self._init_demo_state(data, radar_pixmap, lower_pixmap)
        self.settings_win.populate_players(self.players)
        self.settings_win.refresh_state()
        if self.settings_win.isVisible():
            self.settings_win._sync_window_size()
            _clamp_window_to_screens(self.settings_win)
        self.settings_win.refresh_labels()
        self.update()

    def _reset_trueview_live_state(self, *, clear_detected: bool = False):
        self._tv_live_samples.clear()
        self._tv_step_buf.clear()
        self._tv_live_lead = None
        if clear_detected:
            self._tv_detected_on = None

    def _update_trueview_live_lead(
        self,
        world_tick: float,
        gsi_poses: dict[str, tuple[float, float, float, float]],
        obs_sid: str,
    ):
        pov_pose = gsi_poses.get(obs_sid)
        if pov_pose is None or not self._frame_ticks:
            return
        gx, gy = float(pov_pose[0]), float(pov_pose[1])
        if not (math.isfinite(gx) and math.isfinite(gy)):
            return
        lo = max(0, bisect.bisect_left(self._frame_ticks, world_tick - 2.0))
        hi = min(len(self._frame_ticks), bisect.bisect_right(self._frame_ticks, world_tick + TRUEVIEW_MAX_LEAD_TICKS + 2.0))
        samples: list[tuple[float, float, float]] = []
        for fi in range(lo, hi):
            fr = self.frames[fi]
            for p in fr[2]:
                if p[0] == self.pov_idx and p[6] == 1:
                    samples.append((float(fr[0]), float(p[1]), float(p[2])))
                    break
        if len(samples) < 2:
            return
        min_x = min(s[1] for s in samples)
        max_x = max(s[1] for s in samples)
        min_y = min(s[2] for s in samples)
        max_y = max(s[2] for s in samples)
        if math.hypot(max_x - min_x, max_y - min_y) < TRUEVIEW_LIVE_MIN_SPAN:
            return

        segs: list[tuple[float, float]] = []
        for i in range(len(samples) - 1):
            t0, x0, y0 = samples[i]
            t1, x1, y1 = samples[i + 1]
            if (t1 - t0) > 8.0:
                continue
            vx = x1 - x0
            vy = y1 - y0
            den = vx * vx + vy * vy
            if den > 250.0 * 250.0:
                continue
            u = 0.0 if den <= 1e-6 else max(0.0, min(1.0, ((gx - x0) * vx + (gy - y0) * vy) / den))
            ix = lerp(x0, x1, u)
            iy = lerp(y0, y1, u)
            dist = math.hypot(ix - gx, iy - gy)
            segs.append((dist, lerp(t0, t1, u)))
        if not segs:
            return

        best_d, best_t = min(segs, key=lambda item: item[0])
        if not (math.isfinite(best_d) and math.isfinite(best_t)) or best_d > TRUEVIEW_LIVE_MAX_ERR:
            return
        if any(d <= 4.0 and abs(st - best_t) > 1.5 for d, st in segs):
            return

        raw_delta = best_t - world_tick
        if not (-1.5 <= raw_delta <= TRUEVIEW_MAX_LEAD_TICKS):
            return
        sample = max(0.0, raw_delta)

        if self._tv_live_lead is not None and abs(sample - self._tv_live_lead) > TRUEVIEW_LIVE_SNAP_DELTA:
            self._tv_step_buf.append(sample)
            if len(self._tv_step_buf) > TRUEVIEW_LIVE_SNAP_SAMPLES:
                del self._tv_step_buf[:-TRUEVIEW_LIVE_SNAP_SAMPLES]
            if (
                len(self._tv_step_buf) >= TRUEVIEW_LIVE_SNAP_SAMPLES
                and (max(self._tv_step_buf) - min(self._tv_step_buf)) <= TRUEVIEW_LIVE_SNAP_SPREAD
            ):
                self._tv_live_samples.clear()
                self._tv_live_samples.extend(self._tv_step_buf)
                self._tv_step_buf.clear()
            else:
                return
        else:
            self._tv_step_buf.clear()
            self._tv_live_samples.append(sample)

        ordered = sorted(self._tv_live_samples)
        mid = len(ordered) // 2
        med = ordered[mid] if (len(ordered) % 2 == 1) else (ordered[mid - 1] + ordered[mid]) * 0.5
        if med < TRUEVIEW_LIVE_ZERO_SNAP:
            med = 0.0
        self._tv_live_lead = med
        self._tv_detected_on = med > 0.0

    def _match_tick_from_gsi(
        self,
        gsi_poses: dict[str, tuple[float, float, float, float]],
        gsi_phase: str = "",
        gsi_phase_ends_in: float = -1.0,
        gsi_phase_fresh: bool = False,
        exclude_idx: int | None = None,
    ) -> tuple[float | None, float, bool]:
        all_targets: dict[int, tuple[float, float, float]] = {}
        for sid, (gx, gy, _, gyaw) in gsi_poses.items():
            idx = self.sid_to_idx.get(sid)
            if idx is not None:
                all_targets[idx] = (gx, gy, gyaw)
        if not all_targets:
            return None, 1e18, False

        used_others_only = False
        if exclude_idx is not None:
            others_targets = {idx: pose for idx, pose in all_targets.items() if idx != exclude_idx}
            if len(others_targets) >= 2:
                targets_map = others_targets
                used_others_only = True
            else:
                targets_map = all_targets
        else:
            targets_map = all_targets

        req_match = max(1, min(3, len(targets_map)))
        cur = int(self.exact_frame)
        n_frames = len(self.frames)
        tpf = max(1.0, self._ticks_per_frame)
        win = lambda ticks: max(1, int(round(ticks / tpf)))
        tb_weight = 0.01 * (tpf / 2.0)

        def _frame_err(fi: int, include_yaw: bool) -> float | None:
            if fi < 0 or fi >= n_frames:
                return None
            err = 0.0
            matched = 0
            for p in self.frames[fi][2]:
                if not p[6]:
                    continue
                tgt = targets_map.get(p[0])
                if tgt is not None:
                    gx, gy, gyaw = tgt
                    err += abs(p[1] - gx) + abs(p[2] - gy)
                    if include_yaw:
                        ang_diff = abs(((p[4] - gyaw + 540.0) % 360.0) - 180.0)
                        err += ang_diff * 0.25
                    matched += 1
            return (err / matched) if matched >= req_match else None

        def frame_raw_err(fi: int) -> float | None:
            return _frame_err(fi, include_yaw=True)

        def frame_xy_err(fi: int) -> float | None:
            return _frame_err(fi, include_yaw=False)

        def best_in_range(
            start_i: int,
            end_i: int,
            step: int = 1,
            tiebreak: bool = False,
            ref_f: int | None = None,
        ) -> tuple[int, float]:
            best_i = start_i
            best_score = 1e18
            best_raw_err = 1e18
            ref = cur if ref_f is None else ref_f
            for fi in range(start_i, end_i, step):
                avg_err = frame_raw_err(fi)
                if avg_err is not None:
                    score = avg_err + (abs(fi - ref) * tb_weight if tiebreak else 0.0)
                    if score < best_score:
                        best_score = score
                        best_raw_err = avg_err
                        best_i = fi
            return best_i, best_raw_err

        def refine_freezetime_match(cand_i: int, cand_err: float) -> tuple[int, float]:
            if not (gsi_phase_fresh and gsi_phase == "freezetime" and 0.0 <= gsi_phase_ends_in <= 30.0 and self.rounds):
                return cand_i, cand_err
            cand_tick = self.frames[cand_i][0]
            for ri, r in enumerate(self.rounds):
                fe = int(r.get("freeze_end_tick", int(r["start_tick"]) + 192))
                fs = (
                    int(self._round_next_starts[ri - 1])
                    if (ri > 0 and (ri - 1) < len(self._round_next_starts) and self._round_next_starts[ri - 1] is not None)
                    else max(1, fe - int(round(30.0 * self.tickrate)))
                )
                if fs - 32 <= cand_tick <= fe + 32:
                    expected_tick = fe - gsi_phase_ends_in * self.tickrate
                    if fs - 32 <= expected_tick <= fe + 32:
                        exp_f = int(round(self._tick_to_frame(expected_tick)))
                        xy_err = frame_xy_err(exp_f)
                        if xy_err is not None and xy_err < 20.0:
                            ft_i, ft_err = best_in_range(
                                max(0, exp_f - win(48)),
                                min(n_frames, exp_f + win(48) + 1),
                                1,
                                tiebreak=True,
                                ref_f=exp_f,
                            )
                            if ft_err < 40.0 and (cand_err >= 12.0 or ft_err <= 25.0):
                                return ft_i, ft_err
                    break
            return cand_i, cand_err

        def refine_subframe(best_i: int, best_err: float) -> tuple[float, float]:
            if n_frames < 2 or best_err >= 250.0:
                return float(best_i), best_err
            best_f = float(best_i)
            best_sub_err = best_err
            for i0, i1 in ((best_i - 1, best_i), (best_i, best_i + 1)):
                if i0 < 0 or i1 >= n_frames:
                    continue
                p0_map = {p[0]: p for p in self.frames[i0][2] if p[6]}
                p1_map = {p[0]: p for p in self.frames[i1][2] if p[6]}
                num = 0.0
                den = 0.0
                pairs = []
                for pid, (gx, gy, gyaw) in targets_map.items():
                    p0 = p0_map.get(pid)
                    p1 = p1_map.get(pid)
                    if p0 is not None and p1 is not None:
                        vx = p1[1] - p0[1]
                        vy = p1[2] - p0[2]
                        if vx * vx + vy * vy > 250.0 * 250.0:
                            continue
                        dx = gx - p0[1]
                        dy = gy - p0[2]
                        num += dx * vx + dy * vy
                        den += vx * vx + vy * vy
                        pairs.append((p0, p1, gx, gy, gyaw))
                if den <= 1e-4 or len(pairs) < req_match:
                    continue
                u = max(0.0, min(1.0, num / den))
                err_u = 0.0
                for p0, p1, gx, gy, gyaw in pairs:
                    ix = lerp(p0[1], p1[1], u)
                    iy = lerp(p0[2], p1[2], u)
                    iyaw = lerp_angle(p0[4], p1[4], u)
                    ang_diff = abs(((iyaw - gyaw + 540.0) % 360.0) - 180.0)
                    err_u += abs(ix - gx) + abs(iy - gy) + ang_diff * 0.25
                avg_u = err_u / len(pairs)
                if avg_u < best_sub_err:
                    best_sub_err = avg_u
                    best_f = i0 + u
            return best_f, best_sub_err

        if self._lock_pending_target_tick is not None:
            tgt_f = int(round(self._tick_to_frame(float(self._lock_pending_target_tick))))
            t_i, t_err = best_in_range(
                max(0, tgt_f - win(64)),
                min(n_frames, tgt_f + win(384)),
                1,
                tiebreak=True,
                ref_f=tgt_f,
            )
            if t_err < 25.0:
                t_i, t_err = refine_freezetime_match(t_i, t_err)
                if gsi_phase_fresh and gsi_phase == "freezetime":
                    f_m, e_m = refine_subframe(t_i, t_err)
                    return f_m, e_m, used_others_only
                _, c_err0 = best_in_range(max(0, cur - win(24)), min(n_frames, cur + win(48)), 1, tiebreak=True)
                if t_err < 12.0 and t_err + 1.0 < c_err0:
                    f_m, e_m = refine_subframe(t_i, t_err)
                    return f_m, e_m, used_others_only

        best_i, best_err = best_in_range(max(0, cur - win(24)), min(n_frames, cur + win(48)), 1, tiebreak=True)
        if best_err < 12.0:
            best_i, best_err = refine_freezetime_match(best_i, best_err)
            f_m, e_m = refine_subframe(best_i, best_err)
            return f_m, e_m, used_others_only

        best_i, best_err = best_in_range(max(0, cur - win(320)), min(n_frames, cur + win(320)), 1, tiebreak=True)
        if best_err > 55.0:
            c_i, _ = best_in_range(0, n_frames, win(8), tiebreak=False)
            g_i, g_err = best_in_range(max(0, c_i - win(16)), min(n_frames, c_i + win(16) + 1), 1, tiebreak=False)
            if g_err < best_err:
                best_i, best_err = g_i, g_err
        if best_err < 250.0:
            best_i, best_err = refine_freezetime_match(best_i, best_err)
            f_m, e_m = refine_subframe(best_i, best_err)
            return f_m, e_m, used_others_only
        return None, best_err, False

    def _frame_to_tick(self, f_idx: float) -> float:
        if not self.frames:
            return 0.0
        n = len(self.frames)
        clamped = max(0.0, min(float(n - 1), f_idx))
        i0 = int(clamped)
        i1 = min(n - 1, i0 + 1)
        u = clamped - i0
        return lerp(float(self.frames[i0][0]), float(self.frames[i1][0]), u)

    def _tick_to_frame(self, tick: float) -> float:
        if not self._frame_ticks:
            return 0.0
        n = len(self._frame_ticks)
        if n == 1 or tick <= self._frame_ticks[0]:
            return 0.0
        if tick >= self._frame_ticks[-1]:
            return float(n - 1)
        i0 = max(0, min(n - 2, bisect.bisect_right(self._frame_ticks, tick) - 1))
        t0 = float(self._frame_ticks[i0])
        t1 = float(self._frame_ticks[i0 + 1])
        if t1 <= t0:
            return float(i0)
        u = max(0.0, min(1.0, (tick - t0) / (t1 - t0)))
        return i0 + u

    def _render_tick(self) -> float:
        offset = float(self.cfg.get("sync_offset_ticks", SYNC_OFFSET_TICKS_DEFAULT))
        tick = self._demo_render_tick + offset
        if self._frame_ticks:
            tick = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), tick))
        return tick

    def _get_key_mask_at(self, p_idx: int, tick: int) -> int:
        if p_idx < 0 or p_idx >= len(self.keystrokes):
            return 0
        ticks_list, masks_list = self.keystrokes[p_idx]
        if not ticks_list:
            return 0
        pos = bisect.bisect_right(ticks_list, tick) - 1
        return masks_list[pos] if pos >= 0 else 0

    def _get_pov_weapon_state(self, render_tick: float | None = None) -> tuple[float, int, bool]:
        if not self.frames:
            return (0.0, 250, False)
        n = len(self.frames)
        rt = self._render_tick() if render_tick is None else render_tick
        clamped = max(0.0, min(float(n - 1), self._tick_to_frame(rt)))
        i0 = int(clamped)
        i1 = min(n - 1, i0 + 1)
        u = clamped - i0
        p0 = next((p for p in self.frames[i0][2] if p[0] == self.pov_idx), None)
        if p0 is None or p0[6] != 1:
            return (0.0, 250, False)
        s0 = float(p0[10]) if len(p0) > 10 else 0.0
        max_spd = int(p0[11]) if len(p0) > 11 else 250
        is_air = bool(p0[12]) if len(p0) > 12 else False
        if i1 == i0:
            return (s0, max_spd, is_air)
        p1 = next((p for p in self.frames[i1][2] if p[0] == self.pov_idx), None)
        if p1 is None or p1[6] != 1:
            return (s0, max_spd, is_air)
        s1 = float(p1[10]) if len(p1) > 10 else s0
        return (lerp(s0, s1, u), max_spd, is_air)

    def _strafe_window_ticks(self) -> int:
        sec = max(STRAFE_TIME_MIN, min(STRAFE_TIME_MAX, float(self.cfg.get("strafe_window_sec", STRAFE_TIME_DEFAULT))))
        return max(16, int(round(sec * self.tickrate)))

    def _get_recent_shots(self, p_idx: int, cur_tick: int) -> list[tuple[float, int, int, int, int, int]]:
        if p_idx < 0 or p_idx >= len(self.shots):
            return []
        p_shots = self.shots[p_idx]
        p_ticks = self._shot_ticks[p_idx]
        if not p_shots:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = bisect.bisect_left(p_ticks, tl_start)
        hi = bisect.bisect_right(p_ticks, cur_tick)
        out: list[tuple[float, int, int, int, int, int]] = []
        for idx in range(lo, hi):
            shot = p_shots[idx]
            st, s_spd, s_max, s_acc, s_air = shot[:5]
            s_outcome = int(shot[5]) if len(shot) >= 6 else 0
            u = max(0.0, min(1.0, (st - tl_start) / float(win_ticks)))
            out.append((u, s_spd, s_max, s_acc, s_air, s_outcome))
        return out

    def _get_recent_bullet_hits(self, p_idx: int, cur_tick: int) -> list[float]:
        if p_idx < 0 or p_idx >= len(self.bullet_hits):
            return []
        p_hits = self.bullet_hits[p_idx]
        if not p_hits:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = bisect.bisect_left(p_hits, tl_start)
        hi = bisect.bisect_right(p_hits, cur_tick)
        return [
            max(0.0, min(1.0, (ht - tl_start) / float(win_ticks)))
            for ht in p_hits[lo:hi]
        ]

    def _get_recent_deaths(self, p_idx: int, cur_tick: int) -> list[tuple[float, float]]:
        if p_idx < 0 or p_idx >= len(self._player_death_ticks):
            return []
        p_deaths = self._player_death_ticks[p_idx]
        if not p_deaths:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = bisect.bisect_left(p_deaths, tl_start)
        hi = bisect.bisect_right(p_deaths, cur_tick)
        out: list[tuple[float, float]] = []
        n_frames = len(self.frames)
        for dt in p_deaths[lo:hi]:
            u = max(0.0, min(1.0, (dt - tl_start) / float(win_ticks)))
            death_spd = 0.0
            if n_frames:
                fi = min(n_frames - 1, bisect.bisect_right(self._frame_ticks, dt) - 1)
                for step in range(8):
                    idx_f = fi - step
                    if idx_f < 0:
                        break
                    pst = next((p for p in self.frames[idx_f][2] if p[0] == p_idx), None)
                    if pst is not None and pst[6] == 1:
                        death_spd = float(pst[10]) if len(pst) > 10 else 0.0
                        break
            out.append((u, death_spd))
        return out

    def _get_velocity_samples(
        self, p_idx: int, cur_tick: int, render_tick: float | None = None
    ) -> list[tuple[float, float, int, bool, bool]]:
        if not self.frames:
            return []
        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        lo = max(0, bisect.bisect_left(self._frame_ticks, tl_start) - 1)
        hi = bisect.bisect_right(self._frame_ticks, cur_tick)
        out: list[tuple[float, float, int, bool, bool]] = []
        for fi in range(lo, hi):
            ft, _, p_states = self.frames[fi]
            pst = next((p for p in p_states if p[0] == p_idx), None)
            if pst is None:
                continue
            u = max(0.0, min(1.0, (ft - tl_start) / float(win_ticks)))
            is_alive = bool(pst[6] == 1)
            spd = float(pst[10]) if (is_alive and len(pst) > 10) else 0.0
            max_spd = int(pst[11]) if len(pst) > 11 else 250
            is_air = bool(pst[12]) if (is_alive and len(pst) > 12) else False
            out.append((u, spd, max_spd, is_air, is_alive))
        if out and out[-1][4] and out[-1][0] < 0.999 and p_idx == self.pov_idx:
            live_spd, live_max_spd, live_is_air = self._get_pov_weapon_state(render_tick)
            out.append((1.0, live_spd, live_max_spd, live_is_air, True))
        return out

    def _get_strafe_spans(self, p_idx: int, cur_tick: int) -> list[tuple[float, float, int]]:
        if p_idx < 0 or p_idx >= len(self.keystrokes):
            return []
        ticks_list, masks_list = self.keystrokes[p_idx]
        if not ticks_list:
            return []

        win_ticks = self._strafe_window_ticks()
        tl_start = cur_tick - (win_ticks - 1)
        tl_end = cur_tick + 1
        idx0 = max(0, bisect.bisect_right(ticks_list, tl_start) - 1)
        idx1 = bisect.bisect_right(ticks_list, cur_tick) - 1
        if idx1 < 0:
            return []

        merged: list[list[int]] = []
        n_rle = len(ticks_list)
        for i in range(idx0, idx1 + 1):
            s = max(tl_start, ticks_list[i])
            e = min(tl_end, ticks_list[i + 1]) if (i + 1) < n_rle else tl_end
            if e <= s:
                continue
            lat = masks_list[i] & (KEY_A | KEY_D)
            if merged and merged[-1][2] == lat and merged[-1][1] == s:
                merged[-1][1] = e
            else:
                merged.append([s, e, lat])

        return [
            (max(0.0, (s - tl_start) / float(win_ticks)), min(1.0, (e - tl_start) / float(win_ticks)), lat)
            for s, e, lat in merged
            if e > s
        ]

    def _get_active_flash_card(
        self, p_idx: int, cur_tick: int
    ) -> tuple[str, int, int, float, float, float, int, bool] | None:
        tr = max(1.0, self.tickrate)
        events: list[tuple[int, int, float]] = []
        if 0 <= p_idx < len(self.flash_hits) and self.flash_hits[p_idx]:
            p_fh = self.flash_hits[p_idx]
            p_fht = self._flash_hit_ticks[p_idx]
            pos = bisect.bisect_right(p_fht, cur_tick) - 1
            if pos < 0:
                return None
            max_lookback_ticks = int(round(16.0 * tr))
            i = pos
            while i >= 0 and (cur_tick - p_fht[i]) <= max_lookback_ticks:
                ev = p_fh[i]
                events.append((int(ev[0]), int(ev[1]), float(ev[2])))
                i -= 1
            events.reverse()
        elif 0 <= p_idx < len(self.flashes) and self.flashes[p_idx]:
            p_fl = self.flashes[p_idx]
            p_ft = self._flash_ticks[p_idx]
            pos = bisect.bisect_right(p_ft, cur_tick) - 1
            if pos < 0:
                return None
            max_lookback_ticks = int(round(16.0 * tr))
            i = pos
            while i >= 0 and (cur_tick - p_ft[i]) <= max_lookback_ticks:
                fl_tick, count, total_dur = p_fl[i]
                for k in range(max(1, int(count))):
                    events.append((int(fl_tick), -(i * 16 + k + 1), float(total_dur)))
                i -= 1
            events.sort(key=lambda e: e[0])
        else:
            return None

        if not events:
            return None

        cur_sec = cur_tick / tr
        fade_sec = 0.5
        bursts: list[tuple[int, list[tuple[int, int, float]], float, float, float]] = []
        cur_start = events[0][0]
        cur_evs: list[tuple[int, int, float]] = [events[0]]
        cur_max_end = events[0][0] / tr + events[0][2]

        for ev in events[1:]:
            ev_sec = ev[0] / tr
            if ev_sec <= cur_max_end + 0.1:
                cur_evs.append(ev)
                ev_end = ev_sec + ev[2]
                if ev_end > cur_max_end:
                    cur_max_end = ev_end
            else:
                vis_end = max(cur_max_end, cur_start / tr + 1.8)
                bursts.append((cur_start, cur_evs, cur_max_end, vis_end, vis_end + fade_sec))
                cur_start = ev[0]
                cur_evs = [ev]
                cur_max_end = ev_sec + ev[2]
        vis_end = max(cur_max_end, cur_start / tr + 1.8)
        bursts.append((cur_start, cur_evs, cur_max_end, vis_end, vis_end + fade_sec))

        live = [b for b in bursts if cur_sec <= b[4]]
        if not live:
            return None

        blinding_bursts = [b for b in live if b[2] > cur_sec]
        if blinding_bursts:
            burst_start, burst_evs, _, vis_end, _ = max(blinding_bursts, key=lambda b: (b[2], b[0]))
        else:
            burst_start, burst_evs, _, vis_end, _ = max(live, key=lambda b: (b[3], b[0]))

        count = len({ev[1] for ev in burst_evs})
        blinding_evs = [ev for ev in burst_evs if (ev[0] / tr + ev[2]) > cur_sec]
        if blinding_evs:
            gov = max(blinding_evs, key=lambda e: (e[0] / tr + e[2], e[2]))
            display_dur = float(gov[2])
            rem_sec = max(0.0, (gov[0] / tr + gov[2]) - cur_sec)
            bar_frac = max(0.0, min(1.0, rem_sec / max(0.1, display_dur)))
        else:
            gov = max(burst_evs, key=lambda e: (e[0] / tr + e[2], e[2]))
            display_dur = float(gov[2])
            bar_frac = 0.0
        fade_alpha = 1.0 if cur_sec <= vis_end else max(0.0, 1.0 - (cur_sec - vis_end) / fade_sec)
        if fade_alpha <= 0.01:
            return None
        return UtilityHitCard("flash", burst_start, count, display_dur, bar_frac, fade_alpha, 0, False)

    def _get_active_damage_card(
        self,
        kind: Literal["he", "fire"],
        hits_by_player: list,
        ticks_by_player: list,
        p_idx: int,
        cur_tick: int,
        *,
        gap_sec: float,
        hold_sec: float,
        fade_sec: float,
        max_span_sec: float | None = None,
        burning_win_sec: float = 0.0,
    ) -> UtilityHitCard | None:
        if p_idx < 0 or p_idx >= len(hits_by_player):
            return None
        evs = hits_by_player[p_idx]
        ticks = ticks_by_player[p_idx]
        if not evs:
            return None
        pos = bisect.bisect_right(ticks, cur_tick) - 1
        if pos < 0:
            return None

        tr = max(1.0, self.tickrate)
        last_tick = ticks[pos]
        age_last = (cur_tick - last_tick) / tr
        if age_last < 0.0 or age_last > hold_sec + fade_sec:
            return None

        gap_ticks = int(round(gap_sec * tr))
        max_span_ticks = int(round(max_span_sec * tr)) if max_span_sec is not None else None
        start_idx = pos
        while start_idx > 0:
            prev_tick = ticks[start_idx - 1]
            if (ticks[start_idx] - prev_tick) > gap_ticks:
                break
            if max_span_ticks is not None and (last_tick - prev_tick) > max_span_ticks:
                break
            start_idx -= 1

        start_tick = ticks[start_idx]
        victims: set[int] = set()
        killed_victims: set[int] = set()
        total_dmg = 0
        for _, v_idx, dmg, killed in evs[start_idx : pos + 1]:
            victims.add(v_idx)
            total_dmg += dmg
            if killed:
                killed_victims.add(v_idx)

        is_burning = burning_win_sec > 0.0 and age_last <= burning_win_sec
        if is_burning:
            bar_frac = 1.0
        elif burning_win_sec > 0.0:
            bar_frac = max(0.0, min(1.0, 1.0 - (age_last - burning_win_sec) / max(0.1, hold_sec - burning_win_sec)))
        else:
            bar_frac = max(0.0, min(1.0, 1.0 - age_last / hold_sec))
        fade_alpha = 1.0 if age_last <= hold_sec else max(0.0, 1.0 - (age_last - hold_sec) / fade_sec)
        if fade_alpha <= 0.01:
            return None
        return UtilityHitCard(kind, start_tick, len(victims), float(total_dmg), bar_frac, fade_alpha, len(killed_victims), is_burning)

    def _get_active_he_card(self, p_idx: int, cur_tick: int) -> UtilityHitCard | None:
        return self._get_active_damage_card(
            "he", self._he_hits, self._he_hit_ticks, p_idx, cur_tick, gap_sec=0.6, hold_sec=2.6, fade_sec=0.5
        )

    def _get_active_fire_card(self, p_idx: int, cur_tick: int) -> UtilityHitCard | None:
        return self._get_active_damage_card(
            "fire",
            self._fire_hits,
            self._fire_hit_ticks,
            p_idx,
            cur_tick,
            gap_sec=2.2,
            hold_sec=2.2,
            fade_sec=0.5,
            max_span_sec=10.0,
            burning_win_sec=0.45,
        )

    def _get_active_utility_hits(self, p_idx: int, cur_tick: int) -> list[UtilityHitCard]:
        cards: list[UtilityHitCard] = []
        for fn in (self._get_active_flash_card, self._get_active_he_card, self._get_active_fire_card):
            card = fn(p_idx, cur_tick)
            if card is not None:
                cards.append(card)
        kind_order = {"flash": 0, "he": 1, "fire": 2}
        cards.sort(key=lambda c: (c.start_tick, kind_order.get(c.kind, 9)))
        return cards

    def _compute_noise_circle(self, display_tick: int) -> tuple[float, float] | None:
        pov_alive = False
        if self.frames:
            fi = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(float(display_tick)))))
            pov_st = next((p for p in self.frames[fi][2] if p[0] == self.pov_idx), None)
            pov_alive = bool(pov_st and pov_st[6] == 1)

        if not pov_alive or not (0 <= self.pov_idx < len(self.footsteps)):
            return None

        fs_ticks = self.footsteps[self.pov_idx]
        if not fs_ticks:
            return None
        fpos = bisect.bisect_right(fs_ticks, display_tick) - 1
        if fpos < 0:
            return None
        fs_age = (display_tick - fs_ticks[fpos]) / max(1.0, self.tickrate)
        if 0.0 <= fs_age <= 0.35:
            return (1100.0, 1.0)
        if 0.35 < fs_age <= 0.60:
            alpha = max(0.0, 1.0 - (fs_age - 0.35) / 0.25)
            if alpha > 0.02:
                return (1100.0, alpha)
        return None

    def _refresh_hud_overlays(
        self,
        *,
        force: bool = True,
        now: float | None = None,
        tab_held: bool | None = None,
    ):
        t_now = time.monotonic() if now is None else now
        if tab_held is None:
            tab_h = bool(self._cs2_foreground and not self.calib_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        else:
            tab_h = bool(tab_held)
        anim_bucket = int(t_now * 60.0)

        render_tick = self._render_tick()
        display_tick = int(round(render_tick))
        tv_lead, _, _ = self._trueview_pov_lead_ticks()
        pov_render_tick = render_tick + tv_lead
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
                self.calib_mode,
                tab_h,
            )
            if force or keys_sig != self._hud_paint_sigs.get("keys_enabled"):
                self._hud_paint_sigs["keys_enabled"] = keys_sig
                if self.keystroke_overlay.isVisible():
                    self.keystroke_overlay.update()

        if self.cfg.get("strafe_enabled", True):
            win_ticks = self._strafe_window_ticks()
            strafe_style = self.cfg.get("strafe_style")
            strafe_data_key = (self.pov_idx, pov_display_tick, win_ticks, strafe_style, self.calib_mode)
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
                self.calib_mode,
                tab_h,
                self.pov_idx,
            )
            if force or strafe_sig != self._hud_paint_sigs.get("strafe_enabled"):
                self._hud_paint_sigs["strafe_enabled"] = strafe_sig
                if self.strafe_overlay.isVisible():
                    self.strafe_overlay.update()

        if self.cfg.get("flash_enabled", True):
            flash_data_key = (self.pov_idx, display_tick)
            if force or flash_data_key != self._hud_flash_data_key:
                self._hud_flash_data_key = flash_data_key
                self.flash_overlay.active_hits = self._get_active_utility_hits(self.pov_idx, display_tick)
            has_burn_pulse = (
                self._is_playing
                and not self.calib_mode
                and any(h.is_burning for h in self.flash_overlay.active_hits)
            )
            flash_sig = (
                _utility_hits_paint_sig(self.flash_overlay.active_hits),
                self.cfg.get("hud_alpha"),
                self.cfg.get("flash_scale"),
                self.calib_mode,
                tab_h,
                anim_bucket if has_burn_pulse else 0,
            )
            if force or flash_sig != self._hud_paint_sigs.get("flash_enabled"):
                self._hud_paint_sigs["flash_enabled"] = flash_sig
                if self.flash_overlay.isVisible():
                    self.flash_overlay.update()
        else:
            self._hud_flash_data_key = None
            self.flash_overlay.active_hits = []
            self._hud_paint_sigs.pop("flash_enabled", None)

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
                and not self.calib_mode
                and bool(self.voice_overlay.active_speakers)
            )
            voice_sig = (
                _voice_speakers_paint_sig(self.voice_overlay.active_speakers),
                self.cfg.get("hud_alpha"),
                self.cfg.get("voice_scale"),
                self.calib_mode,
                tab_h,
                anim_bucket if has_voice_pulse else 0,
            )
            if force or voice_sig != self._hud_paint_sigs.get("voice_hud_enabled"):
                self._hud_paint_sigs["voice_hud_enabled"] = voice_sig
                if self.voice_overlay.isVisible():
                    self.voice_overlay.update()
        else:
            self._hud_voice_data_key = None
            self.voice_overlay.active_speakers = []
            self._hud_paint_sigs.pop("voice_hud_enabled", None)

        if self.cfg.get("next_round_enabled", True):
            skip_info = (
                self._get_active_death_skip()
                or self._get_active_final_pause()
                or self._get_active_halftime_skip()
                or self._get_active_save_skip()
            )
            self.next_round_overlay.active_skip = skip_info
            skip_norm = _skip_banner_paint_sig(skip_info)
            nr_sig = (
                skip_norm,
                self.cfg.get("hud_alpha"),
                self.cfg.get("next_round_scale"),
                self.calib_mode,
                tab_h,
            )
            if force or nr_sig != self._hud_paint_sigs.get("next_round_enabled"):
                self._hud_paint_sigs["next_round_enabled"] = nr_sig
                if self.next_round_overlay.isVisible():
                    self.next_round_overlay.update()
        else:
            self.next_round_overlay.active_skip = None
            self._hud_paint_sigs.pop("next_round_enabled", None)

        if self.cfg.get("nade_chat_enabled", True):
            nade_data_key = (display_tick, round(render_tick, 1), self.pov_idx)
            if force or nade_data_key != self._hud_nade_data_key:
                self._hud_nade_data_key = nade_data_key
                self.nade_chat_overlay.active_messages = self._get_active_nade_chat(display_tick, render_tick)
            nade_sig = (
                _nade_chat_paint_sig(self.nade_chat_overlay.active_messages),
                self.cfg.get("hud_alpha"),
                self.cfg.get("nade_chat_scale"),
                self.calib_mode,
                tab_h,
            )
            if force or nade_sig != self._hud_paint_sigs.get("nade_chat_enabled"):
                self._hud_paint_sigs["nade_chat_enabled"] = nade_sig
                if self.nade_chat_overlay.isVisible():
                    self.nade_chat_overlay.update()
        else:
            self._hud_nade_data_key = None
            self.nade_chat_overlay.active_messages = []
            self._hud_paint_sigs.pop("nade_chat_enabled", None)

    def _get_player_frame_meta(self, tick: float | None = None) -> dict[int, tuple[int, bool, str]]:
        if not self.frames:
            return {}
        if tick is not None:
            fi = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(tick))))
        else:
            fi = max(0, min(len(self.frames) - 1, int(self.exact_frame)))
        return {int(p[0]): (int(p[5]), bool(p[6]), str(p[7])) for p in self.frames[fi][2]}

    def _pov_team_pidxs(self, meta: dict[int, tuple[int, bool, str]] | None = None) -> tuple[int, set[int]]:
        if meta is None:
            meta = self._get_player_frame_meta()
        if self.pov_idx in meta:
            pov_team = meta[self.pov_idx][0]
            team_pidxs = {pid for pid, (tm, _, _) in meta.items() if tm == pov_team}
        else:
            pov_pl = next((p for p in self.players if int(p.get("idx", -1)) == self.pov_idx), None)
            pov_team = int(pov_pl.get("init_team", 0)) if pov_pl else 0
            if pov_team in (2, 3):
                team_pidxs = {int(p["idx"]) for p in self.players if int(p.get("init_team", 0)) == pov_team}
            else:
                team_pidxs = {self.pov_idx}
        team_pidxs.add(self.pov_idx)
        return (pov_team, team_pidxs)

    def _get_place_at(self, p_idx: int, tick: int) -> str:
        if not (0 <= p_idx < len(self.player_places)):
            return ""
        ticks = self._player_place_ticks[p_idx]
        if not ticks:
            return ""
        pos = bisect.bisect_right(ticks, tick) - 1
        if pos < 0:
            return ""
        pid = int(self.player_places[p_idx][pos][1])
        if 0 <= pid < len(self.places):
            return self.places[pid]
        return ""

    def _get_active_nade_chat(
        self, cur_tick: int, cur_tick_f: float | None = None
    ) -> list[NadeChatMessage]:
        if not self.nade_throws or not self.frames:
            return []
        meta = self._get_player_frame_meta(float(cur_tick))
        pov_team, _ = self._pov_team_pidxs(meta)
        if pov_team not in (2, 3):
            return []
        rate = max(1.0, self.tickrate)
        tick_f = float(cur_tick) if cur_tick_f is None else cur_tick_f
        max_age_ticks = int(math.ceil(NADE_CHAT_FADE_OUT_END_SEC * rate))
        lo = bisect.bisect_left(self._nade_throw_ticks, cur_tick - max_age_ticks)
        hi = bisect.bisect_right(self._nade_throw_ticks, cur_tick)
        active: list[NadeChatMessage] = []
        for ev in self.nade_throws[lo:hi]:
            ev_tick, p_idx, nade_code, ev_team = int(ev[0]), int(ev[1]), str(ev[2]), int(ev[3])
            if ev_team != pov_team:
                continue
            age_sec = (tick_f - float(ev_tick)) / rate
            if age_sec < 0.0 or age_sec > NADE_CHAT_FADE_OUT_END_SEC:
                continue
            if age_sec < NADE_CHAT_FADE_IN_SEC:
                alpha = max(0.0, age_sec / NADE_CHAT_FADE_IN_SEC)
            elif age_sec <= NADE_CHAT_HOLD_SEC:
                alpha = 1.0
            else:
                alpha = max(
                    0.0,
                    1.0 - (age_sec - NADE_CHAT_HOLD_SEC) / max(0.01, NADE_CHAT_FADE_OUT_END_SEC - NADE_CHAT_HOLD_SEC),
                )
            if alpha <= 0.01:
                continue
            name = self._player_names.get(p_idx, "Player")
            p_color = meta[p_idx][2] if p_idx in meta else "gray"
            dot_rgb = VOICE_PLAYER_RGB.get(p_color, VOICE_PLAYER_RGB["gray"])
            place = self._get_place_at(p_idx, ev_tick)
            active.append(NadeChatMessage(ev_team, dot_rgb, name, nade_code, alpha, place))
        return active[-NADE_CHAT_MAX_ROWS:]

    def _active_enemy_reaction_map(
        self,
        cur_tick: int | None = None,
        team_pidxs: set[int] | None = None,
    ) -> dict[int, float]:
        if not bool(self.cfg.get("voice_enemy_reaction", False)):
            return {}
        if str(self.cfg.get("voice_mode", "team")) != "team":
            return {}
        if self._voice_solo or not self._voice_spectating_player:
            return {}
        if not (0 <= self.pov_idx < len(self.kill_events)):
            return {}
        p_kills = self.kill_events[self.pov_idx]
        if not p_kills:
            return {}

        tick = int(round(self._exact_tick)) if cur_tick is None else int(cur_tick)
        dur_sec = max(
            VOICE_REACTION_SEC_MIN,
            min(VOICE_REACTION_SEC_MAX, int(self.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT))),
        )
        dur_ticks = max(1, int(round(dur_sec * self.tickrate)))

        starts = self._kill_event_ticks[self.pov_idx]
        lo = bisect.bisect_left(starts, tick - dur_ticks)
        hi = bisect.bisect_right(starts, tick)
        if lo >= hi:
            return {}

        if team_pidxs is None:
            _, team_pidxs = self._pov_team_pidxs()

        result: dict[int, float] = {}
        for k_tick, v_idx in p_kills[lo:hi]:
            if v_idx == self.pov_idx or v_idx in self._voice_muted or v_idx in team_pidxs:
                continue
            end_tick = k_tick + dur_ticks
            if tick >= end_tick:
                continue
            rem = max(0.0, min(1.0, (end_tick - tick) / float(dur_ticks)))
            if v_idx not in result or rem > result[v_idx]:
                result[v_idx] = rem
        return result

    def _effective_voice_pidxs(self, cur_tick: int | None = None) -> tuple[set[int], bool]:
        mode = str(self.cfg.get("voice_mode", "team"))
        if mode == "off":
            return (set(), False)
        if self._voice_solo:
            return (set(self._voice_solo), False)
        if mode == "all":
            all_idxs = {int(p["idx"]) for p in self.players}
            if not self._voice_muted:
                return (all_idxs, True)
            return (all_idxs - self._voice_muted, False)

        _, team_pidxs = self._pov_team_pidxs()
        reaction_map = self._active_enemy_reaction_map(cur_tick=cur_tick, team_pidxs=team_pidxs)
        return ((team_pidxs | set(reaction_map.keys())) - self._voice_muted, False)

    def _compute_voice_mask(self) -> tuple[int, int]:
        allowed, use_all = self._effective_voice_pidxs()
        if use_all:
            return (-1, -1)
        if not allowed:
            return (0, 0)

        mask = 0
        for p_idx in allowed:
            slot = self._player_voice_slots.get(p_idx)
            if slot is not None and 0 <= slot < 64:
                mask |= 1 << slot
        return (_u32_to_i32(mask & 0xFFFFFFFF), _u32_to_i32((mask >> 32) & 0xFFFFFFFF))

    def _sync_voice_cvars(self, force: bool = False, netcon_ok: bool | None = None, in_menu: bool = False):
        if self._is_preview:
            self._last_voice_mask = None
            return
        if netcon_ok is None:
            with self.sync_state.lock:
                netcon_ok = self.sync_state.netcon_connected
        if not netcon_ok or in_menu:
            self._last_voice_mask = None
            return
        mask = self._compute_voice_mask()
        if (force or mask != self._last_voice_mask) and self.netcon.set_voice_indices(mask[0], mask[1]):
            self._last_voice_mask = mask

    def _apply_voice_change(self, sync_calib: bool = False):
        self._sync_voice_cvars(force=True, in_menu=self._last_voice_in_menu)
        if sync_calib:
            self.voice_overlay.sync_calib_mode(self.calib_mode)
        self._refresh_hud_overlays()
        self.update()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_voice_ui()

    def set_voice_mode(self, mode: str):
        if mode not in VOICE_MODES:
            return
        self.cfg["voice_mode"] = mode
        if mode in ("team", "all"):
            self._voice_solo.clear()
        self._save_cfg()
        self._apply_voice_change(sync_calib=True)

    def set_voice_hud_enabled(self, enabled: bool):
        self.cfg["voice_hud_enabled"] = bool(enabled)
        self._save_cfg()
        self.voice_overlay.sync_calib_mode(self.calib_mode)
        self._refresh_hud_overlays()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_voice_ui()

    def set_voice_enemy_reaction(self, enabled: bool):
        self.cfg["voice_enemy_reaction"] = bool(enabled)
        self._save_cfg()
        self._apply_voice_change()
        if self.calib_mode:
            self.voice_overlay.update()

    def set_voice_enemy_reaction_sec(self, sec: int):
        clamped = max(VOICE_REACTION_SEC_MIN, min(VOICE_REACTION_SEC_MAX, int(sec)))
        self.cfg["voice_enemy_reaction_sec"] = clamped
        self._save_cfg()
        self._apply_voice_change()

    def toggle_voice_mute(self, p_idx: int):
        p_idx = int(p_idx)
        if p_idx in self._voice_muted:
            self._voice_muted.discard(p_idx)
        else:
            self._voice_muted.add(p_idx)
            self._voice_solo.discard(p_idx)
        self._apply_voice_change()

    def toggle_voice_solo(self, p_idx: int):
        p_idx = int(p_idx)
        sync_calib = False
        if p_idx in self._voice_solo:
            self._voice_solo.discard(p_idx)
        else:
            self._voice_solo.add(p_idx)
            self._voice_muted.discard(p_idx)
            if str(self.cfg.get("voice_mode", "team")) == "off":
                self.cfg["voice_mode"] = "team"
                self._save_cfg()
                sync_calib = True
        self._apply_voice_change(sync_calib=sync_calib)

    def clear_voice_mixer(self):
        self._voice_muted.clear()
        self._voice_solo.clear()
        self._apply_voice_change()

    def resolve_player(self, query: str) -> dict | None:
        return resolve_player_record(self.players, query)

    def spectate_player(self, player_query: str) -> tuple[dict | None, str]:
        pl = self.resolve_player(player_query)
        if pl is None:
            return (None, "not_found")
        if self._lock_enabled:
            self.set_player_lock(False)
            if hasattr(self, "settings_win"):
                self.settings_win.refresh_state()
        with self.sync_state.lock:
            obs_slots = dict(self.sync_state.gsi_observer_slots)
            p_names = dict(self.sync_state.gsi_player_names)
        cmd = self._build_spec_cmd_for(
            str(pl.get("steamid", "")),
            str(pl.get("name", "")),
            obs_slots,
            p_names,
            0,
        )
        if not cmd or not self.netcon.send_cmd(cmd):
            return (None, "disconnected")
        self.pov_idx = int(pl["idx"])
        self._refresh_hud_overlays(force=True)
        self.update()
        return (pl, "")

    def jump_to_round(self, round_num_1based: int) -> tuple[int, int] | None:
        if not self.rounds:
            self._last_jump_status = "no_rounds"
            return None
        n_rounds = len(self.rounds)
        target_ri = max(0, min(n_rounds - 1, int(round_num_1based) - 1))
        target_tick = self._round_entry_tick(target_ri)
        now = time.monotonic()
        if not self._jump_locked_to(target_tick, now):
            return None
        self._lock_last_kill_idx = None
        self._on_manual_seek(target_tick)
        return (target_ri + 1, n_rounds)

    def set_voice_player_state(
        self,
        player_query: str,
        mute: bool | None = None,
        solo: bool | None = None,
    ) -> dict | None:
        pl = self.resolve_player(player_query)
        if pl is None:
            return None
        p_idx = int(pl["idx"])
        sync_calib = False
        if mute is True:
            self._voice_muted.add(p_idx)
            self._voice_solo.discard(p_idx)
        elif mute is False:
            self._voice_muted.discard(p_idx)
        if solo is True:
            self._voice_solo.add(p_idx)
            self._voice_muted.discard(p_idx)
            if str(self.cfg.get("voice_mode", "team")) == "off":
                self.cfg["voice_mode"] = "team"
                self._save_cfg()
                sync_calib = True
        elif solo is False:
            self._voice_solo.discard(p_idx)
        self._apply_voice_change(sync_calib=sync_calib)
        return pl

    def apply_settings(self, updates: dict) -> tuple[dict[str, object], list[str]]:
        clean, errors = validate_overlay_cfg_updates(updates, current_cfg=self.cfg)
        if errors:
            return ({}, errors)
        if not clean:
            return ({}, [])

        for k, val in clean.items():
            if k == "radar_enabled":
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
            self.keystroke_overlay.sync_calib_mode(self.calib_mode)
        if "strafe_enabled" in clean:
            self.strafe_overlay.sync_calib_mode(self.calib_mode)
        if "flash_enabled" in clean:
            self.flash_overlay.sync_calib_mode(self.calib_mode)
        if "next_round_enabled" in clean:
            self.next_round_overlay.sync_calib_mode(self.calib_mode)
        if "nade_chat_enabled" in clean:
            self.nade_chat_overlay.sync_calib_mode(self.calib_mode)

        if "keys_style" in clean or "keys_scale" in clean:
            self.keystroke_overlay.apply_scale()
        if "strafe_style" in clean or "strafe_scale" in clean or "strafe_width" in clean:
            self.strafe_overlay.apply_scale()
        if "flash_scale" in clean:
            self.flash_overlay.apply_scale()
        if "next_round_scale" in clean:
            self.next_round_overlay.apply_scale()
        if "nade_chat_scale" in clean:
            self.nade_chat_overlay.apply_scale()
        if "voice_scale" in clean:
            self.voice_overlay.apply_scale()

        placement_keys = {
            "rel_x",
            "rel_y",
            "rel_size",
            "stretch_43",
            "keys_rel_x",
            "keys_rel_y",
            "strafe_rel_x",
            "strafe_rel_y",
            "flash_rel_x",
            "flash_rel_y",
            "next_round_rel_x",
            "next_round_rel_y",
            "nade_chat_rel_x",
            "nade_chat_rel_y",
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

    def get_status_snapshot(self) -> dict:
        round_info = self.current_round_info()
        kill_info = self.current_locked_kill_info()
        pov_pl = next((p for p in self.players if int(p.get("idx", -1)) == self.pov_idx), None)
        cur_tick = int(round(self._exact_tick))
        start_tick = int(self._frame_ticks[0]) if self._frame_ticks else 0
        total_ticks = (
            int(self._frame_ticks[-1])
            if self._frame_ticks
            else (int(self.rounds[-1]["end_tick"]) if self.rounds else 0)
        )
        progress = (
            round(max(0.0, min(1.0, (cur_tick - start_tick) / float(total_ticks - start_tick))), 4)
            if total_ticks > start_tick
            else 0.0
        )
        if round_info is not None and 0 <= (round_info[0] - 1) < len(self.rounds):
            cur_round_obj = self.rounds[round_info[0] - 1]
            round_start_tick: int | None = int(cur_round_obj.get("start_tick", 0))
            round_end_tick: int | None = int(cur_round_obj.get("end_tick", 0))
        else:
            round_start_tick = None
            round_end_tick = None
        meta = self._get_player_frame_meta(float(cur_tick))
        if self.pov_idx in meta:
            pov_team = int(meta[self.pov_idx][0])
            pov_alive: bool | None = bool(meta[self.pov_idx][1])
        else:
            pov_team = int(pov_pl.get("init_team", 0)) if pov_pl else 0
            pov_alive = None
        match_ended = bool(
            self._lock_final_paused
            or (self.rounds and cur_tick >= int(self.rounds[-1]["end_tick"]) - 32)
        )
        skip_info = self.next_round_overlay.active_skip
        active_skip = (
            {
                "mode": skip_info.mode,
                "label": skip_info.label,
                "target_round": int(skip_info.target_round_idx) + 1,
                "target_tick": int(skip_info.target_tick),
                "remaining_sec": round(float(skip_info.remaining_sec), 2),
            }
            if skip_info is not None
            else None
        )
        sid_by_idx = {int(p["idx"]): str(p.get("steamid", "")) for p in self.players}
        if self.has_voice and str(self.cfg.get("voice_mode", "team")) != "off":
            active_speakers = [
                {
                    "idx": int(s.player_idx),
                    "name": str(s.name),
                    "steamid": sid_by_idx.get(int(s.player_idx), ""),
                    "team": int(s.team_num),
                    "alive": bool(s.is_alive),
                    "is_pov": bool(s.is_pov),
                    "is_enemy_reaction": bool(s.is_reaction),
                    "place": str(s.place),
                }
                for s in self._get_active_speakers(cur_tick)
            ]
        else:
            active_speakers = []
        return {
            "demo": {
                "is_preview": bool(self._is_preview),
                "map_name": str(self.overview.get("map_name", "")),
                "tickrate": self.tickrate,
                "total_rounds": len(self.rounds),
                "has_voice": bool(self.has_voice),
                "has_keystrokes": bool(self.has_keystrokes),
                "players": [
                    {
                        "idx": int(p.get("idx", 0)),
                        "name": str(p.get("name", "")),
                        "steamid": str(p.get("steamid", "")),
                        "init_team": int(p.get("init_team", 0)),
                    }
                    for p in self.players
                ],
            },
            "playback": {
                "tick": cur_tick,
                "total_ticks": total_ticks,
                "progress": progress,
                "round": round_info[0] if round_info else None,
                "total_rounds": round_info[1] if round_info else len(self.rounds),
                "round_start_tick": round_start_tick,
                "round_end_tick": round_end_tick,
                "is_playing": bool(self._is_playing),
                "playback_rate": round(float(self._playback_rate), 3),
                "pov_idx": int(self.pov_idx),
                "pov_steamid": str(pov_pl.get("steamid", "")) if pov_pl else "",
                "pov_name": str(pov_pl.get("name", "")) if pov_pl else "",
                "pov_team": pov_team,
                "pov_alive": pov_alive,
                "enemies_visible": not bool(self.pov_mode),
                "calib_mode": bool(self.calib_mode),
                "active_skip": active_skip,
                "final_round_paused": bool(self._lock_final_paused),
                "match_ended": match_ended,
            },
            "player_lock": {
                "enabled": bool(self._lock_enabled),
                "target_steamid": self._lock_target_sid,
                "target_name": self._lock_target_name,
                "death_delay": int(self.cfg.get("player_lock_delay", PLAYER_LOCK_DEATH_DELAY_DEFAULT)),
                "round_lead": self.cfg.get("player_lock_round_lead", PLAYER_LOCK_ROUND_LEAD_DEFAULT),
                "save_skip": bool(self._lock_save_skip),
                "enemy_save_skip": bool(self._lock_enemy_save_skip),
                "halftime_skip": bool(self._halftime_skip),
                "kill_current": kill_info[0] if kill_info else None,
                "kill_total": kill_info[1] if kill_info else 0,
            },
            "voice": {
                "mode": str(self.cfg.get("voice_mode", "team")),
                "hud_enabled": bool(self.cfg.get("voice_hud_enabled", True)),
                "enemy_reaction": bool(self.cfg.get("voice_enemy_reaction", False)),
                "enemy_reaction_sec": int(self.cfg.get("voice_enemy_reaction_sec", VOICE_REACTION_SEC_DEFAULT)),
                "muted_steamids": [sid_by_idx[i] for i in sorted(self._voice_muted) if i in sid_by_idx],
                "solo_steamids": [sid_by_idx[i] for i in sorted(self._voice_solo) if i in sid_by_idx],
                "active_speakers": active_speakers,
            },
        }

    def _voice_interval_state(
        self, p_idx: int, cur_tick: int, hold_ticks: int, fade_ticks: int
    ) -> tuple[int, float] | None:
        starts = self._voice_starts[p_idx]
        pos = bisect.bisect_right(starts, cur_tick) - 1
        if pos < 0:
            return None
        iv_start, iv_end = self.voice_intervals[p_idx][pos]
        if cur_tick < iv_start or cur_tick > iv_end + hold_ticks + fade_ticks:
            return None
        if cur_tick <= iv_end + hold_ticks:
            alpha = 1.0
        else:
            alpha = max(0.0, 1.0 - (cur_tick - (iv_end + hold_ticks)) / float(fade_ticks))
        return (int(iv_start), alpha) if alpha > 0.02 else None

    def _get_active_speakers(self, cur_tick: int) -> list[VoiceSpeaker]:
        allowed, use_all = self._effective_voice_pidxs(cur_tick=cur_tick)
        if (not use_all and not allowed) or not self.voice_intervals or not self.frames:
            return []

        state_by_idx = self._get_player_frame_meta(float(cur_tick))
        pov_team, team_pidxs = self._pov_team_pidxs(state_by_idx)
        reaction_map = self._active_enemy_reaction_map(cur_tick=cur_tick, team_pidxs=team_pidxs)

        hold_ticks = int(round(VOICE_HOLD_SEC * self.tickrate))
        fade_ticks = max(1, int(round(VOICE_FADE_SEC * self.tickrate)))

        active: list[tuple[int, bool, VoiceSpeaker]] = []
        for p_idx, p_ivs in enumerate(self.voice_intervals):
            if not p_ivs or p_idx >= len(self._voice_starts):
                continue
            if not use_all and p_idx not in allowed:
                continue
            if p_idx in state_by_idx:
                p_team, is_alive, p_color = state_by_idx[p_idx]
            else:
                pl = next((p for p in self.players if int(p.get("idx", -1)) == p_idx), None)
                p_team = int(pl.get("init_team", 0)) if pl else 0
                is_alive = False
                p_color = "gray"
            is_enemy = pov_team in (2, 3) and p_team in (2, 3) and p_team != pov_team
            is_pov = bool(self._voice_spectating_player and p_idx == self.pov_idx)
            is_reaction = p_idx in reaction_map
            reaction_frac = reaction_map.get(p_idx, 0.0)

            iv_state = self._voice_interval_state(p_idx, cur_tick, hold_ticks, fade_ticks)
            if iv_state is None:
                continue
            iv_start, alpha = iv_state
            dot_rgb = VOICE_PLAYER_RGB.get(p_color, VOICE_PLAYER_RGB["gray"])
            name = self._player_names.get(p_idx, "Player")
            place = self._get_place_at(p_idx, cur_tick) if (is_alive and not is_reaction) else ""
            spk = VoiceSpeaker(p_idx, name, p_team, dot_rgb, is_alive, is_pov, alpha, is_reaction, reaction_frac, place)
            active.append((iv_start, is_enemy, spk))

        active.sort(key=lambda item: (item[0], item[2].player_idx))
        if len(active) > VOICE_MAX_ROWS:
            active.sort(
                key=lambda item: (
                    0 if (item[2].is_reaction or item[2].is_pov) else (2 if item[1] else 1),
                    item[0],
                    item[2].player_idx,
                )
            )
            active = active[:VOICE_MAX_ROWS]
            active.sort(key=lambda item: (item[0], item[2].player_idx))
        return [item[2] for item in active]

    def _get_radar_speaking_alphas(self, cur_tick: int) -> dict[int, float]:
        allowed, use_all = self._effective_voice_pidxs(cur_tick=cur_tick)
        if (not use_all and not allowed) or not self.voice_intervals:
            return {}

        hold_ticks = int(round(VOICE_HOLD_SEC * self.tickrate))
        fade_ticks = max(1, int(round(VOICE_FADE_SEC * self.tickrate)))
        out: dict[int, float] = {}
        for p_idx, p_ivs in enumerate(self.voice_intervals):
            if p_idx == self.pov_idx or not p_ivs or p_idx >= len(self._voice_starts):
                continue
            if not use_all and p_idx not in allowed:
                continue
            iv_state = self._voice_interval_state(p_idx, cur_tick, hold_ticks, fade_ticks)
            if iv_state is not None:
                out[p_idx] = iv_state[1]
        return out

    def _update_last_seen_and_deaths(self, f_idx: int):
        if not self.frames:
            return
        cur_tick = self.frames[f_idx][0]
        round_start_tick = self._current_round_start_tick(cur_tick)
        max_win = int(max(Q_DECAY_SEC, DEATH_X_DECAY_SEC) * self.tickrate)
        self.last_seen.clear()
        self.last_seen_c4 = None
        self.was_spotted_before_death.clear()
        self.death_ticks.clear()

        start_i = f_idx
        while (
            start_i > 0
            and cur_tick - self.frames[start_i - 1][0] <= max_win
            and self.frames[start_i - 1][0] >= round_start_tick
        ):
            start_i -= 1

        prev_alive: dict[int, int] = {}
        for i in range(start_i, f_idx + 1):
            t, _, p_states = self.frames[i]
            pov_st = next((p for p in p_states if p[0] == self.pov_idx), None)
            if not pov_st:
                continue
            pov_team = pov_st[5]
            teammates = {p[0] for p in p_states if p[5] == pov_team}
            for p in p_states:
                p_id, px, py, _, _, p_team, p_alive, _, _, spot_idxs = p[:10]
                was_alive = prev_alive.get(p_id, p_alive)
                if was_alive == 1 and p_alive == 0:
                    self.death_ticks[p_id] = t
                    if p_team != pov_team:
                        spotted_at_death = any(s in teammates for s in spot_idxs)
                        if not spotted_at_death and self.c4_per_frame and i < len(self.c4_per_frame):
                            c4_f = self.c4_per_frame[i]
                            if c4_f is not None and c4_f[0] == "carried" and c4_f[4] == p_id:
                                spotted_at_death = any(s in teammates for s in c4_f[5])
                        if spotted_at_death:
                            self.was_spotted_before_death.add(p_id)
                        else:
                            self.was_spotted_before_death.discard(p_id)
                elif was_alive == 0 and p_alive == 1:
                    self.death_ticks.pop(p_id, None)
                    self.was_spotted_before_death.discard(p_id)
                prev_alive[p_id] = p_alive

                if p_team == pov_team:
                    continue

                if not p_alive:
                    self.last_seen.pop(p_id, None)
                    continue

                spotted = any(s in teammates for s in spot_idxs)
                if spotted and (cur_tick - t) <= max_win:
                    self.last_seen[p_id] = {"x": px, "y": py, "tick": t, "active": i == f_idx}
                elif p_id in self.last_seen and i == f_idx:
                    self.last_seen[p_id]["active"] = False

        cur_p_states = self.frames[f_idx][2]
        pov_st_now = next((p for p in cur_p_states if p[0] == self.pov_idx), None)
        if pov_st_now is not None and pov_st_now[5] == 3 and self.c4_per_frame:
            c4_win = int(C4_DECAY_SEC * self.tickrate)
            for i in range(f_idx, -1, -1):
                t_i, _, p_states_i = self.frames[i]
                if t_i < round_start_tick or cur_tick - t_i > c4_win:
                    break
                c4_f = self.c4_per_frame[i]
                if c4_f is None:
                    break
                st_i, bx_i, by_i, bz_i, carrier_i, spot_idxs_i = c4_f
                ct_ids = {p[0] for p in p_states_i if p[5] == 3}
                if st_i == "carried" and carrier_i >= 0:
                    cp = next((p for p in p_states_i if p[0] == carrier_i), None)
                    if (
                        cp is not None
                        and cp[6] == 1
                        and cp[5] != 3
                        and (any(s in ct_ids for s in cp[9]) or any(s in ct_ids for s in spot_idxs_i))
                    ):
                        self.last_seen_c4 = {
                            "x": cp[1],
                            "y": cp[2],
                            "z": cp[3],
                            "tick": t_i,
                            "style": "carried_enemy",
                            "carrier_id": carrier_i,
                            "active": (i == f_idx),
                        }
                        break
                elif st_i in ("dropped", "planted") and any(s in ct_ids for s in spot_idxs_i):
                    self.last_seen_c4 = {
                        "x": bx_i,
                        "y": by_i,
                        "z": bz_i,
                        "tick": t_i,
                        "style": "planted" if st_i == "planted" else "dropped_ct",
                        "carrier_id": -1,
                        "active": (i == f_idx),
                    }
                    break

    def _sync_tick_from_gsi(
        self,
        now: float,
        gsi_live: dict,
        pos_seq: int,
        timer_seq: int,
        timer_delta_sec: float,
        timer_wall_dt: float,
        gsi_phase: str = "",
        gsi_phase_ends_in: float = -1.0,
        gsi_phase_fresh: bool = False,
        pos_change_ts: float = 0.0,
        obs_sid: str = "",
    ):
        pos_updated = False
        if pos_seq != self._last_pos_seq:
            self._last_pos_seq = pos_seq
            obs_idx = self.sid_to_idx.get(obs_sid) if obs_sid else self.pov_idx
            matched, match_err, used_others_only = self._match_tick_from_gsi(
                gsi_live,
                gsi_phase,
                gsi_phase_ends_in,
                gsi_phase_fresh,
                exclude_idx=obs_idx,
            )
            if matched is not None:
                anchor_ts = (
                    pos_change_ts
                    if (pos_change_ts > 0.0 and -0.05 <= (now - pos_change_ts) <= 0.25)
                    else now
                )
                new_tick = self._frame_to_tick(matched)
                if used_others_only and match_err < 12.0 and obs_idx == self.pov_idx and obs_sid:
                    self._update_trueview_live_lead(new_tick, gsi_live, obs_sid)
                dt_wall = (anchor_ts - self._pos_match_ts) if self._pos_match_ts > 0.0 else 0.0
                tick_diff = new_tick - self._anchor_tick
                if 0.0 < tick_diff <= 32.0:
                    self._is_playing = True
                    if 0.02 <= dt_wall <= 0.5:
                        est_rate = max(0.15, min(4.0, tick_diff / (self.tickrate * dt_wall)))
                        self._playback_rate = 0.8 * self._playback_rate + 0.2 * est_rate
                elif tick_diff < -16.0 or tick_diff > 64.0:
                    self._is_playing = False
                    pending = self._lock_pending_target_tick
                    is_auto_landing = pending is not None and (pending - 96) <= new_tick <= (pending + 450)
                    if self._pos_match_ts > 0.0 and not is_auto_landing:
                        self._on_manual_seek(int(round(new_tick)), clear_pending=True)
                self.exact_frame = matched
                self._anchor_tick = new_tick
                self._anchor_ts = anchor_ts
                self._pos_match_ts = anchor_ts
                pos_updated = True

        if timer_seq != self._last_timer_seq:
            self._last_timer_seq = timer_seq
            self._timer_alive_ts = now
            if 0.03 <= timer_wall_dt <= 1.0 and timer_delta_sec > 0.0:
                est_rate = max(0.15, min(4.0, timer_delta_sec / timer_wall_dt))
                self._playback_rate = 0.75 * self._playback_rate + 0.25 * est_rate
            if not pos_updated and (now - self._pos_match_ts) >= 0.08:
                max_tick = float(self._frame_ticks[-1]) if self._frame_ticks else self._anchor_tick
                self._anchor_tick = min(max_tick, self._anchor_tick + min(32.0, timer_delta_sec * self.tickrate))
                self._anchor_ts = now
                self._is_playing = True
                self.exact_frame = self._tick_to_frame(self._anchor_tick)

        pause_timeout = max(0.32, 0.22 / max(0.25, self._playback_rate))
        pos_active = (now - self._pos_match_ts) < 0.20
        timer_active = (now - self._timer_alive_ts) < pause_timeout
        if self._is_playing and (pos_active or timer_active):
            max_extrap = (
                max(6.0, 0.16 * self.tickrate * self._playback_rate)
                if pos_active
                else max(10.0, 0.18 * self.tickrate * self._playback_rate)
            )
            self._exact_tick = self._anchor_tick + min(
                max_extrap, max(0.0, now - self._anchor_ts) * self.tickrate * self._playback_rate
            )
            if self._frame_ticks:
                self._exact_tick = min(float(self._frame_ticks[-1]), self._exact_tick)
            if not pos_active:
                self.exact_frame = self._tick_to_frame(self._exact_tick)
        elif pos_updated:
            self._exact_tick = self._anchor_tick
        elif self._is_playing:
            self._anchor_tick = self._exact_tick
            self._is_playing = False

    def _clear_web_overlay_state(self, has_web_clients: bool):
        if has_web_clients and self.web_overlay_server is not None:
            self.web_overlay_server.clear()
        self._web_overlay_last_vmask = 0
        self._web_overlay_next_push_ts = 0.0
        self._radar_web_capture_pending = False
        self._radar_web_captured_rgba = None

    def _update_pov_from_lock_or_obs(self, obs_sid: str):
        if self._lock_enabled and self._lock_target_idx is not None:
            desired_pov = (
                self.sid_to_idx[self._lock_final_spec_sid]
                if (self._lock_final_spec_sid and self._lock_final_spec_sid in self.sid_to_idx)
                else self._lock_target_idx
            )
            if self.pov_idx != desired_pov:
                self.pov_idx = desired_pov
                self._last_frame_floor = -1
                self._reset_trueview_live_state(clear_detected=False)
        elif obs_sid and obs_sid in self.sid_to_idx:
            new_pov = self.sid_to_idx[obs_sid]
            if new_pov != self.pov_idx:
                self.pov_idx = new_pov
                self._last_frame_floor = -1
                self._reset_trueview_live_state(clear_detected=False)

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
            obs_sid = self.sync_state.observed_steamid
            gsi_live = self.sync_state.gsi_live_poses
            pos_seq = self.sync_state.gsi_pos_seq
            pos_change_ts = self.sync_state.gsi_last_change_ts
            timer_seq = self.sync_state.gsi_timer_seq
            timer_delta_sec = self.sync_state.gsi_timer_delta_sec
            timer_wall_dt = self.sync_state.gsi_timer_wall_dt
            gsi_phase = self.sync_state.gsi_phase
            gsi_phase_ends_in = self.sync_state.gsi_phase_ends_in
            gsi_phase_ts = self.sync_state.gsi_phase_ts
            obs_slots = dict(self.sync_state.gsi_observer_slots)
            p_names = dict(self.sync_state.gsi_player_names)
            netcon_ok = self.sync_state.netcon_connected
        gsi_phase_fresh = bool(gsi_ok and gsi_phase_ts > 0.0 and (now - gsi_phase_ts) < 1.5)
        in_menu = gsi_ok and (activity == "menu")
        just_connected = netcon_ok and not self._last_voice_netcon
        just_entered_demo = (gsi_ok and not in_menu) and self._last_voice_in_menu
        self._last_voice_netcon = netcon_ok
        self._last_voice_in_menu = in_menu or not gsi_ok
        self._voice_spectating_player = bool(self._lock_enabled or not gsi_ok or (obs_sid and obs_sid in self.sid_to_idx))

        self._cs2_foreground = bool(cs_rect and cs_rect[4])
        has_web_clients = bool(self.web_overlay_server is not None and self.web_overlay_server.has_clients())

        if not self.calib_mode:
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
            if not should_show_desktop and not should_show_web:
                self._clear_web_overlay_state(has_web_clients)
                if gsi_ok and not in_menu:
                    self._update_pov_from_lock_or_obs(obs_sid)
                    if gsi_live:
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
                            obs_sid,
                        )
                    self._sync_voice_cvars(force=just_connected or just_entered_demo, netcon_ok=netcon_ok, in_menu=in_menu)
                else:
                    self._sync_voice_cvars(netcon_ok=netcon_ok, in_menu=True)
                return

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
                        child.sync_calib_mode(True)
                    elif not child.is_enabled() and child.isVisible():
                        child.hide()

        self._update_pov_from_lock_or_obs(obs_sid)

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
                obs_sid,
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

        tab_held = bool(self._cs2_foreground and not self.calib_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))
        self._refresh_hud_overlays(force=False, now=now, tab_held=tab_held)
        self._poll_skip_cancel_key(cs_rect)
        self._sync_voice_cvars(force=just_connected or just_entered_demo, netcon_ok=netcon_ok, in_menu=in_menu)
        self._update_player_lock(
            now,
            gsi_ok,
            activity,
            obs_sid,
            obs_slots,
            p_names,
            gsi_phase,
            gsi_phase_ends_in,
            gsi_phase_fresh,
        )
        self._update_halftime_skip(now, gsi_ok, activity, obs_slots, p_names)
        if self.calib_mode:
            self.settings_win.refresh_info()
            self.settings_win.refresh_voice_ui()
        if not self.calib_mode and cs_rect:
            self._sync_desktop_child(
                self.flash_overlay,
                bool(self.cfg.get("flash_enabled", True) and self.flash_overlay.active_hits),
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
                self.next_round_overlay,
                bool(self.cfg.get("next_round_enabled", True) and self.next_round_overlay.active_skip is not None),
                cs_rect,
                should_show_desktop,
                click_through=False,
                no_activate=True,
            )
            self._sync_desktop_child(
                self.nade_chat_overlay,
                bool(self.cfg.get("nade_chat_enabled", True) and self.nade_chat_overlay.active_messages),
                cs_rect,
                should_show_desktop,
            )
        if should_show_web:
            ref_rect = cs_rect[:4] if cs_rect else self._ref_rect()
            self._push_web_overlay_frame(now, ref_rect)
        if should_show_web and self.isVisible() and self.cfg.get("radar_enabled", True):
            if self._web_overlay_last_vmask == 0 or now >= (self._web_overlay_next_push_ts - 0.006):
                self._radar_web_capture_pending = True
        else:
            self._radar_web_capture_pending = False
            self._radar_web_captured_rgba = None
        if self.isVisible():
            radar_sig = (
                self.width(),
                self.height(),
                round(rt, 4),
                self.pov_idx,
                self.pov_mode,
                self.calib_mode,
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
            )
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

    def _push_web_overlay_frame(self, now: float, ref_rect: tuple[int, int, int, int]):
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
        tab_hidden = bool(self._cs2_foreground and not self.calib_mode and (user32.GetAsyncKeyState(VK_TAB) & 0x8000))

        layer_specs: list[tuple[int, QWidget, bool, object]] = [
            (
                0,
                self,
                bool(self.cfg.get("radar_enabled", True) and not tab_hidden),
                (
                    self.width(),
                    self.height(),
                    round(rt, 3),
                    self.pov_idx,
                    self.pov_mode,
                    self.calib_mode,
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
                ),
            ),
            (
                1,
                self.keystroke_overlay,
                bool(self.cfg.get("keys_enabled", True) and (self.calib_mode or self.has_keystrokes)),
                (
                    self.keystroke_overlay.width(),
                    self.keystroke_overlay.height(),
                    self.keystroke_overlay.display_mask,
                    self.cfg.get("keys_style"),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("keys_scale"),
                    self.calib_mode,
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
                    int(round(rt)),
                    len(self.strafe_overlay.spans),
                    len(self.strafe_overlay.recent_shots),
                    len(self.strafe_overlay.vel_samples),
                    self.cfg.get("strafe_style"),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("strafe_width"),
                    self.cfg.get("strafe_window_sec"),
                    self.cfg.get("strafe_scale"),
                    self.calib_mode,
                ),
            ),
            (
                3,
                self.flash_overlay,
                bool(self.cfg.get("flash_enabled", True) and (self.calib_mode or bool(self.flash_overlay.active_hits))),
                (
                    self.flash_overlay.width(),
                    self.flash_overlay.height(),
                    _utility_hits_paint_sig(self.flash_overlay.active_hits),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("flash_scale"),
                    self.calib_mode,
                ),
            ),
            (
                4,
                self.voice_overlay,
                bool(self.voice_overlay.is_enabled() and (self.calib_mode or bool(self.voice_overlay.active_speakers))),
                (
                    self.voice_overlay.width(),
                    self.voice_overlay.height(),
                    _voice_speakers_paint_sig(self.voice_overlay.active_speakers),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("voice_scale"),
                    self.calib_mode,
                ),
            ),
            (
                5,
                self.next_round_overlay,
                bool(
                    self.cfg.get("next_round_enabled", True)
                    and (self.calib_mode or self.next_round_overlay.active_skip is not None)
                ),
                (
                    self.next_round_overlay.width(),
                    self.next_round_overlay.height(),
                    _skip_banner_paint_sig(self.next_round_overlay.active_skip),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("next_round_scale"),
                    self.calib_mode,
                ),
            ),
            (
                6,
                self.nade_chat_overlay,
                bool(
                    self.cfg.get("nade_chat_enabled", True)
                    and (self.calib_mode or bool(self.nade_chat_overlay.active_messages))
                ),
                (
                    self.nade_chat_overlay.width(),
                    self.nade_chat_overlay.height(),
                    _nade_chat_paint_sig(self.nade_chat_overlay.active_messages),
                    self.cfg.get("hud_alpha"),
                    self.cfg.get("nade_chat_scale"),
                    self.calib_mode,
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
                if lid == 0 and self._radar_web_captured_rgba is not None and self._radar_web_captured_rgba[:2] == (w, h):
                    rendered = self._radar_web_captured_rgba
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

    def _update_calib_cursor(self, pos: QPointF):
        if not self.calib_mode:
            return
        self.setCursor(Qt.SizeFDiagCursor if self._is_in_resize_zone(pos) else Qt.SizeAllCursor)

    def enterEvent(self, event):
        if self.calib_mode:
            self._update_calib_cursor(event.position())
        super().enterEvent(event)

    def mousePressEvent(self, event):
        if self.calib_mode and event.button() == Qt.LeftButton:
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
        if not self.calib_mode:
            self._clear_drag_state()
            return
        if self.drag_mode is not None and not (event.buttons() & Qt.LeftButton):
            self._clear_drag_state()
            self._update_calib_cursor(event.position())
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
            self._update_calib_cursor(event.position())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            had_drag = self.drag_mode is not None
            self._clear_drag_state()
            if had_drag:
                self._save_cfg_debounced()
        if self.calib_mode:
            self._update_calib_cursor(event.position())

    def focusOutEvent(self, event):
        self._clear_drag_state()
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._clear_drag_state()
        super().hideEvent(event)

    def wheelEvent(self, event):
        if not self.calib_mode:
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

    def _trueview_pov_lead_ticks(self) -> tuple[float, float | None, str]:
        if self._is_preview or not bool(self.cfg.get("trueview_sync", TRUEVIEW_SYNC_DEFAULT)):
            return (0.0, None, "off")
        ping = self._player_pings.get(self.pov_idx)
        if self._tv_live_lead is not None:
            return (self._tv_live_lead, ping, "live")
        if self._tv_detected_on is False:
            return (0.0, ping, "live")
        eff_ping = ping if ping is not None else TRUEVIEW_FALLBACK_PING_MS
        est = max(0.0, min(TRUEVIEW_MAX_LEAD_TICKS, eff_ping * self.tickrate / 1000.0 + TRUEVIEW_INTERP_BASE_TICKS))
        return (est, ping, "est")

    def _interp_player_pose_at(self, tick: float, p_idx: int) -> tuple[float, float, float, float] | None:
        if not self.frames:
            return None
        n = len(self.frames)
        rf = max(0.0, min(float(n - 1), self._tick_to_frame(tick)))
        idx1 = int(rf)
        idx2 = min(n - 1, idx1 + 1)
        u = rf - idx1
        f1 = self.frames[idx1]
        p1 = next((p for p in f1[2] if p[0] == p_idx), None)
        if p1 is None or p1[6] != 1:
            return None
        if idx2 == idx1 or u <= 1e-4:
            return (p1[1], p1[2], p1[3], p1[4])
        p2 = next((p for p in self.frames[idx2][2] if p[0] == p_idx), None)
        if p2 is None or p2[6] != 1 or (p2[1] - p1[1]) ** 2 + (p2[2] - p1[2]) ** 2 > 250.0 * 250.0:
            return (p1[1], p1[2], p1[3], p1[4])
        idx0 = idx1 - 1 if (idx1 > 0 and (f1[0] - self.frames[idx1 - 1][0]) <= 4) else idx1
        idx3 = idx2 + 1 if (idx2 + 1 < n and (self.frames[idx2 + 1][0] - self.frames[idx2][0]) <= 4) else idx2
        p0 = next((p for p in self.frames[idx0][2] if p[0] == p_idx), None) if idx0 != idx1 else None
        if p0 is None or p0[6] != 1 or (p1[1] - p0[1]) ** 2 + (p1[2] - p0[2]) ** 2 > 250.0 * 250.0:
            p0 = p1
        p3 = next((p for p in self.frames[idx3][2] if p[0] == p_idx), None) if idx3 != idx2 else None
        if p3 is None or p3[6] != 1 or (p3[1] - p2[1]) ** 2 + (p3[2] - p2[2]) ** 2 > 250.0 * 250.0:
            p3 = p2
        return (
            catmull_rom(p0[1], p1[1], p2[1], p3[1], u),
            catmull_rom(p0[2], p1[2], p2[2], p3[2], u),
            catmull_rom(p0[3], p1[3], p2[3], p3[3], u),
            catmull_rom_angle(p0[4], p1[4], p2[4], p3[4], u),
        )

    def _get_interp_frame(self):
        if not self.frames:
            return 0.0, []
        rt = self._render_tick()
        n = len(self.frames)
        rf = max(0.0, min(float(n - 1), self._tick_to_frame(rt)))
        idx1 = int(rf)
        idx2 = min(n - 1, idx1 + 1)
        u = rf - idx1
        f1 = self.frames[idx1]
        if idx2 == idx1 or u <= 1e-4:
            out = f1[2]
            copied = False
        else:
            idx0 = idx1 - 1 if (idx1 > 0 and (f1[0] - self.frames[idx1 - 1][0]) <= 4) else idx1
            idx3 = idx2 + 1 if (idx2 + 1 < n and (self.frames[idx2 + 1][0] - self.frames[idx2][0]) <= 4) else idx2
            p2_map = {p[0]: p for p in self.frames[idx2][2]}
            p0_map = {p[0]: p for p in self.frames[idx0][2]} if idx0 != idx1 else None
            p3_map = {p[0]: p for p in self.frames[idx3][2]} if idx3 != idx2 else None
            out = []
            for p1 in f1[2]:
                if p1[6] == 1:
                    p2 = p2_map.get(p1[0])
                    if p2 is not None and p2[6] == 1 and (p2[1] - p1[1]) ** 2 + (p2[2] - p1[2]) ** 2 <= 250.0 * 250.0:
                        p0 = p0_map.get(p1[0]) if p0_map is not None else None
                        if p0 is None or p0[6] != 1 or (p1[1] - p0[1]) ** 2 + (p1[2] - p0[2]) ** 2 > 250.0 * 250.0:
                            p0 = p1
                        p3 = p3_map.get(p1[0]) if p3_map is not None else None
                        if p3 is None or p3[6] != 1 or (p3[1] - p2[1]) ** 2 + (p3[2] - p2[2]) ** 2 > 250.0 * 250.0:
                            p3 = p2
                        row = list(p1)
                        row[1] = catmull_rom(p0[1], p1[1], p2[1], p3[1], u)
                        row[2] = catmull_rom(p0[2], p1[2], p2[2], p3[2], u)
                        row[3] = catmull_rom(p0[3], p1[3], p2[3], p3[3], u)
                        row[4] = catmull_rom_angle(p0[4], p1[4], p2[4], p3[4], u)
                        out.append(row)
                        continue
                out.append(p1)
            copied = True

        tv_lead, _, _ = self._trueview_pov_lead_ticks()
        if tv_lead > 1e-4 and self._frame_ticks:
            pov_rt = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), rt + tv_lead))
            pov_pose = self._interp_player_pose_at(pov_rt, self.pov_idx)
            if pov_pose is not None:
                for i, p in enumerate(out):
                    if p[0] == self.pov_idx:
                        if p[6] == 1 and (pov_pose[0] - p[1]) ** 2 + (pov_pose[1] - p[2]) ** 2 <= 250.0 * 250.0:
                            if not copied:
                                out = list(out)
                            row = list(p)
                            row[1], row[2], row[3], row[4] = pov_pose
                            out[i] = row
                        break
        return rt, out

    def _world_to_map_px(self, x: float, y: float) -> tuple[float, float]:
        pos_x = self.overview["pos_x"]
        pos_y = self.overview["pos_y"]
        scale = self.overview["scale"]
        return (x - pos_x) / scale, (pos_y - y) / scale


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
        if tab_held and not self.calib_mode:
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
                self._radar_web_captured_rgba = (w, h, bytes(rgba.constBits())[: w * h * 4])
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


def _load_map_pixmaps(ov: dict, map_name: str) -> tuple[QPixmap, QPixmap | None, Path]:
    safe_name = _sanitize_map_name(map_name) or "unknown"
    img_path = _resolve_safe_map_asset(ov.get("image"), f"{safe_name}_radar.png")
    pixmap = QPixmap(str(img_path))

    lower_pixmap = None
    lower_path = _resolve_safe_map_asset(ov.get("lower_image"), f"{safe_name}_lower_radar.png")
    if lower_path.exists():
        lp = QPixmap(str(lower_path))
        if not lp.isNull():
            lower_pixmap = lp
    return pixmap, lower_pixmap, img_path


def load_overlay_assets(source: Path | dict):
    data = source if isinstance(source, dict) else json.loads(source.read_text(encoding="utf-8"))
    ov = data["overview"]
    map_name = ov.get("map_name", "de_cache")
    pixmap, lower_pixmap, img_path = _load_map_pixmaps(ov, map_name)
    if pixmap.isNull():
        raise RuntimeError(f"Failed to load radar image: {img_path}")
    return data, pixmap, lower_pixmap


def load_preview_overlay_assets() -> tuple[dict, QPixmap, QPixmap | None]:
    ov: dict | None = None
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
            ov = dict(loaded)
            ov.setdefault("map_name", map_name)
            pixmap = pm
            lower_pixmap = lpm
            break
        except Exception:
            continue

    if ov is None or pixmap is None:
        ov = {
            "map_name": "preview",
            "pos_x": -2560.0,
            "pos_y": 2560.0,
            "scale": 5.0,
            "bombs": {"A": [0.35, 0.35], "B": [0.70, 0.65]},
        }
        pixmap = QPixmap(1024, 1024)
        pixmap.fill(QColor(22, 26, 32))

    pos_x = float(ov.get("pos_x", -2560.0))
    pos_y = float(ov.get("pos_y", 2560.0))
    scale = float(ov.get("scale", 5.0))
    bombs = ov.get("bombs") or {}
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
        "overview": ov,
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
    start_gsi_server(sync_state)
    netcon = NetconWorker(sync_state, auto_cvars=True)
    netcon.start()

    overlay = TruePovOverlay(data, pixmap, lower_pixmap, sync_state, netcon)

    def _log_status():
        with sync_state.lock:
            gsi = sync_state.gsi_connected
            nc = sync_state.netcon_connected
            obs = sync_state.observed_steamid
            rd = sync_state.round_num
        f_cur = int(overlay.exact_frame)
        t_cur = overlay.frames[f_cur][0] if overlay.frames else 0
        state_tup = (gsi, nc, obs, rd)
        if getattr(_log_status, "prev", None) != state_tup:
            _log_status.prev = state_tup
            print(f"[Sync] GSI={gsi} | Netcon={nc} | Round={rd} | Tick={t_cur} | POV={obs or '-'}")

    status_timer = QTimer()
    status_timer.timeout.connect(_log_status)
    status_timer.start(500)

    print(
        f"Overlay ready ({data['overview'].get('map_name')}) | "
        f"{overlay.cfg['key_enemies']}: enemies, {overlay.cfg['key_settings']}: settings"
    )
    sys.exit(app.exec())
