from __future__ import annotations

import unittest
from unittest import mock

import truepov_overlay
from tests.test_lock_and_sync import _make_stub_overlay
from tools import demo_extractor, web_overlay_server


class TypedModelsAndExtractionTests(unittest.TestCase):
    def test_skip_banner_union_and_cancel_active_skip(self):
        ov = _make_stub_overlay(netcon_ok=True)
        self.assertIsNone(ov.cancel_active_skip())

        ov.skip_banner_overlay.active_skip = truepov_overlay.DeathSkip(
            1, 1200, 0.5, 1.5, 3.0, "Next Round", (0, 500), 1.0
        )
        self.assertEqual(ov.cancel_active_skip(), "death_skip")
        self.assertIn((0, 500), ov._lock_cancelled_death_skips)
        self.assertIsNone(ov.skip_banner_overlay.active_skip)

        ov.skip_banner_overlay.active_skip = truepov_overlay.SaveSkip(
            1, 1200, 0.2, 2.0, 3.0, "enemy_save_skip", "Skip to Next Round", (0, 700), 1.0
        )
        self.assertEqual(ov.cancel_active_skip(), "enemy_save_skip")
        self.assertIn((0, 700), ov._lock_cancelled_save_skips)

        ov.skip_banner_overlay.active_skip = truepov_overlay.HalftimeSkip(
            1, 1200, 0.4, 1.2, 3.0, "Skip to Next Round", (0, 1020), 1.0
        )
        self.assertEqual(ov.cancel_active_skip(), "halftime_skip")
        self.assertIn(0, ov._cancelled_halftime_skips)

        ov.skip_banner_overlay.active_skip = truepov_overlay.FinalRoundPause(
            1, 1600, 0.5, 1.5, 3.0, "Pausing Demo", 1.0
        )
        self.assertEqual(ov.cancel_active_skip(), "match_end_pause")
        self.assertTrue(ov._lock_final_pause_cancelled)

    def test_lock_settings_single_source_of_truth_with_cfg(self):
        ov = _make_stub_overlay(netcon_ok=True)
        ov.cfg["player_lock_delay"] = 6
        ov.cfg["player_lock_save_skip"] = False
        ov.cfg["player_lock_enemy_save_skip"] = False
        ov.cfg["halftime_skip"] = False
        ov.cfg["player_lock_round_lead"] = "auto"

        self.assertEqual(ov._lock_death_delay, 6.0)
        self.assertFalse(ov._lock_save_skip)
        self.assertFalse(ov._lock_enemy_save_skip)
        self.assertFalse(ov._halftime_skip)
        self.assertTrue(ov._lock_round_lead_auto)

        ov._lock_death_delay = 4.0
        ov._lock_save_skip = True
        ov._lock_round_lead = 11
        self.assertEqual(ov.cfg["player_lock_delay"], 4)
        self.assertTrue(ov.cfg["player_lock_save_skip"])
        self.assertEqual(ov.cfg["player_lock_round_lead"], 11)
        self.assertFalse(ov._lock_round_lead_auto)

    def test_resolve_player_record_precedence_and_ambiguity(self):
        players = [
            {"idx": 0, "steamid": "76561198000000001", "name": "AlphaOne"},
            {"idx": 1, "steamid": "76561198000000002", "name": "AlphaTwo"},
            {"idx": 2, "steamid": "76561198000000003", "name": "Bravo"},
        ]
        self.assertEqual(truepov_overlay.resolve_player_record(players, "76561198000000002")["idx"], 1)
        self.assertEqual(truepov_overlay.resolve_player_record(players, "alphaone")["idx"], 0)
        self.assertEqual(truepov_overlay.resolve_player_record(players, "rav")["idx"], 2)
        self.assertIsNone(truepov_overlay.resolve_player_record(players, "alpha"))
        self.assertIsNone(truepov_overlay.resolve_player_record(players, "missing"))

    def test_extract_tick_streams_monotonic_equals_non_monotonic(self):
        sid = "76561198000000010"
        rows = [
            (10, sid, True, True, False, False, False, False, False, False, False, False, 1.0, "BombsiteA", False, False),
            (20, sid, True, True, True, False, False, False, False, False, False, False, 1.5, "BombsiteA", True, False),
            (30, sid, True, False, False, False, False, False, False, False, False, False, 1.5, "LongA", False, False),
            (40, sid, False, False, False, False, False, False, False, False, False, False, 2.0, "LongA", False, False),
        ]

        def build_tbl(seq):
            keys = [
                "tick", "steamid", "is_alive", "FORWARD", "LEFT", "BACK", "RIGHT",
                "is_walking", "DUCK", "JUMP", "FIRE", "RIGHTCLICK",
                "CCSPlayerPawn.m_flEmitSoundTime", "last_place_name",
                "m_bStartedArming", "is_defusing",
            ]
            return {k: [r[i] for r in seq] for i, k in enumerate(keys)}

        def make_combat():
            return {
                "hurt_candidates": set(),
                "enemy_hit_rows": [],
                "raw_util_hurt_rows": [],
                "fire_lookup": {},
                "raw_nade_throws": [],
                "has_beginplant_ev": False,
                "has_begindefuse_ev": True,
                "has_player_blind_ev": True,
                "fd_by_tick": {},
            }

        tbl_mono = build_tbl(rows)
        tbl_shuf = build_tbl([rows[2], rows[0], rows[3], rows[1]])
        c_mono = make_combat()
        c_shuf = make_combat()
        with mock.patch.object(demo_extractor, "_load_cs2_english_places", return_value={}):
            res_mono = demo_extractor._extract_tick_streams(
                tbl_mono, tbl_mono["tick"], True, {sid: 0}.get, 1, set(), c_mono
            )
            res_shuf = demo_extractor._extract_tick_streams(
                tbl_shuf, tbl_shuf["tick"], False, {sid: 0}.get, 1, set(), c_shuf
            )

        self.assertEqual(res_mono["keystrokes"], res_shuf["keystrokes"])
        self.assertEqual(res_mono["footsteps"], res_shuf["footsteps"])
        self.assertEqual(res_mono["has_keystrokes"], res_shuf["has_keystrokes"])
        self.assertEqual(c_mono["raw_nade_throws"], c_shuf["raw_nade_throws"])
        mono_places = [(tk, res_mono["places"][pid]) for tk, pid in res_mono["player_places"][0]]
        shuf_places = [(tk, res_shuf["places"][pid]) for tk, pid in res_shuf["player_places"][0]]
        self.assertEqual(mono_places, shuf_places)

    def test_web_overlay_pages_share_decoder_helper(self):
        self.assertIn(b"createOverlayDecoder", web_overlay_server._WEB_OVERLAY_HTML)
        self.assertIn(b"createOverlayDecoder", web_overlay_server.render_web_overlay_setup_html("en"))


if __name__ == "__main__":
    unittest.main()
