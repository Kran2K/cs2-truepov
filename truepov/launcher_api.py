from __future__ import annotations

import math
import threading
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QTimer

from tools.web_overlay_server import WEB_OVERLAY_PORT
from truepov.config import (
    DEFAULT_HUD_LAYOUT_CFG,
    DEFAULT_OVERLAY_CFG,
    get_app_dir,
    load_overlay_cfg_file,
    normalize_overlay_cfg,
    save_overlay_cfg_file,
    validate_overlay_cfg_updates,
)
from truepov.launcher_core import (
    _api_error,
    _api_validation_error,
    _as_str_list,
    _is_demo_filename,
    _resolve_demo_player,
    _tick_to_round_num,
    _validate_preset_name,
    load_presets_file,
    save_presets_file,
    validate_settings_payload,
)
from truepov.win32 import _is_cs2_running_cached, find_cs2_client_rect

PRESETS_PATH = get_app_dir() / "presets.json"
_NETCON_DISCONNECTED_MSG = "CS2 netcon is not connected"
_NO_DEMO_MSG = "No demo loaded"
_NO_OVERLAY_MSG = "Overlay not initialized"
_REMOTE_LOCK_SETTING_KEYS = (
    "player_lock_delay",
    "player_lock_round_lead",
    "player_lock_kill_lead",
    "player_lock_death_lead",
    "player_lock_save_skip",
    "player_lock_enemy_save_skip",
    "halftime_skip",
)
_REMOTE_LOCK_SETTING_ALIASES = (
    ("death_delay", "player_lock_delay"),
    ("round_lead", "player_lock_round_lead"),
    ("kill_lead", "player_lock_kill_lead"),
    ("death_lead", "player_lock_death_lead"),
    ("save_skip", "player_lock_save_skip"),
    ("enemy_save_skip", "player_lock_enemy_save_skip"),
)
_REMOTE_VOICE_SETTING_KEYS = (
    ("mode", "voice_mode"),
    ("hud_enabled", "voice_hud_enabled"),
    ("enemy_reaction", "voice_enemy_reaction"),
    ("enemy_reaction_sec", "voice_enemy_reaction_sec"),
)


def _load_presets() -> dict[str, dict]:
    return load_presets_file(PRESETS_PATH)


def _save_presets(presets: dict[str, dict]) -> None:
    save_presets_file(PRESETS_PATH, presets)


class LauncherApiMixin:
    def _call_on_ui(self, fn, timeout: float = 10.0) -> tuple[bool, object, Exception | None]:
        if self._closing:
            return (False, None, RuntimeError("Launcher is closing"))
        req = {"fn": fn, "event": threading.Event(), "result": None, "error": None}
        try:
            self._api_request.emit(req)
        except RuntimeError:
            return (False, None, RuntimeError("Launcher is closing"))
        if not req["event"].wait(timeout=timeout):
            return (False, None, None)
        return (True, req["result"], req["error"])

    def _prepare_api_watch(self, payload: dict) -> tuple[int, dict] | dict:
        if "minimize" in payload and not isinstance(payload.get("minimize"), bool):
            return _api_error(400, "'minimize' must be a boolean")
        has_min = "minimize" in payload
        minimize = bool(payload.get("minimize", False))
        lock_q = str(payload.get("lock_player") or "").strip() or None
        if self.drop_banner._parsing:
            prev = self._pending_remote_watch or {}
            merged_lock = lock_q if lock_q is not None else prev.get("lock_player")
            merged_min = minimize if has_min else bool(prev.get("minimize", False))
            self._pending_remote_watch = self._make_pending_watch(merged_lock, merged_min)
            return (200, {"ok": True, "action": "watch", "queued": True})
        if self._ready_assets is None or self._ready_raw_dem is None:
            return _api_error(409, _NO_DEMO_MSG)
        if lock_q and _resolve_demo_player(self._ready_assets[0], lock_q) is None:
            return _api_error(404, f"Player not found: {lock_q}")
        stage, err = self._prepare_watch_stage()
        if stage is None:
            return _api_error(409, err)
        if lock_q:
            ok_lock, err_lock = self._apply_remote_lock({"enabled": True, "player": lock_q})
            if not ok_lock:
                self._watch_in_progress = False
                self.watch_btn.setEnabled(self._ready_assets is not None)
                return _api_error(404, err_lock)
        if minimize:
            self.showMinimized()
        return stage

    def _handle_http_api(self, method: str, path: str, query: dict, payload: dict) -> tuple[int, dict]:
        if self._closing:
            return (503, {"ok": False, "error": "Launcher is closing"})
        if (
            method == "POST"
            and path == "/control"
            and isinstance(payload, dict)
            and str(payload.get("action") or "").strip() == "watch"
        ):
            ok_ui, prep, err = self._call_on_ui(lambda: self._prepare_api_watch(payload))
            if not ok_ui:
                if err is not None:
                    return (503, {"ok": False, "error": str(err)})
                return (504, {"ok": False, "error": "Timed out waiting for UI thread"})
            if err is not None:
                return (500, {"ok": False, "error": str(err)})
            if isinstance(prep, tuple):
                return prep
            stage = prep
            assert isinstance(stage, dict)
            gen = stage["gen"]
            try:
                ok_stage, detail = self._execute_watch_stage(
                    stage["raw_dem"],
                    stage["cs2_dir"],
                    stage["radar_on"],
                    stage["insecure"],
                    stage["extra_args"],
                    expected_gen=gen,
                )
            except Exception as e:
                ok_stage, detail = (False, f"Launch failed: {e}")
            _, applied, _ = self._call_on_ui(lambda: self._on_watch_finished(gen, ok_stage, detail))
            if applied is False:
                return _api_error(409, "Watch cancelled")
            if not ok_stage:
                return _api_error(409, detail)
            return (200, {"ok": True, "action": "watch", "mode": detail})

        ok_ui, result, err = self._call_on_ui(
            lambda: self._dispatch_api_request(method, path, query, payload)
        )
        if not ok_ui:
            if err is not None:
                return (503, {"ok": False, "error": str(err)})
            return (504, {"ok": False, "error": "Timed out waiting for UI thread"})
        if err is not None:
            return (500, {"ok": False, "error": str(err)})
        return result or (500, {"ok": False, "error": "Empty response"})

    def _on_api_request(self, req: dict):
        try:
            if self._closing:
                req["result"] = (503, {"ok": False, "error": "Launcher is closing"})
                return
            req["result"] = req["fn"]()
        except Exception as e:
            req["error"] = e
            req["result"] = (500, {"ok": False, "error": str(e)})
        finally:
            req["event"].set()

    def _current_settings_payload(self) -> dict:
        ov_cfg = dict(self.overlay.cfg) if self.overlay is not None else load_overlay_cfg_file()
        return {
            "ok": True,
            "launcher": dict(self.cfg),
            "overlay": ov_cfg,
        }

    @staticmethod
    def _validate_settings_payload(
        payload: dict,
        *,
        current_overlay_cfg: dict | None = None,
    ) -> tuple[dict, dict, tuple[int, dict] | None]:
        return validate_settings_payload(payload, current_overlay_cfg=current_overlay_cfg)

    def _apply_settings_payload(
        self, payload: dict, *, allow_unchanged_extra_args: bool = False
    ) -> tuple[int, dict]:
        cur_ov_cfg = self.overlay.cfg if self.overlay is not None else load_overlay_cfg_file()
        clean_launcher, clean_overlay, err = self._validate_settings_payload(
            payload, current_overlay_cfg=cur_ov_cfg
        )
        if err is not None:
            return err

        if "extra_args" in clean_launcher and not self._allow_extra_args:
            cur_extra = str(self.cfg.get("extra_args", ""))
            if allow_unchanged_extra_args and clean_launcher["extra_args"] == cur_extra:
                clean_launcher.pop("extra_args", None)
            else:
                return _api_error(
                    403,
                    'Modifying extra_args via API is disabled. Set "allow_extra_args": true in launcher_config.json and restart TruePOV to enable.',
                )

        if clean_overlay:
            if self.overlay is not None:
                _, apply_errs = self.overlay.apply_settings(clean_overlay)
                if apply_errs:
                    return _api_validation_error(apply_errs)
            else:
                if "web_overlay_port" in clean_overlay:
                    target_port = int(clean_overlay["web_overlay_port"])
                    if not self._set_web_overlay_port(target_port):
                        return _api_validation_error([f"Web overlay port {target_port} is unavailable."])
                ov_cfg = load_overlay_cfg_file()
                ov_cfg.update(clean_overlay)
                ov_cfg = normalize_overlay_cfg(ov_cfg)
                save_overlay_cfg_file(ov_cfg)
                if "radar_enabled" in clean_overlay:
                    self.netcon.set_auto_hide_radar(bool(clean_overlay["radar_enabled"]))

        if "insecure" in clean_launcher:
            val_b = bool(clean_launcher["insecure"])
            self.chk_insecure.blockSignals(True)
            self.chk_insecure.setChecked(val_b)
            self.chk_insecure.blockSignals(False)
            self._save_launcher_cfg("insecure", val_b)
        if "extra_args" in clean_launcher:
            val_s = str(clean_launcher["extra_args"])
            self.args_edit.blockSignals(True)
            self.args_edit.setText(val_s)
            self.args_edit.blockSignals(False)
            self._save_launcher_cfg("extra_args", val_s)
        if "language" in clean_launcher:
            self._set_language(str(clean_launcher["language"]), emit_event=False)

        if clean_launcher or clean_overlay:
            self._emit_settings_changed()
        return (200, self._current_settings_payload())

    def _apply_remote_lock(self, opts: dict) -> tuple[bool, str]:
        if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
            return (False, _NO_DEMO_MSG)

        enabled = opts.get("enabled", True)
        if not isinstance(enabled, bool):
            return (False, "'enabled' must be a boolean")

        ov_updates: dict = {k: opts[k] for k in _REMOTE_LOCK_SETTING_KEYS if k in opts}
        for alias, key in _REMOTE_LOCK_SETTING_ALIASES:
            if alias in opts:
                ov_updates[key] = opts[alias]

        if ov_updates:
            _, pre_errs = validate_overlay_cfg_updates(ov_updates, current_cfg=self.overlay.cfg)
            if pre_errs:
                return (False, "; ".join(pre_errs))

        target_sid = ""
        if enabled:
            query = str(opts.get("player") or opts.get("steamid") or "").strip()
            if not query:
                return (False, "Provide 'player' or 'steamid' when enabling player lock")
            pl = self.overlay.resolve_player(query)
            if pl is None:
                return (False, f"Player not found: {query}")
            target_sid = str(pl.get("steamid", ""))

        if ov_updates:
            _, errs = self.overlay.apply_settings(ov_updates)
            if errs:
                return (False, "; ".join(errs))

        self.overlay.set_player_lock(
            enabled and bool(target_sid),
            target_sid,
            float(self.overlay.cfg["player_lock_delay"]),
            self.overlay.cfg["player_lock_round_lead"],
            save_skip=bool(self.overlay.cfg["player_lock_save_skip"]),
            enemy_save_skip=bool(self.overlay.cfg["player_lock_enemy_save_skip"]),
            halftime_skip=bool(self.overlay.cfg["halftime_skip"]),
            kill_lead=int(self.overlay.cfg["player_lock_kill_lead"]),
            death_lead=int(self.overlay.cfg["player_lock_death_lead"]),
        )
        self.overlay.settings_win.refresh_state()
        return (True, "")

    def _build_status_payload(self) -> dict:
        sync = self._read_sync_state()
        gsi_ok = sync.gsi_fresh
        activity = sync.activity
        gsi_phase_ends_in = sync.gsi_phase_ends_in

        returned_to_menu = bool(
            self._ever_watched_current_demo
            and self._watch_state == "connected"
            and gsi_ok
            and activity == "menu"
        )

        cs_rect = find_cs2_client_rect()
        overlay_visible = bool(
            self.overlay is not None
            and (self.overlay.isVisible() or any(c.isVisible() for c in self.overlay._hud_overlays()))
        )

        status: dict = {
            "ok": True,
            "version": self._app_version or "dev",
            "launcher": {
                "watch_state": self._watch_state,
                "status_text": self._status_full_text,
                "parsing": bool(self.drop_banner._parsing),
                "parse_progress": int(self.drop_banner._progress) if self.drop_banner._parsing else (100 if self._ready_assets else 0),
                "parse_error": self._last_parse_error,
                "demo_ready": self._ready_assets is not None,
                "demo_path": str(self._ready_input_path) if self._ready_input_path else None,
                "raw_demo_path": str(self._ready_raw_dem) if self._ready_raw_dem else None,
                "cache_json_path": (
                    str(self._ready_cache_json)
                    if (self._ready_cache_json is not None and self._ready_cache_json.is_file())
                    else None
                ),
                "overlay_visible": overlay_visible,
                "window_visible": bool(self.isVisible()),
                "window_minimized": bool(self.isMinimized()),
                "pending_watch": self._pending_remote_watch is not None,
                "returned_to_menu_after_watch": returned_to_menu,
            },
            "cs2": {
                "running": _is_cs2_running_cached(),
                "gsi_connected": bool(gsi_ok),
                "netcon_connected": bool(sync.netcon_connected),
                "activity": activity,
                "gsi_phase": sync.gsi_phase,
                "gsi_phase_ends_in": round(float(gsi_phase_ends_in), 2) if gsi_phase_ends_in >= 0.0 else None,
                "observed_steamid": sync.observed_steamid,
                "window": (
                    {
                        "x": int(cs_rect[0]),
                        "y": int(cs_rect[1]),
                        "width": int(cs_rect[2]),
                        "height": int(cs_rect[3]),
                        "focused": bool(cs_rect[4]),
                    }
                    if cs_rect
                    else None
                ),
            },
        }

        if self.overlay is not None:
            snap = self.overlay.get_status_snapshot()
            if returned_to_menu:
                snap["playback"]["match_ended"] = True
            status.update(snap)
        elif self._ready_assets is not None:
            data = self._ready_assets[0]
            status["demo"] = {
                "is_preview": False,
                "map_name": str(data.get("overview", {}).get("map_name", "")),
                "tickrate": float(data.get("tickrate", 64)),
                "total_rounds": len(data.get("rounds", [])),
                "has_voice": bool(data.get("has_voice", False)),
                "has_keystrokes": bool(data.get("has_keystrokes", False)),
                "players": [
                    {
                        "idx": int(p.get("idx", 0)),
                        "name": str(p.get("name", "")),
                        "steamid": str(p.get("steamid", "")),
                        "init_team": int(p.get("init_team", 0)),
                    }
                    for p in data.get("players", [])
                ],
            }
        else:
            status["demo"] = None
        if self.overlay is None:
            for key in ("playback", "player_lock", "voice"):
                status[key] = None
        web_srv = self.web_overlay_server
        status["web_overlay"] = {
            "running": web_srv is not None,
            "url": self._configured_web_overlay_url(),
            "clients": web_srv.client_count() if web_srv is not None else 0,
        }
        return status

    def _emit_parse_event(self, parsing: bool, progress: int, error: str | None = None):
        if not hasattr(self, "event_bus"):
            return
        self.event_bus.publish(
            "parse_progress",
            {
                "parsing": bool(parsing),
                "progress": int(progress),
                "demo_path": str(self._ready_input_path) if self._ready_input_path else None,
                "demo_ready": self._ready_assets is not None,
                "error": error,
            },
        )

    def _emit_settings_changed(self):
        if not hasattr(self, "event_bus") or not self.event_bus.has_ever_subscribed():
            return
        payload = self._current_settings_payload()
        self.event_bus.publish(
            "settings_changed",
            {"launcher": payload["launcher"], "overlay": payload["overlay"]},
        )

    def _emit_telemetry_events(self):
        if not hasattr(self, "event_bus") or not self.event_bus.has_ever_subscribed():
            self._event_prev.clear()
            return
        status = self._build_status_payload()
        cs2 = status["cs2"]
        launcher = status["launcher"]
        pb = status["playback"]
        wo = status["web_overlay"]

        cs2_state = {
            "watch_state": launcher["watch_state"],
            "running": cs2["running"],
            "gsi_connected": cs2["gsi_connected"],
            "netcon_connected": cs2["netcon_connected"],
            "activity": cs2["activity"],
            "gsi_phase": cs2["gsi_phase"],
            "returned_to_menu_after_watch": launcher["returned_to_menu_after_watch"],
        }
        cur_round = pb["round"] if pb is not None else None
        cur_pov = pb["pov_steamid"] if pb is not None else None
        cur_skip = pb["active_skip"] if pb is not None else None
        cur_skip_key = (cur_skip["mode"], cur_skip["target_tick"]) if cur_skip is not None else None
        cur_match_ended = bool(pb["match_ended"]) if pb is not None else bool(launcher["returned_to_menu_after_watch"])
        cur_wo_clients = int(wo["clients"])

        if not self._event_prev:
            self._event_prev = {
                "cs2_state": cs2_state,
                "round": cur_round,
                "pov": cur_pov,
                "skip_key": cur_skip_key,
                "match_ended": cur_match_ended,
                "wo_clients": cur_wo_clients,
            }
            return

        if cs2_state != self._event_prev.get("cs2_state"):
            self._event_prev["cs2_state"] = cs2_state
            self.event_bus.publish("cs2_state", cs2_state)

        if pb is not None and cur_round != self._event_prev.get("round"):
            self._event_prev["round"] = cur_round
            self.event_bus.publish(
                "round_changed",
                {
                    "round": cur_round,
                    "total_rounds": pb["total_rounds"],
                    "tick": pb["tick"],
                    "round_start_tick": pb["round_start_tick"],
                    "round_end_tick": pb["round_end_tick"],
                },
            )

        if pb is not None and cur_pov != self._event_prev.get("pov"):
            self._event_prev["pov"] = cur_pov
            self.event_bus.publish(
                "pov_changed",
                {
                    "pov_idx": pb["pov_idx"],
                    "pov_steamid": pb["pov_steamid"],
                    "pov_name": pb["pov_name"],
                    "pov_team": pb["pov_team"],
                    "pov_alive": pb["pov_alive"],
                },
            )

        prev_skip_key = self._event_prev.get("skip_key")
        if cur_skip_key != prev_skip_key:
            self._event_prev["skip_key"] = cur_skip_key
            if cur_skip is not None:
                self.event_bus.publish("skip_started", {"active_skip": cur_skip})
            elif prev_skip_key is not None:
                self.event_bus.publish("skip_ended", {"previous_mode": prev_skip_key[0]})

        prev_ended = bool(self._event_prev.get("match_ended"))
        if cur_match_ended != prev_ended:
            self._event_prev["match_ended"] = cur_match_ended
            if cur_match_ended:
                self.event_bus.publish(
                    "match_ended",
                    {
                        "tick": pb["tick"] if pb is not None else None,
                        "round": pb["round"] if pb is not None else None,
                        "total_rounds": pb["total_rounds"] if pb is not None else None,
                        "returned_to_menu_after_watch": launcher["returned_to_menu_after_watch"],
                    },
                )

        if cur_wo_clients != self._event_prev.get("wo_clients"):
            self._event_prev["wo_clients"] = cur_wo_clients
            self.event_bus.publish("web_overlay_clients", wo)

    def _reset_hud_layout(self):
        if self.overlay is not None:
            self.overlay.reset_hud_layout()
        else:
            ov_cfg = load_overlay_cfg_file()
            ov_cfg.update(DEFAULT_HUD_LAYOUT_CFG)
            save_overlay_cfg_file(ov_cfg)
        self._emit_settings_changed()

    def _reset_all_settings(self, include_launcher: bool = False):
        if self.overlay is not None:
            self.overlay.reset_all_settings()
        else:
            defaults = dict(DEFAULT_OVERLAY_CFG)
            if hasattr(self, "_set_web_overlay_port"):
                if not self._set_web_overlay_port(int(defaults["web_overlay_port"])):
                    defaults["web_overlay_port"] = int(getattr(self, "_web_overlay_port", WEB_OVERLAY_PORT))
            save_overlay_cfg_file(defaults)
            self.netcon.set_auto_hide_radar(bool(DEFAULT_OVERLAY_CFG["radar_enabled"]))
        if include_launcher:
            self.chk_insecure.blockSignals(True)
            self.chk_insecure.setChecked(True)
            self.chk_insecure.blockSignals(False)
            self._save_launcher_cfg("insecure", True)
            if self._allow_extra_args:
                self.args_edit.blockSignals(True)
                self.args_edit.setText("")
                self.args_edit.blockSignals(False)
                self._save_launcher_cfg("extra_args", "")
        self._emit_settings_changed()

    def _build_demo_rounds_payload(self) -> tuple[int, dict]:
        if self._ready_assets is None:
            return _api_error(409, _NO_DEMO_MSG)
        data = self._ready_assets[0]
        rounds = data.get("rounds", [])
        round_facts = data.get("round_facts", [])
        items: list[dict] = []
        for ri, r in enumerate(rounds):
            rf = round_facts[ri] if ri < len(round_facts) and isinstance(round_facts[ri], dict) else {}
            nrs = r.get("next_round_start_tick")
            plant_tick = rf.get("plant_tick")
            items.append(
                {
                    "round": ri + 1,
                    "start_tick": int(r.get("start_tick", 0)),
                    "freeze_end_tick": int(r.get("freeze_end_tick", 0)),
                    "end_tick": int(r.get("end_tick", 0)),
                    "next_round_start_tick": int(nrs) if nrs is not None else None,
                    "winner": int(rf.get("winner", 0)),
                    "reason": str(rf.get("reason", "unknown")),
                    "plant_tick": int(plant_tick) if plant_tick is not None else None,
                    "ct_alive_end": int(rf.get("ct_end", 0)),
                    "t_alive_end": int(rf.get("t_end", 0)),
                }
            )
        return (
            200,
            {
                "ok": True,
                "map_name": str(data.get("overview", {}).get("map_name", "")),
                "tickrate": float(data.get("tickrate", 64.0)),
                "total_rounds": len(items),
                "rounds": items,
            },
        )

    def _build_demo_kills_payload(self, query: dict) -> tuple[int, dict]:
        if self._ready_assets is None:
            return _api_error(409, _NO_DEMO_MSG)
        data = self._ready_assets[0]
        rounds = data.get("rounds", [])
        players_by_idx = {int(p.get("idx", 0)): p for p in data.get("players", [])}

        player_filter_idx: int | None = None
        player_q = str(query.get("player") or "").strip()
        if player_q:
            matched = _resolve_demo_player(data, player_q)
            if matched is None:
                return _api_error(404, f"Player not found: {player_q}")
            player_filter_idx = int(matched.get("idx", 0))

        round_filter: int | None = None
        if "round" in query and str(query["round"]).strip() != "":
            try:
                round_filter = int(query["round"])
            except (TypeError, ValueError):
                return _api_error(400, "'round' must be an integer")
            if round_filter < 1:
                return _api_error(400, "'round' must be >= 1")

        raw_kill_events = data.get("kill_events")
        entries: list[tuple[int, int, int | None]] = []
        if isinstance(raw_kill_events, list) and any(raw_kill_events):
            for a_idx, evs in enumerate(raw_kill_events):
                if player_filter_idx is not None and a_idx != player_filter_idx:
                    continue
                for ev in evs:
                    if isinstance(ev, (list, tuple)) and len(ev) >= 2:
                        entries.append((int(ev[0]), a_idx, int(ev[1])))
        else:
            for a_idx, tick_list in enumerate(data.get("kills", [])):
                if player_filter_idx is not None and a_idx != player_filter_idx:
                    continue
                for t in tick_list:
                    entries.append((int(t), a_idx, None))

        entries.sort(key=lambda item: (item[0], item[1], -1 if item[2] is None else item[2]))
        kills_out: list[dict] = []
        by_round: dict[str, int] = {}
        for tick, a_idx, v_idx in entries:
            r_num = _tick_to_round_num(rounds, tick)
            if round_filter is not None and r_num != round_filter:
                continue
            att = players_by_idx.get(a_idx, {})
            vic = players_by_idx.get(v_idx, {}) if v_idx is not None else {}
            if r_num is not None:
                rk = str(r_num)
                by_round[rk] = by_round.get(rk, 0) + 1
            kills_out.append(
                {
                    "index": len(kills_out) + 1,
                    "tick": tick,
                    "round": r_num,
                    "attacker_idx": a_idx,
                    "attacker_name": str(att.get("name", "")),
                    "attacker_steamid": str(att.get("steamid", "")),
                    "victim_idx": v_idx,
                    "victim_name": str(vic.get("name", "")) if v_idx is not None else None,
                    "victim_steamid": str(vic.get("steamid", "")) if v_idx is not None else None,
                }
            )

        return (
            200,
            {
                "ok": True,
                "total_kills": len(kills_out),
                "by_round": by_round,
                "kills": kills_out,
            },
        )

    def _dispatch_api_request(self, method: str, path: str, query: dict, payload: dict) -> tuple[int, dict]:
        if path == "/status" and method == "GET":
            return (200, self._build_status_payload())

        if path == "/demo/rounds" and method == "GET":
            return self._build_demo_rounds_payload()

        if path == "/demo/kills" and method == "GET":
            return self._build_demo_kills_payload(query)

        if path == "/settings":
            if method == "GET":
                return (200, self._current_settings_payload())
            if method in ("POST", "PATCH", "PUT"):
                return self._apply_settings_payload(payload)
            return _api_error(405, f"Method {method} not allowed on /settings")

        if path == "/settings/reset_layout" and method == "POST":
            self._reset_hud_layout()
            return (200, self._current_settings_payload())

        if path == "/settings/reset" and method == "POST":
            if "launcher" in payload and not isinstance(payload["launcher"], bool):
                return _api_error(400, "'launcher' must be a boolean")
            self._reset_all_settings(include_launcher=bool(payload.get("launcher", False)))
            return (200, self._current_settings_payload())

        if path == "/presets":
            if method == "GET":
                return (200, {"ok": True, "presets": _load_presets()})
            if method == "POST":
                name = _validate_preset_name(payload.get("name"))
                if name is None:
                    return _api_error(
                        400,
                        "Invalid 'name' (1-64 chars: letters, digits, space, '_', '.', '-')",
                    )
                raw_settings = payload.get("settings")
                if raw_settings is None:
                    cur = self._current_settings_payload()
                    launcher_entry: dict[str, object] = {
                        "insecure": bool(cur["launcher"].get("insecure", True)),
                        "language": str(cur["launcher"].get("language", "en")),
                    }
                    if self._allow_extra_args:
                        launcher_entry["extra_args"] = str(cur["launcher"].get("extra_args", ""))
                    entry = {
                        "launcher": launcher_entry,
                        "overlay": dict(cur["overlay"]),
                    }
                else:
                    cur_ov_cfg = self.overlay.cfg if self.overlay is not None else load_overlay_cfg_file()
                    clean_launcher, clean_overlay, err = self._validate_settings_payload(
                        raw_settings, current_overlay_cfg=cur_ov_cfg
                    )
                    if err is not None:
                        return err
                    if "extra_args" in clean_launcher and not self._allow_extra_args:
                        return _api_error(
                            403,
                            'Modifying extra_args via API is disabled. Set "allow_extra_args": true in launcher_config.json and restart TruePOV to enable.',
                        )
                    entry = {}
                    if clean_launcher:
                        entry["launcher"] = clean_launcher
                    if clean_overlay:
                        entry["overlay"] = clean_overlay
                presets = _load_presets()
                presets[name] = entry
                _save_presets(presets)
                return (200, {"ok": True, "name": name, "preset": entry})
            return _api_error(405, f"Method {method} not allowed on /presets")

        if path.startswith("/presets/"):
            rest = path[len("/presets/") :]
            if rest.endswith("/apply") and "/" not in rest[: -len("/apply")]:
                if method != "POST":
                    return _api_error(405, f"Method {method} not allowed on {path}")
                raw_name = urllib.parse.unquote(rest[: -len("/apply")])
                return self._apply_named_preset(raw_name)
            if rest and "/" not in rest:
                if method != "DELETE":
                    return _api_error(405, f"Method {method} not allowed on {path}")
                name = urllib.parse.unquote(rest)
                presets = _load_presets()
                if name not in presets:
                    return _api_error(404, f"Preset not found: {name}")
                del presets[name]
                _save_presets(presets)
                return (200, {"ok": True, "deleted": name})
            return _api_error(404, f"Unknown endpoint: {method} {path}")

        if path == "/control" and method == "POST":
            return self._handle_control_action(payload)

        return _api_error(404, f"Unknown endpoint: {method} {path}")

    def _apply_named_preset(self, raw_name: str) -> tuple[int, dict]:
        name = str(raw_name or "").strip()
        if not name:
            return _api_error(400, "Missing preset 'name'")
        presets = _load_presets()
        if name not in presets:
            return _api_error(404, f"Preset not found: {name}")
        code, body = self._apply_settings_payload(presets[name], allow_unchanged_extra_args=True)
        if code != 200:
            return (code, body)
        return (200, {"ok": True, "name": name, **body})

    def _handle_control_action(self, payload: dict) -> tuple[int, dict]:
        action = str(payload.get("action") or "").strip()
        if not action:
            return _api_error(400, "Missing 'action'")

        handlers = {
            "load": self._ctl_load,
            "watch": self._ctl_watch,
            "lock_player": self._ctl_lock_player,
            "spec_player": self._ctl_spec_player,
            "jump_round": self._ctl_jump_round,
            "jump_kill": self._ctl_jump_kill,
            "jump_death": self._ctl_jump_death,
            "jump_tick": self._ctl_jump_tick,
            "pause": self._ctl_pause_resume,
            "resume": self._ctl_pause_resume,
            "timescale": self._ctl_timescale,
            "set_enemies": self._ctl_enemies,
            "toggle_enemies": self._ctl_enemies,
            "set_edit_mode": self._ctl_edit_mode,
            "toggle_edit_mode": self._ctl_edit_mode,
            "voice": self._ctl_voice,
            "cancel_skip": self._ctl_cancel_skip,
            "skip_now": self._ctl_skip_now,
            "reset_layout": self._ctl_reset_layout,
            "reset_settings": self._ctl_reset_settings,
            "apply_preset": self._ctl_apply_preset,
            "netcon": self._ctl_netcon,
            "disconnect": self._ctl_exit_cs2,
            "quit_cs2": self._ctl_exit_cs2,
            "focus": self._ctl_focus,
            "restore": self._ctl_focus,
            "minimize": self._ctl_minimize,
            "quit": self._ctl_quit,
        }
        handler = handlers.get(action)
        if handler is None:
            renamed_actions = {
                "set_calib": "set_edit_mode",
                "toggle_calib": "toggle_edit_mode",
            }
            if action in renamed_actions:
                return _api_error(400, f"Action '{action}' was renamed to '{renamed_actions[action]}'.")
            return _api_error(400, f"Unknown action: {action}")
        return handler(action, payload)

    @staticmethod
    def _make_pending_watch(lock_q, minimize: bool) -> dict:
        return {"lock_player": str(lock_q).strip() if lock_q else None, "minimize": minimize}

    def _bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _release_spec_lock(self):
        if self.overlay is not None and self.overlay._lock_enabled:
            self.netcon.send_cmd("spec_lock_to_accountid 0")

    def _require_demo_overlay(self) -> tuple[int, dict] | None:
        if not self._ensure_overlay_for_ready_demo() or self.overlay is None:
            return _api_error(409, _NO_DEMO_MSG)
        return None

    def _require_settings_overlay(self) -> tuple[int, dict] | None:
        if not self._ensure_overlay_for_settings() or self.overlay is None:
            return _api_error(409, _NO_OVERLAY_MSG)
        return None

    def _ctl_load(self, action: str, payload: dict) -> tuple[int, dict]:
        demo_raw = payload.get("demo")
        if not isinstance(demo_raw, str) or not demo_raw.strip():
            return _api_error(400, "Missing 'demo' path")
        for bkey in ("watch", "minimize", "focus"):
            if bkey in payload and not isinstance(payload[bkey], bool):
                return _api_error(400, f"'{bkey}' must be a boolean")
        p = Path(demo_raw)
        if not p.exists() or not p.is_file():
            return _api_error(404, f"Demo file not found: {demo_raw}")
        if not _is_demo_filename(p.name):
            return _api_error(400, "Unsupported file type (expected .dem, .dem.zst, or .zip)")
        watch = bool(payload.get("watch", False))
        minimize = bool(payload.get("minimize", False))
        focus = bool(payload.get("focus", True))
        lock_q = str(payload.get("lock_player") or "").strip() or None
        self._pending_remote_watch = self._make_pending_watch(lock_q, minimize) if watch else None
        self._pending_remote_lock = None if watch else lock_q
        self.load_demo(p, from_remote=True)
        if minimize:
            self.showMinimized()
        elif not watch and focus:
            self._bring_to_front()
        return (200, {"ok": True, "action": "load", "demo": str(p), "queued_watch": watch})

    def _ctl_watch(self, action: str, payload: dict) -> tuple[int, dict]:
        prep = self._prepare_api_watch(payload)
        if isinstance(prep, tuple):
            return prep
        ok, detail = self._execute_watch_stage(
            prep["raw_dem"],
            prep["cs2_dir"],
            prep["radar_on"],
            prep["insecure"],
            prep["extra_args"],
            expected_gen=prep["gen"],
        )
        applied = self._on_watch_finished(prep["gen"], ok, detail)
        if applied is False:
            return _api_error(409, "Watch cancelled")
        if not ok:
            return _api_error(409, detail)
        return (200, {"ok": True, "action": "watch", "mode": detail})

    def _ctl_lock_player(self, action: str, payload: dict) -> tuple[int, dict]:
        ok, err = self._apply_remote_lock(payload)
        if not ok:
            if err == _NO_DEMO_MSG:
                status_code = 409
            elif err.startswith("Player not found"):
                status_code = 404
            else:
                status_code = 400
            return _api_error(status_code, err)
        return (200, {"ok": True, "player_lock": self.overlay.get_status_snapshot()["player_lock"]})

    @staticmethod
    def _parse_strict_int(raw) -> int | None:
        if isinstance(raw, bool) or isinstance(raw, float):
            return None
        if isinstance(raw, int):
            return raw
        if isinstance(raw, str):
            s = raw.strip()
            if s and len(s) <= 20 and (s.isascii() and (s.isdigit() or (s[0] in ("+", "-") and s[1:].isdigit()))):
                return int(s)
        return None

    def _ctl_jump_round(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        if "round" in payload:
            r_num = LauncherApiMixin._parse_strict_int(payload["round"])
            if r_num is None:
                return _api_error(400, "'round' must be an integer")
            res = self.overlay.jump_to_round(r_num)
        else:
            delta = LauncherApiMixin._parse_strict_int(payload.get("delta", 1))
            if delta is None:
                return _api_error(400, "'delta' must be an integer")
            if delta == 0:
                return _api_error(400, "'delta' must be non-zero")
            res = self.overlay.jump_locked_round(delta)
        if res is None:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                return _api_error(409, _NETCON_DISCONNECTED_MSG)
            if st == "at_first":
                return _api_error(409, "Already at first round")
            if st == "at_last":
                return _api_error(409, "Already at last round")
            return _api_error(409, "Demo has no rounds")
        self.overlay.settings_win.refresh_info()
        return (200, {"ok": True, "round": res[0], "total_rounds": res[1]})

    def _ctl_spec_player(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        query = str(payload.get("player") or payload.get("steamid") or "").strip()
        if not query:
            return _api_error(400, "Missing 'player' or 'steamid'")
        pl, err_code = self.overlay.spectate_player(query)
        if pl is None:
            if err_code == "not_found":
                return _api_error(404, f"Player not found: {query}")
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (
            200,
            {
                "ok": True,
                "action": "spec_player",
                "player": {
                    "idx": int(pl["idx"]),
                    "name": str(pl["name"]),
                    "steamid": str(pl["steamid"]),
                    "init_team": int(pl.get("init_team", 0)),
                },
            },
        )

    def _ctl_jump_kill(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        if "kill" in payload:
            k_num = LauncherApiMixin._parse_strict_int(payload["kill"])
            if k_num is None:
                return _api_error(400, "'kill' must be an integer")
            res = self.overlay.jump_to_locked_kill(k_num)
        else:
            delta = LauncherApiMixin._parse_strict_int(payload.get("delta", 1))
            if delta is None:
                return _api_error(400, "'delta' must be an integer")
            if delta == 0:
                return _api_error(400, "'delta' must be non-zero")
            res = self.overlay.jump_locked_kill(delta)
        if res is None:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                return _api_error(409, _NETCON_DISCONNECTED_MSG)
            return _api_error(409, "No matching kill available (check player lock)")
        self.overlay.settings_win.refresh_info()
        return (200, {"ok": True, "kill": res[0], "total_kills": res[1]})

    def _ctl_jump_death(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        if "death" in payload:
            d_num = LauncherApiMixin._parse_strict_int(payload["death"])
            if d_num is None:
                return _api_error(400, "'death' must be an integer")
            res = self.overlay.jump_to_locked_death(d_num)
        else:
            delta = LauncherApiMixin._parse_strict_int(payload.get("delta", 1))
            if delta is None:
                return _api_error(400, "'delta' must be an integer")
            if delta == 0:
                return _api_error(400, "'delta' must be non-zero")
            res = self.overlay.jump_locked_death(delta)
        if res is None:
            st = getattr(self.overlay, "_last_jump_status", "")
            if st == "disconnected":
                return _api_error(409, _NETCON_DISCONNECTED_MSG)
            return _api_error(409, "No matching death available (check player lock)")
        self.overlay.settings_win.refresh_info()
        return (200, {"ok": True, "death": res[0], "total_deaths": res[1]})

    def _ctl_jump_tick(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_demo_overlay()
        if err is not None:
            return err
        tick = LauncherApiMixin._parse_strict_int(payload.get("tick"))
        if tick is None:
            return _api_error(400, "'tick' must be an integer")
        if tick < 1:
            return _api_error(400, "'tick' must be >= 1")
        if not self.overlay._jump_locked_to(tick):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        self.overlay._lock_last_kill_idx = None
        self.overlay._lock_last_death_idx = None
        self.overlay._on_manual_seek(tick)
        if hasattr(self.overlay, "settings_win"):
            self.overlay.settings_win.refresh_info()
        return (200, {"ok": True, "tick": tick})

    def _ctl_pause_resume(self, action: str, payload: dict) -> tuple[int, dict]:
        cmd = "demo_pause" if action == "pause" else "demo_resume"
        if not self.netcon.send_cmd(cmd):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        overlay = self.overlay
        if action == "resume" and overlay is not None and getattr(overlay, "_lock_final_paused", False):
            overlay._lock_final_paused = False
            overlay._lock_final_pause_cancelled = True
        r_info = overlay.current_round_info() if overlay is not None else None
        return (
            200,
            {
                "ok": True,
                "action": action,
                "tick": int(round(overlay._exact_tick)) if overlay is not None else None,
                "round": r_info[0] if r_info else None,
            },
        )

    def _ctl_timescale(self, action: str, payload: dict) -> tuple[int, dict]:
        raw_val = payload.get("value")
        if isinstance(raw_val, bool):
            return _api_error(400, "'value' must be a finite number")
        try:
            val = float(raw_val)
        except (TypeError, ValueError):
            return _api_error(400, "'value' must be a finite number")
        if not math.isfinite(val):
            return _api_error(400, "'value' must be a finite number")
        if val < 0.1 or val > 10.0:
            return _api_error(400, "'value' must be between 0.1 and 10.0")
        if not self.netcon.send_cmd(f"demo_timescale {val:g}"):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "value": val})

    def _ctl_enemies(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_settings_overlay()
        if err is not None:
            return err
        if action == "set_enemies":
            if "visible" not in payload or not isinstance(payload["visible"], bool):
                return _api_error(400, "'visible' must be a boolean")
            self.overlay.pov_mode = not bool(payload["visible"])
        else:
            self.overlay.pov_mode = not self.overlay.pov_mode
        self.overlay.settings_win.refresh_labels()
        self.overlay.update()
        return (200, {"ok": True, "enemies_visible": not self.overlay.pov_mode})

    def _ctl_edit_mode(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_settings_overlay()
        if err is not None:
            return err
        if action == "set_edit_mode":
            if "enabled" not in payload or not isinstance(payload["enabled"], bool):
                return _api_error(400, "'enabled' must be a boolean")
            if bool(payload["enabled"]) != bool(self.overlay.edit_mode):
                self.overlay._toggle_edit_mode()
        else:
            self.overlay._toggle_edit_mode()
        self._sync_settings_btn_state()
        return (200, {"ok": True, "edit_mode": bool(self.overlay.edit_mode)})

    def _ctl_voice(self, action: str, payload: dict) -> tuple[int, dict]:
        err = self._require_settings_overlay()
        if err is not None:
            return err
        if "clear_mixer" in payload and not isinstance(payload["clear_mixer"], bool):
            return _api_error(400, "'clear_mixer' must be a boolean")

        cfg_updates = {dst_k: payload[src_k] for src_k, dst_k in _REMOTE_VOICE_SETTING_KEYS if src_k in payload}
        if cfg_updates:
            _, pre_errs = validate_overlay_cfg_updates(cfg_updates, current_cfg=getattr(self.overlay, "cfg", None))
            if pre_errs:
                return _api_validation_error(pre_errs)

        player_ops: list[tuple[str, bool | None, bool | None]] = []
        for key, mute, solo in (
            ("mute", True, None),
            ("unmute", False, None),
            ("solo", None, True),
            ("unsolo", None, False),
        ):
            player_ops.extend((q, mute, solo) for q in _as_str_list(payload.get(key)))
        for q, _, _ in player_ops:
            if self.overlay.resolve_player(q) is None:
                return _api_error(404, f"Player not found: {q}")

        if cfg_updates:
            _, errs = self.overlay.apply_settings(cfg_updates)
            if errs:
                return _api_validation_error(errs)
        if payload.get("clear_mixer"):
            self.overlay.clear_voice_mixer()
        for q, m, s in player_ops:
            self.overlay.set_voice_player_state(q, mute=m, solo=s)
        return (200, {"ok": True, "voice": self.overlay.get_status_snapshot()["voice"]})

    def _ctl_cancel_skip(self, action: str, payload: dict) -> tuple[int, dict]:
        if self.overlay is None:
            return _api_error(409, _NO_OVERLAY_MSG)
        cancelled = self.overlay.cancel_active_skip()
        return (200, {"ok": True, "cancelled": cancelled})

    def _ctl_skip_now(self, action: str, payload: dict) -> tuple[int, dict]:
        if self.overlay is None:
            return _api_error(409, _NO_OVERLAY_MSG)
        active_skip = (
            self.overlay._get_active_skip_state()
            if hasattr(self.overlay, "_get_active_skip_state")
            else self.overlay.skip_banner_overlay.active_skip
        )
        has_active = active_skip is not None or self.overlay._get_active_death_skip() is not None
        if not has_active:
            return (200, {"ok": True, "skipped": False})
        if not self.overlay.skip_death_wait_now():
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "skipped": True})

    def _ctl_reset_layout(self, action: str, payload: dict) -> tuple[int, dict]:
        self._reset_hud_layout()
        return (200, self._current_settings_payload())

    def _ctl_reset_settings(self, action: str, payload: dict) -> tuple[int, dict]:
        if "launcher" in payload and not isinstance(payload["launcher"], bool):
            return _api_error(400, "'launcher' must be a boolean")
        self._reset_all_settings(include_launcher=bool(payload.get("launcher", False)))
        return (200, self._current_settings_payload())

    def _ctl_apply_preset(self, action: str, payload: dict) -> tuple[int, dict]:
        return self._apply_named_preset(str(payload.get("name") or ""))

    def _ctl_netcon(self, action: str, payload: dict) -> tuple[int, dict]:
        if not self._allow_raw_netcon:
            return _api_error(
                403,
                'Raw netcon is disabled. Set "allow_raw_netcon": true in launcher_config.json and restart TruePOV to enable.',
            )
        cmd = str(payload.get("cmd") or "").strip()
        if not cmd:
            return _api_error(400, "Missing 'cmd'")
        if not self.netcon.send_cmd(cmd):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "cmd": cmd})

    def _ctl_exit_cs2(self, action: str, payload: dict) -> tuple[int, dict]:
        self._release_spec_lock()
        self.netcon.restore_radar()
        self.netcon.restore_voice()
        if not self.netcon.send_cmd("disconnect" if action == "disconnect" else "quit"):
            return _api_error(409, _NETCON_DISCONNECTED_MSG)
        return (200, {"ok": True, "action": action})

    def _ctl_focus(self, action: str, payload: dict) -> tuple[int, dict]:
        self._bring_to_front()
        return (200, {"ok": True, "action": action})

    def _ctl_minimize(self, action: str, payload: dict) -> tuple[int, dict]:
        self.showMinimized()
        return (200, {"ok": True, "action": "minimize"})

    def _ctl_quit(self, action: str, payload: dict) -> tuple[int, dict]:
        QTimer.singleShot(50, self.close)
        return (200, {"ok": True, "action": "quit"})
