from __future__ import annotations

import bisect
import math
import time
from typing import Literal, assert_never

from truepov.config import (
    DEATH_SKIP_FADE_IN_SEC,
    HALFTIME_MIN_GAP_SEC,
    HALFTIME_MIN_REMAINING_SEC,
    HALFTIME_MIN_SWAP_GAP_SEC,
    HALFTIME_SCOREBOARD_OFFSET_SEC,
    HALFTIME_SKIP_COUNTDOWN_SEC,
    HALFTIME_SKIP_DEFAULT,
    HALFTIME_SKIP_FADE_IN_SEC,
    HALFTIME_SKIP_GRACE_SEC,
    PLAYER_LOCK_DEATH_DELAY_DEFAULT,
    PLAYER_LOCK_DEATH_DELAY_MAX,
    PLAYER_LOCK_DEATH_DELAY_MIN,
    PLAYER_LOCK_DEATH_LEAD_DEFAULT,
    PLAYER_LOCK_DEATH_LEAD_MAX,
    PLAYER_LOCK_DEATH_LEAD_MIN,
    PLAYER_LOCK_ENEMY_SAVE_SKIP_DEFAULT,
    PLAYER_LOCK_KILL_LEAD_DEFAULT,
    PLAYER_LOCK_KILL_LEAD_MAX,
    PLAYER_LOCK_KILL_LEAD_MIN,
    PLAYER_LOCK_ROUND_LEAD_AUTO,
    PLAYER_LOCK_ROUND_LEAD_DEFAULT,
    PLAYER_LOCK_ROUND_LEAD_FALLBACK_SEC,
    PLAYER_LOCK_ROUND_LEAD_MAX,
    PLAYER_LOCK_ROUND_LEAD_VOICE_PRE_SEC,
    PLAYER_LOCK_SAVE_SKIP_DEFAULT,
    SAVE_SKIP_COUNTDOWN_SEC,
    SAVE_SKIP_FADE_IN_SEC,
    SAVE_SKIP_GRACE_SEC,
    SAVE_SKIP_LABELS,
    SAVE_SKIP_MIN_END_SEC,
    VK_F7,
    VK_F8,
    _normalize_round_lead,
    _steamid64_to_accountid,
    parse_hotkey,
)
from truepov.models import (
    DeathSkip,
    FinalRoundPause,
    HalftimeSkip,
    LockRoundEntry,
    SaveSegment,
    SaveSkip,
)
from truepov.netcon import (
    build_spec_cmd_for,
    build_spec_commands,
    sanitize_spec_name,
)


class PlayerLockMixin:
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
    def _lock_kill_lead(self) -> float:
        try:
            raw = int(round(float(self.cfg.get("player_lock_kill_lead", PLAYER_LOCK_KILL_LEAD_DEFAULT))))
        except (TypeError, ValueError):
            raw = PLAYER_LOCK_KILL_LEAD_DEFAULT
        return float(max(PLAYER_LOCK_KILL_LEAD_MIN, min(PLAYER_LOCK_KILL_LEAD_MAX, raw)))

    @_lock_kill_lead.setter
    def _lock_kill_lead(self, value: int | float) -> None:
        try:
            f = float(value)
            if not math.isfinite(f):
                return
        except (TypeError, ValueError):
            return
        self.cfg["player_lock_kill_lead"] = max(
            PLAYER_LOCK_KILL_LEAD_MIN,
            min(PLAYER_LOCK_KILL_LEAD_MAX, int(round(f))),
        )

    @property
    def _lock_death_lead(self) -> float:
        try:
            raw = int(round(float(self.cfg.get("player_lock_death_lead", PLAYER_LOCK_DEATH_LEAD_DEFAULT))))
        except (TypeError, ValueError):
            raw = PLAYER_LOCK_DEATH_LEAD_DEFAULT
        return float(max(PLAYER_LOCK_DEATH_LEAD_MIN, min(PLAYER_LOCK_DEATH_LEAD_MAX, raw)))

    @_lock_death_lead.setter
    def _lock_death_lead(self, value: int | float) -> None:
        try:
            f = float(value)
            if not math.isfinite(f):
                return
        except (TypeError, ValueError):
            return
        self.cfg["player_lock_death_lead"] = max(
            PLAYER_LOCK_DEATH_LEAD_MIN,
            min(PLAYER_LOCK_DEATH_LEAD_MAX, int(round(f))),
        )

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

        raw_deaths = getattr(self, "_player_death_ticks", ())
        if 0 <= t_idx < len(raw_deaths) and raw_deaths[t_idx]:
            if self.rounds:
                min_t = int(self.rounds[0]["start_tick"]) - 320
                lock_deaths = [int(tk) for tk in raw_deaths[t_idx] if int(tk) >= min_t]
            else:
                lock_deaths = [int(tk) for tk in raw_deaths[t_idx]]
        else:
            lock_deaths = [int(lr.death_tick) for lr in lock_rounds if lr.death_tick is not None]

        return (lock_rounds, lock_kills, lock_deaths, lock_save_segments, final_info)

    def _build_all_lock_schedules(self):
        self._lock_schedules = {}
        for p in self.players:
            p_idx = int(p["idx"])
            self._lock_schedules[p_idx] = self._build_player_lock_schedule(p_idx)

    def _rebuild_lock_schedule(self):
        self._lock_rounds = []
        self._lock_kills = []
        self._lock_deaths = []
        self._lock_save_segments = {}
        self._lock_cancelled_save_skips = set()
        self._lock_cancelled_death_skips = set()
        self._skip_cancel_active_id = None
        self._skip_cancel_prev_down.clear()
        self._lock_last_kill_idx = None
        self._lock_last_death_idx = None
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
        rounds, kills, deaths, save_segs, final_info = sched
        self._lock_rounds = list(rounds)
        self._lock_kills = list(kills)
        self._lock_deaths = list(deaths)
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
        observer_slots: dict[str, int] | None = None,
        p_names: dict[str, str] | None = None,
    ) -> bool:
        if now is None:
            now = time.monotonic()
        tick_i = max(1, int(target_tick))
        cmds = [f"demo_gototick {tick_i}", "demo_resume"]
        if self._lock_enabled and self._lock_target_idx is not None:
            if observer_slots is None or p_names is None:
                with self.sync_state.lock:
                    if observer_slots is None:
                        observer_slots = dict(self.sync_state.gsi_observer_slots)
                    if p_names is None:
                        p_names = dict(self.sync_state.gsi_player_names)
            cmds.extend(
                self._build_spec_commands(
                    self._lock_target_sid,
                    self._lock_target_name,
                    observer_slots,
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

    def locked_death_count(self) -> int:
        return len(self._lock_deaths) if (self._lock_enabled and self._lock_target_idx is not None) else 0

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

    def _round_index_at_tick(self, base_tick: int) -> int:
        n_rounds = len(self.rounds)
        if n_rounds == 0:
            return -1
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
        return cur_ri

    def current_round_info(self) -> tuple[int, int] | None:
        if not self.rounds:
            return None
        cur_ri = self._round_index_at_tick(self._effective_display_tick())
        return (cur_ri + 1, len(self.rounds))

    def current_locked_kill_info(self) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None:
            return None
        kills = self._lock_kills
        total = len(kills)
        if total == 0:
            return (0, 0)
        now = time.monotonic()
        base_tick = self._effective_display_tick(now)
        lead_ticks = int(round(self._lock_kill_lead * self.tickrate))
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

    def current_locked_death_info(self) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None:
            return None
        deaths = self._lock_deaths
        total = len(deaths)
        if total == 0:
            return (0, 0)
        now = time.monotonic()
        base_tick = self._effective_display_tick(now)
        lead_ticks = int(round(self._lock_death_lead * self.tickrate))
        di = self._lock_last_death_idx
        di_in_lead = (
            di is not None
            and 0 <= di < total
            and base_tick < deaths[di]
            and (
                (self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until)
                or (deaths[di] - lead_ticks - 96 <= base_tick)
            )
        )
        if di_in_lead:
            return (di + 1, total)
        return (bisect.bisect_right(deaths, base_tick), total)

    def jump_locked_round(self, delta: int) -> tuple[int, int] | None:
        if not self.rounds:
            self._last_jump_status = "no_rounds"
            return None
        if delta == 0:
            self._last_jump_status = "ok"
            return None
        n_rounds = len(self.rounds)
        now = time.monotonic()
        base_tick = self._effective_display_tick(now)
        cur_ri = self._round_index_at_tick(base_tick)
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
        self._lock_last_death_idx = None
        self._on_manual_seek(target_tick)
        return (target_ri + 1, n_rounds)

    def _jump_to_locked_kill_index(self, target_ki: int, now: float) -> tuple[int, int] | None:
        kills = self._lock_kills
        lead_ticks = int(round(self._lock_kill_lead * self.tickrate))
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
        self._lock_last_death_idx = None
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
        lead_ticks = int(round(self._lock_kill_lead * self.tickrate))
        cur_tick = self._effective_display_tick(now)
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

    def _jump_to_locked_death_index(self, target_di: int, now: float) -> tuple[int, int] | None:
        deaths = self._lock_deaths
        lead_ticks = int(round(self._lock_death_lead * self.tickrate))
        d_tick = deaths[target_di]
        target_tick = max(1, d_tick - lead_ticks)
        for ri, r in enumerate(self.rounds):
            nrs = self._round_next_starts[ri] if ri < len(self._round_next_starts) else None
            upper = max(int(r["end_tick"]) + 192, nrs - 1) if nrs is not None else int(r["end_tick"]) + 192
            if int(r["start_tick"]) - 320 <= d_tick <= upper:
                if ri > 0:
                    target_tick = max(target_tick, int(self.rounds[ri - 1]["end_tick"]) + 32)
                break
        if not self._jump_locked_to(target_tick, now):
            return None
        self._lock_last_death_idx = target_di
        self._lock_last_kill_idx = None
        self._on_manual_seek(target_tick)
        return (target_di + 1, len(deaths))

    def jump_to_locked_death(self, death_num_1based: int) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None or not self._lock_deaths:
            self._last_jump_status = "no_death"
            return None
        target_di = max(0, min(len(self._lock_deaths) - 1, int(death_num_1based) - 1))
        return self._jump_to_locked_death_index(target_di, time.monotonic())

    def jump_locked_death(self, delta: int) -> tuple[int, int] | None:
        if not self._lock_enabled or self._lock_target_idx is None or not self._lock_deaths:
            self._last_jump_status = "no_death"
            return None
        if delta == 0:
            self._last_jump_status = "ok"
            return None
        now = time.monotonic()
        deaths = self._lock_deaths
        lead_ticks = int(round(self._lock_death_lead * self.tickrate))
        cur_tick = self._effective_display_tick(now)
        di = self._lock_last_death_idx
        di_active = (
            di is not None
            and 0 <= di < len(deaths)
            and (
                (self._lock_pending_target_tick is not None and now < self._lock_jump_cooldown_until)
                or (deaths[di] - lead_ticks - 96 <= cur_tick <= deaths[di] + 64)
            )
        )
        if di_active:
            target_di = di + delta
            if target_di < 0 or target_di >= len(deaths):
                self._last_jump_status = "no_death"
                return None
        elif delta > 0:
            pos = bisect.bisect_right(deaths, cur_tick + 32) + (delta - 1)
            if pos >= len(deaths):
                self._last_jump_status = "no_death"
                return None
            target_di = pos
        else:
            pos = bisect.bisect_left(deaths, cur_tick - 32) + delta
            if pos < 0:
                self._last_jump_status = "no_death"
                return None
            target_di = pos

        return self._jump_to_locked_death_index(target_di, now)

    def set_player_lock(
        self,
        enabled: bool,
        target_sid: str = "",
        death_delay_sec: float | None = None,
        round_lead: str | int | float | None = None,
        save_skip: bool | None = None,
        enemy_save_skip: bool | None = None,
        halftime_skip: bool | None = None,
        kill_lead: int | float | None = None,
        death_lead: int | float | None = None,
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
        if kill_lead is not None:
            self._lock_kill_lead = kill_lead
        if death_lead is not None:
            self._lock_death_lead = death_lead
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
            elif prev_enabled:
                self.netcon.send_cmd("spec_lock_to_accountid 0")
        elif self._lock_enabled and self._lock_target_idx is not None:
            self._refresh_hud_overlays(force=True)
            self.update()

    def _build_spec_cmd_for(
        self,
        target_sid: str,
        target_name: str,
        observer_slots: dict[str, int],
        p_names: dict[str, str],
        attempt: int,
    ) -> str:
        return build_spec_cmd_for(target_sid, target_name, observer_slots, p_names, attempt)

    def _build_spec_commands(
        self,
        target_sid: str,
        target_name: str,
        observer_slots: dict[str, int],
        p_names: dict[str, str],
        attempt: int = 0,
        *,
        lock_accid: int | None = None,
        force_lock_zero: bool = False,
    ) -> list[str]:
        return build_spec_commands(
            target_sid,
            target_name,
            observer_slots,
            p_names,
            attempt,
            lock_accid=lock_accid,
            force_lock_zero=force_lock_zero,
        )

    def _build_spec_player_cmd(self, observer_slots: dict[str, int], p_names: dict[str, str], attempt: int) -> str:
        return self._build_spec_cmd_for(self._lock_target_sid, self._lock_target_name, observer_slots, p_names, attempt)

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
        observed_sid: str,
        observer_slots: dict[str, int],
        p_names: dict[str, str],
        only_if_enemy: bool = False,
    ):
        picked = self._pick_alive_teammate(fi, pov_team, priority_sids, self._lock_final_spec_sid)
        if picked is None:
            self._lock_final_spec_sid = ""
            return
        if only_if_enemy and not self._is_enemy_sid(observed_sid, fi, pov_team):
            self._lock_final_spec_sid = ""
            return
        tm_sid, tm_accid, tm_name = picked
        self._lock_final_spec_sid = tm_sid
        if observed_sid != tm_sid:
            if now - self._lock_last_enforce_ts >= 0.15:
                cmds = self._build_spec_commands(
                    tm_sid,
                    tm_name,
                    observer_slots,
                    p_names,
                    attempt=self._lock_final_spec_attempt,
                    lock_accid=tm_accid,
                    force_lock_zero=True,
                )
                if self.netcon.send_cmd("; ".join(cmds)):
                    self._lock_last_enforce_ts = now
                    self._lock_last_mode_ts = now
                    self._lock_final_spec_attempt += 1
        else:
            self._lock_final_spec_attempt = 0
            if now - self._lock_last_mode_ts >= 0.25:
                if self.netcon.send_cmd("spec_mode 2"):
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

    def _get_active_skip_state(self):
        active = getattr(self, "_active_skip", None)
        if active is not None:
            return active
        if hasattr(self, "skip_banner_overlay"):
            return self.skip_banner_overlay.active_skip
        return None

    def _clear_skip_banner(self):
        self._active_skip = None
        if hasattr(self, "skip_banner_overlay"):
            self.skip_banner_overlay.active_skip = None
            if not self.edit_mode and self.skip_banner_overlay.isVisible():
                self.skip_banner_overlay.hide()
        self._hud_paint_sigs.pop("skip_banner_enabled", None)

    def _on_manual_seek(self, new_tick: int, *, clear_pending: bool = False):
        if clear_pending:
            self._lock_pending_target_tick = None
            self._lock_last_kill_idx = None
            self._lock_last_death_idx = None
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
        observer_slots: dict[str, int],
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
        if not self._jump_locked_to(target_tick, now, observer_slots, p_names):
            return False
        if is_retry:
            self._lock_auto_jump_retries += 1
        else:
            self._lock_auto_jumped_target = target_tick
            self._lock_auto_jump_retries = 0
        self._lock_auto_jumped_ts = now
        self._lock_last_kill_idx = None
        self._lock_last_death_idx = None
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
        observed_sid: str,
        observer_slots: dict[str, int],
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

        if target_alive_now and not self.edit_mode:
            self._lock_final_spec_sid = ""
            if observed_sid != self._lock_target_sid:
                if now - self._lock_last_enforce_ts >= 0.12:
                    cmds = self._build_spec_commands(
                        self._lock_target_sid,
                        self._lock_target_name,
                        observer_slots,
                        p_names,
                        attempt=self._lock_spec_attempt,
                        lock_accid=self._lock_target_accid if self._lock_spec_attempt == 0 else None,
                    )
                    if self.netcon.send_cmd("; ".join(cmds)):
                        self._lock_last_enforce_ts = now
                        self._lock_last_mode_ts = now
                        self._lock_spec_attempt += 1
            else:
                self._lock_spec_attempt = 0
                if now - self._lock_last_mode_ts >= 0.25:
                    if self.netcon.send_cmd("spec_mode 2"):
                        self._lock_last_mode_ts = now

        if not self._is_playing or self.edit_mode or not self._lock_rounds:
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
                    elif not in_next_freeze_lead and (next_entry - cur_tick) > 128:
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
                            observed_sid,
                            observer_slots,
                            p_names,
                            only_if_enemy=only_if_enemy,
                        )

                    elapsed_sec = (self._exact_tick - float(fin["death_tick"])) / max(1.0, self.tickrate)
                    if fin["won"]:
                        _enforce_final(only_if_enemy=(elapsed_sec < 2.5))
                    elif self._lock_final_paused:
                        # Demo resumed playing after automatic match-end pause
                        self._lock_final_paused = False
                        self._lock_final_pause_cancelled = True
                        _enforce_final(only_if_enemy=False)
                    elif not self._lock_final_pause_cancelled:
                        delay_ticks = int(round(self._lock_death_delay * self.tickrate))
                        _enforce_final(only_if_enemy=True)
                        if cur_tick >= fin["death_tick"] + delay_ticks:
                            if self.netcon.send_cmd("demo_pause"):
                                self._lock_final_paused = True
                                self._clear_skip_banner()
                    else:
                        _enforce_final(only_if_enemy=False)

        if jump_target is not None:
            in_lead = jump_target_ri is not None and _in_freeze_lead(jump_target_ri, 2.0)
            self._trigger_auto_jump(jump_target, now, observer_slots, p_names, in_freeze_lead=in_lead)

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
        info = self._get_active_skip_state() or self._get_active_halftime_skip()
        if not isinstance(info, HalftimeSkip):
            return
        self._cancelled_halftime_skips.add(int(info.cancel_key[0]))
        self._clear_skip_banner()

    def _update_halftime_skip(
        self,
        now: float,
        gsi_ok: bool,
        activity: str,
        observer_slots: dict[str, int],
        p_names: dict[str, str],
    ):
        if (
            not self._halftime_skip
            or not self._halftime_segments
            or not gsi_ok
            or activity == "menu"
            or not self._is_playing
            or self.edit_mode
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
            self._trigger_auto_jump(dest_t, now, observer_slots, p_names)
            return

    def cancel_save_skip_now(self):
        info = self._get_active_skip_state() or self._get_active_save_skip()
        if not isinstance(info, SaveSkip):
            return
        self._lock_cancelled_save_skips.add(info.cancel_key)
        self._clear_skip_banner()

    def cancel_death_skip_now(self):
        info = self._get_active_skip_state() or self._get_active_death_skip()
        if not isinstance(info, DeathSkip):
            return
        self._lock_cancelled_death_skips.add(info.cancel_key)
        self._death_skip_shown_key = None
        self._clear_skip_banner()

    def cancel_active_skip(self) -> str | None:
        info = self._get_active_skip_state()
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

    def skip_death_wait_now(self) -> bool:
        info = self._get_active_skip_state() or self._get_active_death_skip()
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
                self._lock_last_death_idx = None
                self._clear_skip_banner()
                return True
            case _:
                assert_never(info)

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
        self._lock_last_death_idx = None
        self._on_manual_seek(target_tick)
        return (target_ri + 1, n_rounds)
