from __future__ import annotations

import bisect
import math
from typing import Literal

from truepov.config import (
    KEY_A,
    KEY_D,
    PLAYER_LOCK_DEATH_DELAY_DEFAULT,
    PLAYER_LOCK_DEATH_LEAD_DEFAULT,
    PLAYER_LOCK_KILL_LEAD_DEFAULT,
    PLAYER_LOCK_ROUND_LEAD_DEFAULT,
    STRAFE_TIME_DEFAULT,
    STRAFE_TIME_MAX,
    STRAFE_TIME_MIN,
    UTILITY_CHAT_FADE_IN_SEC,
    UTILITY_CHAT_FADE_OUT_END_SEC,
    UTILITY_CHAT_HOLD_SEC,
    UTILITY_CHAT_MAX_ROWS,
    VOICE_FADE_SEC,
    VOICE_HOLD_SEC,
    VOICE_MAX_ROWS,
    VOICE_MODES,
    VOICE_PLAYER_RGB,
    VOICE_REACTION_SEC_DEFAULT,
    VOICE_REACTION_SEC_MAX,
    VOICE_REACTION_SEC_MIN,
    _u32_to_i32,
    resolve_player_record,
)
from truepov.models import (
    P_AIR,
    P_ALIVE,
    P_COLOR,
    P_IDX,
    P_MAX_SPEED,
    P_SPEED,
    P_TEAM,
    UtilityChatMessage,
    UtilityHitCard,
    VoiceSpeaker,
    lerp,
)


class HudDataMixin:
    def _player_by_idx(self, p_idx: int) -> dict | None:
        by_idx = getattr(self, "_players_by_idx", None)
        if by_idx is not None:
            return by_idx.get(int(p_idx))
        return next((p for p in self.players if int(p.get("idx", -1)) == int(p_idx)), None)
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
        p0 = next((p for p in self.frames[i0][2] if p[P_IDX] == self.pov_idx), None)
        if p0 is None or p0[P_ALIVE] != 1:
            return (0.0, 250, False)
        s0 = float(p0[P_SPEED]) if len(p0) > P_SPEED else 0.0
        max_spd = int(p0[P_MAX_SPEED]) if len(p0) > P_MAX_SPEED else 250
        is_air = bool(p0[P_AIR]) if len(p0) > P_AIR else False
        if i1 == i0:
            return (s0, max_spd, is_air)
        p1 = next((p for p in self.frames[i1][2] if p[P_IDX] == self.pov_idx), None)
        if p1 is None or p1[P_ALIVE] != 1:
            return (s0, max_spd, is_air)
        s1 = float(p1[P_SPEED]) if len(p1) > P_SPEED else s0
        return (lerp(s0, s1, u), max_spd, is_air)

    def _strafe_window_ticks(self) -> int:
        sec = max(STRAFE_TIME_MIN, min(STRAFE_TIME_MAX, float(self.cfg.get("strafe_window_sec", STRAFE_TIME_DEFAULT))))
        return max(16, int(round(sec * self.tickrate)))

    def _get_recent_shots(self, p_idx: int, cur_tick: int) -> list[tuple[float, int, int, int, int, int]]:
        if p_idx < 0 or p_idx >= len(self.shots) or p_idx >= len(self._shot_ticks):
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
                    pst = next((p for p in self.frames[idx_f][2] if p[P_IDX] == p_idx), None)
                    if pst is not None and pst[P_ALIVE] == 1:
                        death_spd = float(pst[P_SPEED]) if len(pst) > P_SPEED else 0.0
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
            pst = next((p for p in p_states if p[P_IDX] == p_idx), None)
            if pst is None:
                continue
            u = max(0.0, min(1.0, (ft - tl_start) / float(win_ticks)))
            is_alive = bool(pst[P_ALIVE] == 1)
            spd = float(pst[P_SPEED]) if (is_alive and len(pst) > P_SPEED) else 0.0
            max_spd = int(pst[P_MAX_SPEED]) if len(pst) > P_MAX_SPEED else 250
            is_air = bool(pst[P_AIR]) if (is_alive and len(pst) > P_AIR) else False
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
    ) -> UtilityHitCard | None:
        tr = max(1.0, self.tickrate)
        events: list[tuple[int, int, float]] = []
        if 0 <= p_idx < len(self.flash_hits) and p_idx < len(self._flash_hit_ticks) and self.flash_hits[p_idx]:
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
        elif 0 <= p_idx < len(self.flashes) and p_idx < len(self._flash_ticks) and self.flashes[p_idx]:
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
        if p_idx < 0 or p_idx >= len(hits_by_player) or p_idx >= len(ticks_by_player):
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
            pov_st = next((p for p in self.frames[fi][2] if p[P_IDX] == self.pov_idx), None)
            pov_alive = bool(pov_st and pov_st[P_ALIVE] == 1)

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

    def _get_player_frame_meta(self, tick: float | None = None) -> dict[int, tuple[int, bool, str]]:
        if not self.frames:
            return {}
        if tick is not None:
            fi = max(0, min(len(self.frames) - 1, int(self._tick_to_frame(tick))))
        else:
            fi = max(0, min(len(self.frames) - 1, int(self.exact_frame)))
        return {int(p[P_IDX]): (int(p[P_TEAM]), bool(p[P_ALIVE]), str(p[P_COLOR])) for p in self.frames[fi][2]}

    def _pov_team_pidxs(self, meta: dict[int, tuple[int, bool, str]] | None = None) -> tuple[int, set[int]]:
        if meta is None:
            meta = self._get_player_frame_meta()
        if self.pov_idx in meta:
            pov_team = meta[self.pov_idx][0]
            team_pidxs = {pid for pid, (tm, _, _) in meta.items() if tm == pov_team}
        else:
            pov_pl = self._player_by_idx(self.pov_idx)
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

    def _get_active_utility_chat(
        self, cur_tick: int, cur_tick_f: float | None = None
    ) -> list[UtilityChatMessage]:
        if not self.nade_throws or not self.frames:
            return []
        meta = self._get_player_frame_meta(float(cur_tick))
        pov_team, _ = self._pov_team_pidxs(meta)
        if pov_team not in (2, 3):
            return []
        rate = max(1.0, self.tickrate)
        tick_f = float(cur_tick) if cur_tick_f is None else cur_tick_f
        max_age_ticks = int(math.ceil(UTILITY_CHAT_FADE_OUT_END_SEC * rate))
        lo = bisect.bisect_left(self._nade_throw_ticks, cur_tick - max_age_ticks)
        hi = bisect.bisect_right(self._nade_throw_ticks, cur_tick)
        active: list[UtilityChatMessage] = []
        for ev in self.nade_throws[lo:hi]:
            ev_tick, p_idx, nade_code, ev_team = int(ev[0]), int(ev[1]), str(ev[2]), int(ev[3])
            if ev_team != pov_team:
                continue
            age_sec = (tick_f - float(ev_tick)) / rate
            if age_sec < 0.0 or age_sec > UTILITY_CHAT_FADE_OUT_END_SEC:
                continue
            if age_sec < UTILITY_CHAT_FADE_IN_SEC:
                alpha = max(0.0, age_sec / UTILITY_CHAT_FADE_IN_SEC)
            elif age_sec <= UTILITY_CHAT_HOLD_SEC:
                alpha = 1.0
            else:
                alpha = max(
                    0.0,
                    1.0 - (age_sec - UTILITY_CHAT_HOLD_SEC) / max(0.01, UTILITY_CHAT_FADE_OUT_END_SEC - UTILITY_CHAT_HOLD_SEC),
                )
            if alpha <= 0.01:
                continue
            name = self._player_names.get(p_idx, "Player")
            p_color = meta[p_idx][2] if p_idx in meta else "gray"
            dot_rgb = VOICE_PLAYER_RGB.get(p_color, VOICE_PLAYER_RGB["gray"])
            place = self._get_place_at(p_idx, ev_tick)
            active.append(UtilityChatMessage(ev_team, dot_rgb, name, nade_code, alpha, place))
        return active[-UTILITY_CHAT_MAX_ROWS:]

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

    def _apply_voice_change(self, sync_edit: bool = False):
        self._sync_voice_cvars(force=True, in_menu=self._last_voice_in_menu)
        if sync_edit:
            self.voice_overlay.sync_edit_mode(self.edit_mode)
        self._refresh_hud_overlays()
        self.update()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_voice_ui()

    def set_voice_mode(self, mode: str, *, save: bool = True):
        if mode not in VOICE_MODES:
            return
        self.cfg["voice_mode"] = mode
        if mode in ("team", "all"):
            self._voice_solo.clear()
        if save:
            self._save_cfg()
        self._apply_voice_change(sync_edit=True)

    def set_voice_hud_enabled(self, enabled: bool, *, save: bool = True):
        self.cfg["voice_hud_enabled"] = bool(enabled)
        if save:
            self._save_cfg()
        self.voice_overlay.sync_edit_mode(self.edit_mode)
        self._refresh_hud_overlays()
        if hasattr(self, "settings_win"):
            self.settings_win.refresh_voice_ui()

    def set_voice_enemy_reaction(self, enabled: bool, *, save: bool = True):
        self.cfg["voice_enemy_reaction"] = bool(enabled)
        if save:
            self._save_cfg()
        self._apply_voice_change()
        if self.edit_mode:
            self.voice_overlay.update()

    def set_voice_enemy_reaction_sec(self, sec: int, *, save: bool = True):
        clamped = max(VOICE_REACTION_SEC_MIN, min(VOICE_REACTION_SEC_MAX, int(sec)))
        self.cfg["voice_enemy_reaction_sec"] = clamped
        if save:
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
        sync_edit = False
        if p_idx in self._voice_solo:
            self._voice_solo.discard(p_idx)
        else:
            self._voice_solo.add(p_idx)
            self._voice_muted.discard(p_idx)
            if str(self.cfg.get("voice_mode", "team")) == "off":
                self.cfg["voice_mode"] = "team"
                self._save_cfg()
                sync_edit = True
        self._apply_voice_change(sync_edit=sync_edit)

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
        snap = self.sync_state.snapshot()
        cmd = self._build_spec_cmd_for(
            str(pl.get("steamid", "")),
            str(pl.get("name", "")),
            snap.gsi_observer_slots,
            snap.gsi_player_names,
            0,
        )
        if not cmd:
            return (None, "disconnected")
        was_locked = bool(self._lock_enabled)
        full_cmd = f"spec_lock_to_accountid 0; {cmd}" if was_locked else cmd
        if not self.netcon.send_cmd(full_cmd):
            return (None, "disconnected")
        if was_locked:
            self.set_player_lock(False)
            if hasattr(self, "settings_win"):
                self.settings_win.refresh_state()
        self._set_pov_idx(int(pl["idx"]), sync_voice=True)
        self._refresh_hud_overlays(force=True)
        self.update()
        return (pl, "")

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
        sync_edit = False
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
                sync_edit = True
        elif solo is False:
            self._voice_solo.discard(p_idx)
        self._apply_voice_change(sync_edit=sync_edit)
        return pl

    def get_status_snapshot(self) -> dict:
        round_info = self.current_round_info()
        kill_info = self.current_locked_kill_info()
        death_info = self.current_locked_death_info()
        pov_pl = self._player_by_idx(self.pov_idx)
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
        skip_info = self._get_active_skip_state()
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
                "edit_mode": bool(self.edit_mode),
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
                "kill_lead": int(self.cfg.get("player_lock_kill_lead", PLAYER_LOCK_KILL_LEAD_DEFAULT)),
                "death_lead": int(self.cfg.get("player_lock_death_lead", PLAYER_LOCK_DEATH_LEAD_DEFAULT)),
                "save_skip": bool(self._lock_save_skip),
                "enemy_save_skip": bool(self._lock_enemy_save_skip),
                "halftime_skip": bool(self._halftime_skip),
                "kill_current": kill_info[0] if kill_info else None,
                "kill_total": kill_info[1] if kill_info else 0,
                "death_current": death_info[0] if death_info else None,
                "death_total": death_info[1] if death_info else 0,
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
