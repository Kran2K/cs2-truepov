from __future__ import annotations

import math
import time
import unittest
from collections import deque
from unittest import mock

from truepov.config import DEFAULT_OVERLAY_CFG, STEAMID64_BASE
from truepov.http_server import LocalHttpHandler
from truepov.models import DeathSkip, FinalRoundPause, LockRoundEntry, SyncState
from truepov.overlay import TruePovOverlay


def _make_stub_overlay(*, netcon_ok: bool = True) -> TruePovOverlay:
    ov = TruePovOverlay.__new__(TruePovOverlay)
    ov.cfg = dict(DEFAULT_OVERLAY_CFG)
    ov.sync_state = SyncState()
    ov.netcon = mock.Mock()
    ov.netcon.send_cmd.return_value = netcon_ok
    ov.netcon.set_voice_indices.return_value = netcon_ok
    ov._is_preview = False
    ov.edit_mode = False
    ov.tickrate = 64.0
    ov._ticks_per_frame = 1.0
    ov.exact_frame = 0.0
    ov._exact_tick = 100.0
    ov._demo_render_tick = 100.0
    ov._anchor_tick = 100.0
    ov._anchor_ts = 0.0
    ov._pos_match_ts = 0.0
    ov._is_playing = True
    ov.pov_idx = 0
    ov.players = [
        {"idx": 0, "steamid": str(STEAMID64_BASE + 100), "name": "Alice", "init_team": 3},
        {"idx": 1, "steamid": str(STEAMID64_BASE + 200), "name": "Bob", "init_team": 2},
    ]
    ov.sid_to_idx = {p["steamid"]: p["idx"] for p in ov.players}
    ov.rounds = [
        {"id": 0, "start_tick": 100, "freeze_end_tick": 300, "end_tick": 1000, "next_round_start_tick": 1050},
        {"id": 1, "start_tick": 1100, "freeze_end_tick": 1300, "end_tick": 2000, "next_round_start_tick": None},
    ]
    ov._round_facts = []
    ov._round_next_starts = [1050, None]
    ov._round_start_ticks = [1050]
    ov._round_entry_cache_key = None
    ov._round_entry_cache = []
    ov.frames = [
        [t, 0, [[0, float(t), 0.0, 0.0, 0.0, 3, 1, "blue", 0, []], [1, 500.0, 500.0, 0.0, 90.0, 2, 1, "red", 0, []]]]
        for t in range(100, 1200, 10)
    ]
    ov._frame_ticks = [f[0] for f in ov.frames]
    ov.bomb_events = []
    ov.kills = [[400, 700, 1500], []]
    ov.has_voice = False
    ov.voice_intervals = [[], []]
    ov._voice_starts = [[], []]
    ov._voice_muted = set()
    ov._voice_solo = set()
    ov._last_voice_in_menu = False
    ov._last_voice_mask = None
    ov._hud_paint_sigs = {}
    ov._web_overlay_layer_sigs = {}
    ov.last_seen = {}
    ov._last_frame_floor = -1
    ov._trueview_live_samples = deque(maxlen=15)
    ov._trueview_step_buf = []
    ov._trueview_live_lead = None
    ov._trueview_detected_on = None
    ov._lock_enabled = False
    ov._lock_target_sid = ""
    ov._lock_target_idx = None
    ov._lock_target_name = ""
    ov._lock_target_accid = None
    ov._lock_death_delay = 5.0
    ov._lock_round_lead_auto = False
    ov._lock_round_lead = 8.0
    ov._lock_save_skip = True
    ov._lock_enemy_save_skip = True
    ov._halftime_skip = True
    ov._halftime_scoreboard_targets = {}
    ov._halftime_segments = {0: (1020, 1030, 1050)}
    ov._cancelled_halftime_skips = set()
    ov._lock_schedules = {
        0: (
            [
                LockRoundEntry(100, 1000, 500, True, 1050),
                LockRoundEntry(1100, 2000, 1600, True, None),
            ],
            [400, 700, 1500],
            [500, 1600],
            {},
            {"ri": 1, "death_tick": 1600, "r_end": 2000, "pov_team": 3, "won": False, "priority_sids": []},
        )
    }
    ov._lock_rounds = []
    ov._lock_kills = []
    ov._lock_deaths = []
    ov._lock_save_segments = {}
    ov._lock_cancelled_save_skips = set()
    ov._lock_cancelled_death_skips = set()
    ov._skip_cancel_active_id = None
    ov._skip_cancel_prev_down = set()
    ov._death_skip_shown_key = None
    ov._death_skip_shown_ts = 0.0
    ov._final_pause_shown_key = None
    ov._final_pause_shown_ts = 0.0
    ov._lock_final_round_info = None
    ov._lock_final_spec_sid = ""
    ov._lock_final_spec_attempt = 0
    ov._lock_final_pause_cancelled = False
    ov._lock_final_paused = False
    ov._lock_last_kill_idx = None
    ov._lock_last_death_idx = None
    ov._lock_jump_cooldown_until = 0.0
    ov._lock_pending_target_tick = None
    ov._lock_jump_sent_ts = 0.0
    ov._lock_auto_jumped_target = None
    ov._lock_auto_jumped_ts = 0.0
    ov._lock_auto_jump_retries = 0
    ov._lock_last_enforce_ts = 0.0
    ov._lock_last_mode_ts = 0.0
    ov._lock_spec_attempt = 0
    ov._last_jump_status = ""
    ov.skip_banner_overlay = mock.Mock()
    ov.skip_banner_overlay.active_skip = None
    ov.skip_banner_overlay.isVisible.return_value = False
    ov._update_last_seen_and_deaths = mock.Mock()
    ov._sync_voice_cvars = mock.Mock()
    ov._refresh_hud_overlays = mock.Mock()
    ov.update = mock.Mock()
    return ov


class LockAndSyncTests(unittest.TestCase):
    def test_skip_death_wait_now_pauses_on_match_end_pause_instead_of_rewinding(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.skip_banner_overlay.active_skip = FinalRoundPause(1, 1600, 0.5, 1.5, 3.0, "Pausing Demo", 1.0)
        ok = ov.skip_death_wait_now()
        self.assertTrue(ok)
        ov.netcon.send_cmd.assert_called_once_with("demo_pause")
        self.assertTrue(ov._lock_final_paused)
        self.assertIsNone(ov.skip_banner_overlay.active_skip)

    def test_skip_death_wait_now_returns_false_and_preserves_state_when_disconnected(self):
        ov = _make_stub_overlay(netcon_ok=False)
        ov.skip_banner_overlay.active_skip = DeathSkip(1, 1200, 0.5, 1.5, 3.0, "Next Round", (0, 500), 1.0)
        ok = ov.skip_death_wait_now()
        self.assertFalse(ok)
        self.assertIsNone(ov._lock_auto_jumped_target)
        self.assertIsNotNone(ov.skip_banner_overlay.active_skip)

    def test_set_player_lock_false_preserves_delay_round_lead_and_halftime_cancellations(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov._cancelled_halftime_skips.add(0)
        ov.set_player_lock(True, ov.players[0]["steamid"], death_delay_sec=7.0, round_lead=9)
        self.assertTrue(ov._lock_enabled)
        self.assertEqual(ov._lock_death_delay, 7.0)
        self.assertEqual(ov._lock_round_lead, 9.0)
        self.assertFalse(ov._lock_round_lead_auto)
        self.assertIn(0, ov._cancelled_halftime_skips)

        ov.set_player_lock(False)
        self.assertFalse(ov._lock_enabled)
        self.assertEqual(ov._lock_death_delay, 7.0)
        self.assertEqual(ov._lock_round_lead, 9.0)
        self.assertFalse(ov._lock_round_lead_auto)
        self.assertIn(0, ov._cancelled_halftime_skips)

    def test_trigger_auto_jump_does_not_suppress_future_skip_when_send_fails(self):
        ov = _make_stub_overlay(netcon_ok=False)
        ok = ov._trigger_auto_jump(1200, time.monotonic(), {}, {})
        self.assertFalse(ok)
        self.assertIsNone(ov._lock_auto_jumped_target)

    def test_on_manual_seek_guards_zero_death_delay_and_clears_pending_jump(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.set_player_lock(True, ov.players[0]["steamid"], death_delay_sec=0.0, round_lead=3)
        ov._lock_pending_target_tick = 1200
        ov._on_manual_seek(600, clear_pending=True)
        self.assertIsNone(ov._lock_pending_target_tick)
        self.assertIn((0, 500), ov._lock_cancelled_death_skips)

        ov._on_manual_seek(1650, clear_pending=True)
        self.assertTrue(ov._lock_final_pause_cancelled)

    def test_halftime_skip_clears_stale_pending_when_lock_has_no_target(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.rounds = [
            {"id": 0, "start_tick": 100, "freeze_end_tick": 300, "end_tick": 1000, "next_round_start_tick": 2000},
            {"id": 1, "start_tick": 2000, "freeze_end_tick": 2600, "end_tick": 3500, "next_round_start_tick": None},
        ]
        ov._round_next_starts = [2000, None]
        ov._halftime_segments = {0: (1020, 1100, 2000)}
        ov._lock_enabled = True
        ov._lock_target_idx = None
        ov._lock_rounds = []
        ov._lock_pending_target_tick = 1100
        ov._lock_jump_cooldown_until = 0.0
        ov._exact_tick = 1200.0
        ov._update_halftime_skip(now=100.0, gsi_ok=True, activity="playing", observer_slots={}, p_names={})
        self.assertTrue(ov.netcon.send_cmd.called)

    def test_jump_round_and_kill_zero_delta_is_noop(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.set_player_lock(True, ov.players[0]["steamid"], death_delay_sec=3.0, round_lead=3)
        ov.netcon.send_cmd.reset_mock()
        self.assertIsNone(ov.jump_locked_round(0))
        self.assertIsNone(ov.jump_locked_kill(0))
        self.assertIsNone(ov.jump_locked_death(0))
        ov.netcon.send_cmd.assert_not_called()

    def test_jump_locked_death_and_configurable_kill_death_lead(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.set_player_lock(
            True,
            ov.players[0]["steamid"],
            death_delay_sec=3.0,
            round_lead=3,
            kill_lead=2,
            death_lead=4,
        )
        self.assertEqual(ov.locked_death_count(), 2)
        self.assertEqual(ov._lock_kill_lead, 2.0)
        self.assertEqual(ov._lock_death_lead, 4.0)

        ov.netcon.send_cmd.reset_mock()
        ov._exact_tick = 100.0
        res_k = ov.jump_locked_kill(1)
        self.assertEqual(res_k, (1, 3))
        # Kill at tick 400 - 2s * 64 = 272
        self.assertIn("demo_gototick 272", ov.netcon.send_cmd.call_args[0][0])

        ov.netcon.send_cmd.reset_mock()
        res_d1 = ov.jump_locked_death(1)
        self.assertEqual(res_d1, (1, 2))
        # Death 1 at tick 500 - 4s * 64 = 244
        self.assertIn("demo_gototick 244", ov.netcon.send_cmd.call_args[0][0])
        self.assertEqual(ov.current_locked_death_info(), (1, 2))

        ov.netcon.send_cmd.reset_mock()
        res_d2 = ov.jump_locked_death(1)
        self.assertEqual(res_d2, (2, 2))
        # Death 2 at tick 1600 - 4s * 64 = 1344
        self.assertIn("demo_gototick 1344", ov.netcon.send_cmd.call_args[0][0])
        self.assertEqual(ov.current_locked_death_info(), (2, 2))

        # No next death beyond last
        self.assertIsNone(ov.jump_locked_death(1))
        self.assertEqual(ov._last_jump_status, "no_death")

        # Direct jump back to death 1
        self.assertEqual(ov.jump_to_locked_death(1), (1, 2))

    def test_parse_vec3_and_trueview_live_lead_reject_nan(self):
        self.assertIsNone(LocalHttpHandler._parse_vec3("nan, 10.0, 0.0"))
        self.assertIsNone(LocalHttpHandler._parse_vec3("10.0, inf, 0.0"))
        self.assertEqual(LocalHttpHandler._parse_vec3("10.24, -5.66, 1.0"), (10.2, -5.7, 1.0))

        ov = _make_stub_overlay(netcon_ok=True)
        sid = ov.players[0]["steamid"]
        ov._update_trueview_live_lead(150.0, {sid: (math.nan, 0.0, 0.0, 0.0)}, sid)
        self.assertIsNone(ov._trueview_live_lead)
        self.assertEqual(len(ov._trueview_live_samples), 0)

    def test_c4_timeline_keeps_freezetime_spawn_and_clears_defused_fallback(self):
        ov = _make_stub_overlay(netcon_ok=True)
        # Round 0 ends at 1000 (raw_end=872), no next_round_start_tick -> floor must be 873, not 1300
        ov.rounds = [
            {"id": 0, "start_tick": 100, "freeze_end_tick": 300, "end_tick": 1000, "next_round_start_tick": None},
            {"id": 1, "start_tick": 1100, "freeze_end_tick": 1300, "end_tick": 2000, "next_round_start_tick": None},
        ]
        ov._round_next_starts = [1300, None]
        ov._round_start_ticks = [1300]
        ov.frames = [
            [1150, 0, [[1, 10.0, 20.0, 0.0, 0.0, 2, 1, "red", 1, []]]],
            [1320, 0, [[1, 15.0, 25.0, 0.0, 0.0, 2, 1, "red", 1, []]]],
        ]
        ov._build_c4_timeline([[1120, "carried", 10.0, 20.0, 0.0, 1, []]])
        self.assertIsNotNone(ov.c4_per_frame[1])
        self.assertEqual(ov.c4_per_frame[1][0], "carried")

        # Fallback path: planted -> not planted (defused/exploded) clears planted state
        ov.frames = [
            [400, 1, [[1, 10.0, 20.0, 0.0, 0.0, 2, 1, "red", 0, []]]],
            [420, 0, [[1, 10.0, 20.0, 0.0, 0.0, 2, 1, "red", 0, []]]],
        ]
        ov.bomb_events = [{"tick": 400, "user_sid": ov.players[1]["steamid"]}]
        ov._build_c4_timeline(None)
        self.assertEqual(ov.c4_per_frame[0][0], "planted")
        self.assertIsNone(ov.c4_per_frame[1])

    def test_active_skip_decoupled_from_skip_banner_enabled(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.cfg["skip_banner_enabled"] = False
        ov._active_skip = DeathSkip(0, 1050, 1.0, 2.0, 3.0, "Next Round", (0, 500), 1.0)
        ov.skip_banner_overlay.active_skip = None

        self.assertIsNotNone(ov._get_active_skip_state())
        self.assertTrue(ov.cancel_active_skip())
        self.assertIsNone(ov._active_skip)
        self.assertIn((0, 500), ov._lock_cancelled_death_skips)

        ov._active_skip = DeathSkip(0, 1050, 1.0, 2.0, 3.0, "Next Round", (0, 500), 1.0)
        self.assertTrue(ov.skip_death_wait_now())
        self.assertIsNone(ov._active_skip)
        self.assertTrue(ov.netcon.send_cmd.called)

    def test_jump_locked_round_in_freezetime_matches_current_round_info(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.set_player_lock(True, ov.players[0]["steamid"], death_delay_sec=3.0, round_lead=3)
        ov.netcon.send_cmd.reset_mock()
        # Tick 1070 is between round 0 next_round_start_tick (1050) and round 1 start_tick (1100)
        ov._exact_tick = 1070.0
        self.assertEqual(ov.current_round_info(), (2, 2))
        res = ov.jump_locked_round(-1)
        self.assertEqual(res, (1, 2))
        self.assertTrue(ov.netcon.send_cmd.called)

    def test_spectate_player_resets_pov_state_and_syncs_voice(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.last_seen = {1: (100.0, 100.0, 0.0, 0.0, 100)}
        ov._trueview_live_lead = 5.0
        ov._trueview_live_samples.append(5.0)
        ov._trueview_step_buf = [5.0]
        ov._trueview_detected_on = True
        ov._last_voice_mask = 0x3

        ok = ov.spectate_player("Bob")
        self.assertTrue(ok)
        self.assertEqual(ov.pov_idx, 1)
        self.assertEqual(ov.last_seen, {})
        self.assertIsNone(ov._trueview_live_lead)
        self.assertEqual(len(ov._trueview_live_samples), 0)
        self.assertIsNone(ov._last_voice_mask)
        ov._sync_voice_cvars.assert_called_once()

    def test_spectate_player_preserves_lock_when_netcon_fails(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.set_player_lock(True, ov.players[0]["steamid"], death_delay_sec=3.0, round_lead=3)
        ov.netcon.send_cmd.return_value = False

        pl, err = ov.spectate_player("Bob")
        self.assertIsNone(pl)
        self.assertEqual(err, "disconnected")
        self.assertTrue(ov._lock_enabled)
        self.assertEqual(ov._lock_target_sid, ov.players[0]["steamid"])

    def test_final_round_pause_grace_prevents_self_cancel(self):
        ov = _make_stub_overlay(netcon_ok=True)
        # Add final-round frame at tick 1650 where locked player (idx=0) is dead
        ov.frames.append([1650, 0, [[0, 1650.0, 0.0, 0.0, 0.0, 3, 0, "blue", 0, []], [1, 500.0, 500.0, 0.0, 90.0, 2, 1, "red", 0, []]]])
        ov._frame_ticks = [f[0] for f in ov.frames]
        ov.exact_frame = float(len(ov.frames) - 1)
        ov._exact_tick = 1650.0
        ov.set_player_lock(True, ov.players[0]["steamid"], death_delay_sec=3.0, round_lead=3)
        ov._lock_final_paused = False
        ov._lock_final_paused_ts = 0.0
        ov._is_playing = True

        # Trigger final-round pause via skip_death_wait_now
        ov._active_skip = FinalRoundPause(1, 1600, 1.0, 0.0, 3.0, "Pausing Demo", 1.0)
        self.assertTrue(ov.skip_death_wait_now())
        self.assertTrue(ov._lock_final_paused)
        self.assertFalse(ov._is_playing)
        self.assertGreater(ov._lock_final_paused_ts, 0.0)

        # Simulated trailing playing frame within 0.6s grace window must NOT cancel pause
        ov._is_playing = True
        ov._update_player_lock(time.monotonic(), True, "playing", ov.players[0]["steamid"], {}, {})
        self.assertTrue(ov._lock_final_paused)
        self.assertFalse(ov._lock_final_pause_cancelled)

        # After grace window elapses, genuine playback resumption cancels pause
        ov._lock_final_paused_ts = time.monotonic() - 1.0
        ov._update_player_lock(time.monotonic(), True, "playing", ov.players[0]["steamid"], {}, {})
        self.assertFalse(ov._lock_final_paused)
        self.assertTrue(ov._lock_final_pause_cancelled)


if __name__ == "__main__":
    unittest.main()
