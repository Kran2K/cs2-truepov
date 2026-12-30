from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Literal, TypeAlias, assert_never

GSI_STALE_SEC = 5.0

P_IDX = 0
P_X = 1
P_Y = 2
P_Z = 3
P_YAW = 4
P_TEAM = 5
P_ALIVE = 6
P_COLOR = 7
P_HAS_C4 = 8
P_SPOTTED = 9
P_SPEED = 10
P_MAX_SPEED = 11
P_AIR = 12
P_LIFE_STATE = 13


@dataclass(frozen=True, slots=True)
class DeathSkip:
    target_round_idx: int
    target_tick: int
    progress: float
    remaining_sec: float
    total_sec: float
    label: str
    cancel_key: tuple[int, int]
    fade_alpha: float
    mode: Literal["death_skip"] = "death_skip"


@dataclass(frozen=True, slots=True)
class SaveSkip:
    target_round_idx: int
    target_tick: int
    progress: float
    remaining_sec: float
    total_sec: float
    mode: Literal["save_skip", "enemy_save_skip"]
    label: str
    cancel_key: tuple[int, int]
    fade_alpha: float


@dataclass(frozen=True, slots=True)
class HalftimeSkip:
    target_round_idx: int
    target_tick: int
    progress: float
    remaining_sec: float
    total_sec: float
    label: str
    cancel_key: tuple[int, int]
    fade_alpha: float
    mode: Literal["halftime_skip"] = "halftime_skip"


@dataclass(frozen=True, slots=True)
class FinalRoundPause:
    target_round_idx: int
    target_tick: int
    progress: float
    remaining_sec: float
    total_sec: float
    label: str
    fade_alpha: float
    mode: Literal["match_end_pause"] = "match_end_pause"


SkipBanner: TypeAlias = DeathSkip | SaveSkip | HalftimeSkip | FinalRoundPause


@dataclass(frozen=True, slots=True)
class UtilityHitCard:
    kind: Literal["flash", "he", "fire"]
    start_tick: int
    count: int
    primary_val: float
    bar_frac: float
    fade_alpha: float
    kills: int
    is_burning: bool


@dataclass(frozen=True, slots=True)
class VoiceSpeaker:
    player_idx: int
    name: str
    team_num: int
    dot_rgb: tuple[int, int, int]
    is_alive: bool
    is_pov: bool
    alpha: float
    is_reaction: bool
    reaction_frac: float
    place: str


@dataclass(frozen=True, slots=True)
class UtilityChatMessage:
    team_num: int
    dot_rgb: tuple[int, int, int]
    name: str
    nade_code: str
    alpha: float
    place: str


@dataclass(frozen=True, slots=True)
class LockRoundEntry:
    start_tick: int
    end_tick: int
    death_tick: int | None
    ever_alive: bool
    next_round_start: int | None


@dataclass(frozen=True, slots=True)
class SaveSegment:
    trigger_tick: int
    execute_tick: int
    source: Literal["self", "enemy"]


def _skip_banner_cancel_key(banner: SkipBanner) -> tuple[int, int] | None:
    match banner:
        case DeathSkip() | SaveSkip() | HalftimeSkip():
            return banner.cancel_key
        case FinalRoundPause():
            return None
        case _:
            assert_never(banner)


def _skip_banner_paint_sig(banner: SkipBanner | None) -> tuple | None:
    if banner is None:
        return None
    return (
        banner.mode,
        banner.target_round_idx,
        banner.target_tick,
        round(banner.progress, 2),
        round(banner.remaining_sec, 2),
        round(banner.total_sec, 2),
        banner.label,
        _skip_banner_cancel_key(banner),
        round(banner.fade_alpha, 2),
    )


def _utility_hits_paint_sig(cards: list[UtilityHitCard]) -> tuple:
    return tuple(
        (
            c.kind,
            c.start_tick,
            c.count,
            round(c.primary_val, 1),
            round(c.bar_frac, 2),
            round(c.fade_alpha, 2),
            c.kills,
            c.is_burning,
        )
        for c in cards
    )


def _voice_speakers_paint_sig(speakers: list[VoiceSpeaker]) -> tuple:
    return tuple(
        (
            s.player_idx,
            s.name,
            s.team_num,
            s.dot_rgb,
            s.is_alive,
            s.is_pov,
            round(s.alpha, 2),
            s.is_reaction,
            round(s.reaction_frac, 2),
            s.place,
        )
        for s in speakers
    )


def _utility_chat_paint_sig(msgs: list[UtilityChatMessage]) -> tuple:
    return tuple(
        (m.team_num, m.dot_rgb, m.name, m.nade_code, round(m.alpha, 2), m.place)
        for m in msgs
    )


@dataclass(frozen=True, slots=True)
class SyncSnapshot:
    gsi_connected: bool
    gsi_fresh: bool
    gsi_last_ts: float
    activity: str
    observed_steamid: str
    round_num: int
    gsi_live_poses: dict[str, tuple[float, float, float, float]]
    gsi_pos_seq: int
    gsi_last_change_ts: float
    gsi_phase: str
    gsi_phase_ends_in: float
    gsi_phase_ts: float
    gsi_timer_seq: int
    gsi_timer_delta_sec: float
    gsi_timer_wall_dt: float
    gsi_timer_ts: float
    netcon_connected: bool
    gsi_observer_slots: dict[str, int]
    gsi_player_names: dict[str, str]


@dataclass
class SyncState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    gsi_connected: bool = False
    gsi_last_ts: float = 0.0
    activity: str = ""
    observed_steamid: str = ""
    round_num: int = 0
    gsi_live_poses: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    gsi_pos_seq: int = 0
    gsi_last_change_ts: float = 0.0
    gsi_phase: str = ""
    gsi_phase_ends_in: float = -1.0
    gsi_phase_ts: float = 0.0
    gsi_timer_seq: int = 0
    gsi_timer_delta_sec: float = 0.0
    gsi_timer_wall_dt: float = 0.0
    gsi_timer_ts: float = 0.0
    netcon_connected: bool = False
    gsi_observer_slots: dict[str, int] = field(default_factory=dict)
    gsi_player_names: dict[str, str] = field(default_factory=dict)

    def snapshot(self, now: float | None = None) -> SyncSnapshot:
        ts = time.monotonic() if now is None else float(now)
        with self.lock:
            gsi_fresh = bool(self.gsi_connected and (ts - self.gsi_last_ts) < GSI_STALE_SEC)
            return SyncSnapshot(
                gsi_connected=self.gsi_connected,
                gsi_fresh=gsi_fresh,
                gsi_last_ts=self.gsi_last_ts,
                activity=self.activity,
                observed_steamid=self.observed_steamid,
                round_num=self.round_num,
                gsi_live_poses=dict(self.gsi_live_poses),
                gsi_pos_seq=self.gsi_pos_seq,
                gsi_last_change_ts=self.gsi_last_change_ts,
                gsi_phase=self.gsi_phase,
                gsi_phase_ends_in=self.gsi_phase_ends_in,
                gsi_phase_ts=self.gsi_phase_ts,
                gsi_timer_seq=self.gsi_timer_seq,
                gsi_timer_delta_sec=self.gsi_timer_delta_sec,
                gsi_timer_wall_dt=self.gsi_timer_wall_dt,
                gsi_timer_ts=self.gsi_timer_ts,
                netcon_connected=self.netcon_connected,
                gsi_observer_slots=dict(self.gsi_observer_slots),
                gsi_player_names=dict(self.gsi_player_names),
            )


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_angle(a: float, b: float, t: float) -> float:
    return a + _angle_delta(a, b) * t


def _angle_delta(a: float, b: float) -> float:
    return ((b - a + 540.0) % 360.0) - 180.0


def catmull_rom(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def catmull_rom_angle(a0: float, a1: float, a2: float, a3: float, t: float) -> float:
    u1 = a1
    u0 = u1 + _angle_delta(u1, a0)
    u2 = u1 + _angle_delta(u1, a2)
    u3 = u2 + _angle_delta(u2, a3)
    return catmull_rom(u0, u1, u2, u3, t)
