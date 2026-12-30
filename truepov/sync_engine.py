from __future__ import annotations

import bisect
import math
import time

from truepov.config import (
    C4_DECAY_SEC,
    DEATH_X_DECAY_SEC,
    Q_DECAY_SEC,
    SYNC_OFFSET_TICKS_DEFAULT,
    TRUEVIEW_FALLBACK_PING_MS,
    TRUEVIEW_INTERP_BASE_TICKS,
    TRUEVIEW_LIVE_MAX_ERR,
    TRUEVIEW_LIVE_MIN_SPAN,
    TRUEVIEW_LIVE_SNAP_DELTA,
    TRUEVIEW_LIVE_SNAP_SAMPLES,
    TRUEVIEW_LIVE_SNAP_SPREAD,
    TRUEVIEW_LIVE_ZERO_SNAP,
    TRUEVIEW_MAX_LEAD_TICKS,
    TRUEVIEW_SYNC_DEFAULT,
)
from truepov.models import (
    P_ALIVE,
    P_HAS_C4,
    P_IDX,
    P_SPOTTED,
    P_TEAM,
    P_X,
    P_Y,
    P_YAW,
    P_Z,
    catmull_rom,
    catmull_rom_angle,
    lerp,
    lerp_angle,
)

_TELEPORT_DIST_SQ = 250.0 * 250.0


def _interp_catmull_pose(p0, p1, p2, p3, u: float) -> tuple[float, float, float, float]:
    if p0 is None or p0[P_ALIVE] != 1 or (p1[P_X] - p0[P_X]) ** 2 + (p1[P_Y] - p0[P_Y]) ** 2 > _TELEPORT_DIST_SQ:
        p0 = p1
    if p3 is None or p3[P_ALIVE] != 1 or (p3[P_X] - p2[P_X]) ** 2 + (p3[P_Y] - p2[P_Y]) ** 2 > _TELEPORT_DIST_SQ:
        p3 = p2
    return (
        catmull_rom(p0[P_X], p1[P_X], p2[P_X], p3[P_X], u),
        catmull_rom(p0[P_Y], p1[P_Y], p2[P_Y], p3[P_Y], u),
        catmull_rom(p0[P_Z], p1[P_Z], p2[P_Z], p3[P_Z], u),
        catmull_rom_angle(p0[P_YAW], p1[P_YAW], p2[P_YAW], p3[P_YAW], u),
    )


class SyncEngineMixin:
    def _build_c4_timeline(self, c4_timeline: list | None = None):
        self.c4_per_frame: list[tuple[str, float, float, float, int, tuple[int, ...]] | None] = [None] * len(self.frames)
        if c4_timeline:
            ordered = sorted(c4_timeline, key=lambda ev: int(ev[0]))
            c4_ticks = [int(ev[0]) for ev in ordered]
            c4_round_floors: list[int] = []
            for ri, r in enumerate(self.rounds[:-1]):
                next_r = self.rounds[ri + 1]
                raw_nfe = next_r.get("freeze_end_tick")
                next_fe = int(raw_nfe) if (raw_nfe is not None and not isinstance(raw_nfe, bool)) else (int(next_r["start_tick"]) + 192)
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
                    cp = next((p for p in p_states if p[P_IDX] == c_idx and p[P_ALIVE] == 1), None)
                    if cp is not None:
                        bx, by, bz = cp[P_X], cp[P_Y], cp[P_Z]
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
            rid = self.rounds[r_idx].get("id", r_idx) if (r_idx < n_rounds and self.rounds[r_idx]["start_tick"] <= t) else -1
            if rid != prev_round_id and rid != -1:
                if prev_round_start == 0:
                    last_xyz = None
                    last_state = "none"
                    last_carrier = -1
                prev_round_id = rid

            carrier = next((p for p in p_states if p[P_HAS_C4] == 1 and p[P_ALIVE] == 1), None)
            if carrier is not None:
                last_xyz = (carrier[P_X], carrier[P_Y], carrier[P_Z])
                last_state = "carried"
                last_carrier = carrier[P_IDX]
            elif is_planted:
                if last_state != "planted":
                    nearest = min(plant_ticks.keys(), key=lambda pt: abs(pt - t), default=None)
                    if nearest is not None and abs(nearest - t) <= 128:
                        p_idx = self.sid_to_idx.get(plant_ticks[nearest], -1)
                        pl = next((p for p in p_states if p[P_IDX] == p_idx), None)
                        if pl:
                            last_xyz = (pl[P_X], pl[P_Y], pl[P_Z])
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

    def _reset_trueview_live_state(self, *, clear_detected: bool = False):
        self._trueview_live_samples.clear()
        self._trueview_step_buf.clear()
        self._trueview_live_lead = None
        if clear_detected:
            self._trueview_detected_on = None

    def _update_trueview_live_lead(
        self,
        world_tick: float,
        gsi_poses: dict[str, tuple[float, float, float, float]],
        observed_sid: str,
    ):
        pov_pose = gsi_poses.get(observed_sid)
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
                if p[P_IDX] == self.pov_idx and p[P_ALIVE] == 1:
                    px_f, py_f = float(p[P_X]), float(p[P_Y])
                    if math.isfinite(px_f) and math.isfinite(py_f):
                        samples.append((float(fr[0]), px_f, py_f))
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

        if self._trueview_live_lead is not None and abs(sample - self._trueview_live_lead) > TRUEVIEW_LIVE_SNAP_DELTA:
            self._trueview_step_buf.append(sample)
            if len(self._trueview_step_buf) > TRUEVIEW_LIVE_SNAP_SAMPLES:
                del self._trueview_step_buf[:-TRUEVIEW_LIVE_SNAP_SAMPLES]
            if (
                len(self._trueview_step_buf) >= TRUEVIEW_LIVE_SNAP_SAMPLES
                and (max(self._trueview_step_buf) - min(self._trueview_step_buf)) <= TRUEVIEW_LIVE_SNAP_SPREAD
            ):
                self._trueview_live_samples.clear()
                self._trueview_live_samples.extend(self._trueview_step_buf)
                self._trueview_step_buf.clear()
            else:
                return
        else:
            self._trueview_step_buf.clear()
            self._trueview_live_samples.append(sample)

        ordered = sorted(self._trueview_live_samples)
        mid = len(ordered) // 2
        med = ordered[mid] if (len(ordered) % 2 == 1) else (ordered[mid - 1] + ordered[mid]) * 0.5
        if med < TRUEVIEW_LIVE_ZERO_SNAP:
            med = 0.0
        self._trueview_live_lead = med
        self._trueview_detected_on = med > 0.0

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
                if not p[P_ALIVE]:
                    continue
                tgt = targets_map.get(p[P_IDX])
                if tgt is not None:
                    gx, gy, gyaw = tgt
                    err += abs(p[P_X] - gx) + abs(p[P_Y] - gy)
                    if include_yaw:
                        ang_diff = abs(((p[P_YAW] - gyaw + 540.0) % 360.0) - 180.0)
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
                raw_fe = r.get("freeze_end_tick")
                fe = int(raw_fe) if (raw_fe is not None and not isinstance(raw_fe, bool)) else (int(r["start_tick"]) + 192)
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
                p0_map = {p[P_IDX]: p for p in self.frames[i0][2] if p[P_ALIVE]}
                p1_map = {p[P_IDX]: p for p in self.frames[i1][2] if p[P_ALIVE]}
                num = 0.0
                den = 0.0
                pairs = []
                for pid, (gx, gy, gyaw) in targets_map.items():
                    p0 = p0_map.get(pid)
                    p1 = p1_map.get(pid)
                    if p0 is not None and p1 is not None:
                        vx = p1[P_X] - p0[P_X]
                        vy = p1[P_Y] - p0[P_Y]
                        if vx * vx + vy * vy > _TELEPORT_DIST_SQ:
                            continue
                        dx = gx - p0[P_X]
                        dy = gy - p0[P_Y]
                        num += dx * vx + dy * vy
                        den += vx * vx + vy * vy
                        pairs.append((p0, p1, gx, gy, gyaw))
                if den <= 1e-4 or len(pairs) < req_match:
                    continue
                u = max(0.0, min(1.0, num / den))
                err_u = 0.0
                for p0, p1, gx, gy, gyaw in pairs:
                    ix = lerp(p0[P_X], p1[P_X], u)
                    iy = lerp(p0[P_Y], p1[P_Y], u)
                    iyaw = lerp_angle(p0[P_YAW], p1[P_YAW], u)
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
                _, c_err0 = best_in_range(max(0, cur - win(24)), min(n_frames, cur + win(48)), 1, tiebreak=True)
                if gsi_phase_fresh and gsi_phase == "freezetime" and (t_err + 1.0 < c_err0 or c_err0 > 20.0):
                    f_m, e_m = refine_subframe(t_i, t_err)
                    return f_m, e_m, used_others_only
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
            now_scan = time.monotonic()
            if (now_scan - getattr(self, "_last_full_scan_ts", 0.0)) >= 0.75:
                self._last_full_scan_ts = now_scan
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

    def _update_last_seen_and_deaths(self, f_idx: int):
        if not self.frames:
            return
        f_idx = max(0, min(len(self.frames) - 1, int(f_idx)))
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
            pov_st = next((p for p in p_states if p[P_IDX] == self.pov_idx), None)
            if not pov_st:
                continue
            pov_team = pov_st[P_TEAM]
            teammates = {p[P_IDX] for p in p_states if p[P_TEAM] == pov_team}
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
        pov_st_now = next((p for p in cur_p_states if p[P_IDX] == self.pov_idx), None)
        if pov_st_now is not None and pov_st_now[P_TEAM] == 3 and self.c4_per_frame:
            c4_win = int(C4_DECAY_SEC * self.tickrate)
            for i in range(f_idx, -1, -1):
                t_i, _, p_states_i = self.frames[i]
                if t_i < round_start_tick or cur_tick - t_i > c4_win:
                    break
                if i >= len(self.c4_per_frame):
                    continue
                c4_f = self.c4_per_frame[i]
                if c4_f is None:
                    break
                st_i, bx_i, by_i, bz_i, carrier_i, spot_idxs_i = c4_f
                ct_ids = {p[P_IDX] for p in p_states_i if p[P_TEAM] == 3}
                if st_i == "carried" and carrier_i >= 0:
                    cp = next((p for p in p_states_i if p[P_IDX] == carrier_i), None)
                    if (
                        cp is not None
                        and cp[P_ALIVE] == 1
                        and cp[P_TEAM] != 3
                        and (any(s in ct_ids for s in cp[P_SPOTTED]) or any(s in ct_ids for s in spot_idxs_i))
                    ):
                        self.last_seen_c4 = {
                            "x": cp[P_X],
                            "y": cp[P_Y],
                            "z": cp[P_Z],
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
        observed_sid: str = "",
    ):
        pos_updated = False
        if gsi_live and pos_seq != self._last_pos_seq:
            self._last_pos_seq = pos_seq
            observed_idx = self.sid_to_idx.get(observed_sid) if observed_sid else self.pov_idx
            matched, match_err, used_others_only = self._match_tick_from_gsi(
                gsi_live,
                gsi_phase,
                gsi_phase_ends_in,
                gsi_phase_fresh,
                exclude_idx=observed_idx,
            )
            if matched is not None:
                anchor_ts = (
                    pos_change_ts
                    if (pos_change_ts > 0.0 and -0.05 <= (now - pos_change_ts) <= 0.25)
                    else now
                )
                new_tick = self._frame_to_tick(matched)
                if used_others_only and match_err < 12.0 and observed_idx == self.pov_idx and observed_sid:
                    self._update_trueview_live_lead(new_tick, gsi_live, observed_sid)
                dt_wall = (anchor_ts - self._pos_match_ts) if self._pos_match_ts > 0.0 else 0.0
                tick_diff = new_tick - self._anchor_tick
                implied_rate = (tick_diff / (self.tickrate * dt_wall)) if (dt_wall >= 0.015 and self.tickrate > 0.0) else 0.0
                is_fast_forward = 0.0 < tick_diff <= 160.0 and 0.0 < implied_rate <= 12.0
                if 0.0 < tick_diff <= 32.0 or is_fast_forward:
                    self._is_playing = True
                    if 0.02 <= dt_wall <= 0.5 and self.tickrate > 0.0:
                        est_rate = max(0.15, min(10.0, tick_diff / (self.tickrate * dt_wall)))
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
                est_rate = max(0.15, min(10.0, timer_delta_sec / timer_wall_dt))
                self._playback_rate = 0.75 * self._playback_rate + 0.25 * est_rate
            if not pos_updated and timer_delta_sec > 0.0 and (now - self._pos_match_ts) >= 0.08:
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
            self.exact_frame = self._tick_to_frame(self._exact_tick)
        elif pos_updated:
            self._exact_tick = self._anchor_tick
        elif self._is_playing:
            self._anchor_tick = self._exact_tick
            self._is_playing = False

    def _trueview_pov_lead_ticks(self) -> tuple[float, float | None, str]:
        if self._is_preview or not bool(self.cfg.get("trueview_sync", TRUEVIEW_SYNC_DEFAULT)):
            return (0.0, None, "off")
        ping = self._player_pings.get(self.pov_idx)
        if self._trueview_live_lead is not None:
            return (self._trueview_live_lead, ping, "live")
        if self._trueview_detected_on is False:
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
        p1 = next((p for p in f1[2] if p[P_IDX] == p_idx), None)
        if p1 is None or p1[P_ALIVE] != 1:
            return None
        if idx2 == idx1 or u <= 1e-4 or (self.frames[idx2][0] - f1[0]) > 8:
            return (p1[P_X], p1[P_Y], p1[P_Z], p1[P_YAW])
        p2 = next((p for p in self.frames[idx2][2] if p[P_IDX] == p_idx), None)
        if p2 is None or p2[P_ALIVE] != 1 or (p2[P_X] - p1[P_X]) ** 2 + (p2[P_Y] - p1[P_Y]) ** 2 > _TELEPORT_DIST_SQ:
            return (p1[P_X], p1[P_Y], p1[P_Z], p1[P_YAW])
        idx0 = idx1 - 1 if (idx1 > 0 and (f1[0] - self.frames[idx1 - 1][0]) <= 4) else idx1
        idx3 = idx2 + 1 if (idx2 + 1 < n and (self.frames[idx2 + 1][0] - self.frames[idx2][0]) <= 4) else idx2
        p0 = next((p for p in self.frames[idx0][2] if p[P_IDX] == p_idx), None) if idx0 != idx1 else None
        p3 = next((p for p in self.frames[idx3][2] if p[P_IDX] == p_idx), None) if idx3 != idx2 else None
        return _interp_catmull_pose(p0, p1, p2, p3, u)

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
        if idx2 == idx1 or u <= 1e-4 or (self.frames[idx2][0] - f1[0]) > 8:
            out = f1[2]
            copied = False
        else:
            idx0 = idx1 - 1 if (idx1 > 0 and (f1[0] - self.frames[idx1 - 1][0]) <= 4) else idx1
            idx3 = idx2 + 1 if (idx2 + 1 < n and (self.frames[idx2 + 1][0] - self.frames[idx2][0]) <= 4) else idx2
            p2_map = {p[P_IDX]: p for p in self.frames[idx2][2]}
            p0_map = {p[P_IDX]: p for p in self.frames[idx0][2]} if idx0 != idx1 else None
            p3_map = {p[P_IDX]: p for p in self.frames[idx3][2]} if idx3 != idx2 else None
            out = []
            for p1 in f1[2]:
                if p1[P_ALIVE] == 1:
                    p2 = p2_map.get(p1[P_IDX])
                    if p2 is not None and p2[P_ALIVE] == 1 and (p2[P_X] - p1[P_X]) ** 2 + (p2[P_Y] - p1[P_Y]) ** 2 <= _TELEPORT_DIST_SQ:
                        p0 = p0_map.get(p1[P_IDX]) if p0_map is not None else None
                        p3 = p3_map.get(p1[P_IDX]) if p3_map is not None else None
                        row = list(p1)
                        row[P_X], row[P_Y], row[P_Z], row[P_YAW] = _interp_catmull_pose(p0, p1, p2, p3, u)
                        out.append(row)
                        continue
                out.append(p1)
            copied = True

        trueview_lead, _, _ = self._trueview_pov_lead_ticks()
        if trueview_lead > 1e-4 and self._frame_ticks:
            pov_rt = max(float(self._frame_ticks[0]), min(float(self._frame_ticks[-1]), rt + trueview_lead))
            pov_pose = self._interp_player_pose_at(pov_rt, self.pov_idx)
            if pov_pose is not None:
                for i, p in enumerate(out):
                    if p[P_IDX] == self.pov_idx:
                        if p[P_ALIVE] == 1 and (pov_pose[0] - p[P_X]) ** 2 + (pov_pose[1] - p[P_Y]) ** 2 <= _TELEPORT_DIST_SQ:
                            if not copied:
                                out = list(out)
                            row = list(p)
                            row[P_X], row[P_Y], row[P_Z], row[P_YAW] = pov_pose
                            out[i] = row
                        break
        return rt, out

    def _world_to_map_px(self, x: float, y: float) -> tuple[float, float]:
        pos_x = float(self.overview.get("pos_x", 0.0))
        pos_y = float(self.overview.get("pos_y", 0.0))
        scale = float(self.overview.get("scale", 5.0))
        if not math.isfinite(scale) or abs(scale) < 1e-6:
            scale = 5.0
        return (x - pos_x) / scale, (pos_y - y) / scale
