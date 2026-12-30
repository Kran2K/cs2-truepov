from __future__ import annotations

import argparse
import ast
import difflib
import re
import sys
from pathlib import Path
from typing import assert_never

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools import web_overlay_server as _web_overlay
from truepov import config as _ov_cfg
from truepov import i18n as _i18n

LAUNCHER_PATH = ROOT_DIR / "truepov" / "launcher_api.py"
HTTP_SERVER_PATH = ROOT_DIR / "truepov" / "http_server.py"
OPENAPI_PATH = ROOT_DIR / "openapi.yaml"

_YAML_RESERVED = {
    "true",
    "false",
    "null",
    "yes",
    "no",
    "on",
    "off",
    "y",
    "n",
    "~",
    ".nan",
    ".inf",
    "-.inf",
    "+.inf",
    "...",
    "---",
}
_NUMERIC_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
_PLAIN_SAFE_RE = re.compile(r"^[A-Za-z0-9_./-]+$")

_SCALAR_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>TruePOV Local HTTP API</title>
    <link rel="icon" href="../assets/favicon.ico" sizes="any" />
    <link rel="icon" type="image/png" href="../assets/icon.png" />
    <style>
      body { margin: 0; padding: 0; background: #0f0f0f; }
      .tp-bar {
        position: sticky;
        top: 0;
        z-index: 1000;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        height: 44px;
        padding: 0 18px;
        background: #14161a;
        border-bottom: 1px solid #262a33;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        font-size: 13px;
      }
      .tp-bar a {
        color: #c8d1dc;
        text-decoration: none;
        display: inline-flex;
        align-items: center;
        gap: 8px;
      }
      .tp-bar a:hover { color: #ffffff; }
      .tp-brand { font-weight: 600; color: #f0f4f8 !important; }
      .tp-links { display: flex; align-items: center; gap: 16px; }
    </style>
  </head>
  <body>
    <nav class="tp-bar" aria-label="TruePOV Docs">
      <a class="tp-brand" href="../">
        <img src="../assets/icon.png" alt="" width="18" height="18" />
        <span>&larr; truepov.app</span>
      </a>
      <div class="tp-links">
        <a href="./openapi.yaml">openapi.yaml</a>
        <a href="https://github.com/Kran2K/cs2-truepov">GitHub</a>
      </div>
    </nav>
    <script
      id="api-reference"
      data-url="./openapi.yaml"
      data-configuration='{"theme":"kepler","darkMode":true}'
    ></script>
    <script src="https://cdn.jsdelivr.net/npm/@scalar/api-reference@1"></script>
  </body>
</html>
"""


def _extract_launcher_routes_and_actions(
    launcher_path: Path, http_server_path: Path | None = None
) -> tuple[list[str], list[str]]:
    tree = ast.parse(launcher_path.read_text(encoding="utf-8"), filename=str(launcher_path))
    routes: list[str] = []
    actions: list[str] = []

    def _add_route(r: str) -> None:
        if r not in routes:
            routes.append(r)

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_dispatch_api_request":
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Compare)
                    and isinstance(sub.left, ast.Name)
                    and sub.left.id == "path"
                    and len(sub.ops) == 1
                    and isinstance(sub.ops[0], ast.Eq)
                    and isinstance(sub.comparators[0], ast.Constant)
                    and isinstance(sub.comparators[0].value, str)
                ):
                    _add_route(sub.comparators[0].value)
                elif (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and isinstance(sub.func.value, ast.Name)
                    and sub.func.value.id == "path"
                    and sub.func.attr == "startswith"
                    and len(sub.args) == 1
                    and isinstance(sub.args[0], ast.Constant)
                    and sub.args[0].value == "/presets/"
                ):
                    _add_route("/presets/{name}/apply")
                    _add_route("/presets/{name}")
        elif isinstance(node, ast.FunctionDef) and node.name == "_handle_control_action":
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and stmt.targets[0].id == "handlers"
                    and isinstance(stmt.value, ast.Dict)
                ):
                    for k_node in stmt.value.keys:
                        if isinstance(k_node, ast.Constant) and isinstance(k_node.value, str):
                            actions.append(k_node.value)

    if http_server_path is not None and http_server_path.is_file():
        http_tree = ast.parse(http_server_path.read_text(encoding="utf-8"), filename=str(http_server_path))
        for node in ast.walk(http_tree):
            if isinstance(node, ast.FunctionDef) and node.name == "do_GET":
                for sub in ast.walk(node):
                    if (
                        isinstance(sub, ast.Compare)
                        and isinstance(sub.left, ast.Name)
                        and sub.left.id == "req_path"
                        and len(sub.ops) == 1
                        and isinstance(sub.ops[0], ast.Eq)
                        and isinstance(sub.comparators[0], ast.Constant)
                        and isinstance(sub.comparators[0].value, str)
                    ):
                        _add_route(sub.comparators[0].value)

    if not routes:
        raise RuntimeError("Could not extract routes from _dispatch_api_request")
    if not actions:
        raise RuntimeError("Could not extract actions from _handle_control_action")
    return (routes, actions)


def _format_num(val: float | int) -> float | int:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    f = float(val)
    return round(f, 6) if abs(f - round(f, 6)) < 1e-12 else f


def _build_overlay_settings_schema() -> dict[str, object]:
    hud_presets = [(cid, label) for cid, label, _ in _ov_cfg.HUD_COLOR_PRESET_SPECS]
    props: dict[str, object] = {}
    for spec in _ov_cfg.OVERLAY_SETTING_SPECS:
        desc = spec.description
        match spec.kind:
            case "bool":
                schema: dict[str, object] = {"type": "boolean", "default": bool(spec.default)}
            case "float":
                lo = float(spec.min_val)  # type: ignore[arg-type]
                hi = float(spec.max_val)  # type: ignore[arg-type]
                d_val = (
                    round(float(spec.default), spec.decimals)  # type: ignore[arg-type]
                    if spec.decimals is not None
                    else round(float(spec.default), 6)  # type: ignore[arg-type]
                )
                schema = {
                    "type": "number",
                    "minimum": _format_num(lo),
                    "maximum": _format_num(hi),
                    "default": d_val,
                }
            case "int":
                schema = {
                    "type": "integer",
                    "minimum": int(spec.min_val),  # type: ignore[arg-type]
                    "maximum": int(spec.max_val),  # type: ignore[arg-type]
                    "default": int(spec.default),  # type: ignore[arg-type]
                }
            case "enum":
                schema = {
                    "type": "string",
                    "enum": list(spec.enum_values or ()),
                    "default": str(spec.default),
                }
            case "hud_color":
                preset_ids = sorted(cid for cid, _ in hud_presets)
                preset_desc = ", ".join(f"{cid} = {label}" for cid, label in sorted(hud_presets))
                desc = f"{desc} ({preset_desc}).".strip()
                schema = {
                    "type": "integer",
                    "enum": preset_ids,
                    "default": int(spec.default),  # type: ignore[arg-type]
                }
            case "round_lead":
                schema = {
                    "oneOf": [
                        {"type": "string", "enum": [_ov_cfg.PLAYER_LOCK_ROUND_LEAD_AUTO]},
                        {
                            "type": "integer",
                            "minimum": int(spec.min_val),  # type: ignore[arg-type]
                            "maximum": int(spec.max_val),  # type: ignore[arg-type]
                        },
                    ],
                    "default": spec.default,
                }
            case "hotkey":
                schema = {"type": "string", "default": str(spec.default)}
            case _:
                assert_never(spec.kind)

        if desc:
            schema["description"] = desc
        props[spec.key] = schema

    return {"type": "object", "properties": props}


def _build_api_descriptions(
    local_http_port: int,
    web_port: int,
    layer_aliases: dict[str, int],
) -> tuple[str, str, str]:
    aliases_by_id: dict[int, list[str]] = {}
    for alias, lid in layer_aliases.items():
        aliases_by_id.setdefault(lid, []).append(alias)

    layer_names = {
        0: "POV Radar",
        1: "Keystrokes",
        2: "Velocity / Strafe",
        3: "Utility Hit (Flash / HE / Molotov)",
        4: "Voice Comms HUD",
        5: "Skip Banner",
        6: "Utility Chat",
    }
    layer_table = "\n".join(
        f"| `{lid}` | {layer_names.get(lid, '')} | {', '.join(f'`{a}`' for a in aliases_by_id.get(lid, []))} |"
        for lid in sorted(aliases_by_id)
    )

    info_description = f"""Local HTTP/JSON control, settings, telemetry, and Server-Sent Events (SSE) API exposed by the TruePOV launcher on `127.0.0.1:{local_http_port}` (alongside CS2 Game State Integration on `POST /`).

### Authentication & Security
- **Loopback only:** rejects non-loopback `Host` headers (`403`), browser requests containing `Origin` or `Sec-Fetch-Site` (`403`), and `OPTIONS` preflight requests (`403`).
- **Session token:** on startup, TruePOV writes a random token to `api_token` in the app folder (removed on clean exit). Pass it on every endpoint except `POST /` via `Authorization: Bearer <token>` or `X-TruePOV-Token: <token>`.
- **Content-Type:** non-empty request bodies must send `Content-Type: application/json` (`415` otherwise).
- **Raw console gate:** the `netcon` `/control` action is disabled by default (`403`). Manually set `"allow_raw_netcon": true` in `launcher_config.json` and restart to enable (cannot be changed via API).
- **Launch arguments gate:** updating `extra_args` via API is disabled by default (`403`). Manually set `"allow_extra_args": true` in `launcher_config.json` and restart to enable (cannot be changed via API).
- **Cache header:** all API responses include `Cache-Control: no-store`.

### Web Overlay (Browser Source)
Transparent Browser Source server on `http://127.0.0.1:{web_port}` (also `/overlay`, WebSocket `/ws`, no API token required, streams up to 60 FPS).
Open `http://127.0.0.1:{web_port}/setup` in a browser for an interactive layer picker, live preview, and filtered URL generator.
Append `?layers=...` (comma-separated) to filter HUD elements across separate Browser Sources:

| ID | Layer | `?layers=` Aliases |
| --- | --- | --- |
{layer_table}

### Discovery, Python Client & CLI Flags
- **`api_info.json`:** written next to `api_token` on startup with `pid`, `version`, `api_url`, `api_port`, `web_overlay_url`, `web_overlay_setup_url`, and `token_path` (removed on clean exit).
- **Python client / CLI:** `tools/truepov_client.py` provides a zero-dependency `TruePOVClient` class and CLI (`python -m tools.truepov_client status`).
- **CLI launch flags:** `TruePOV.exe [demo] [--watch] [--lock-player NAME] [--minimize] [--preset NAME]` (automatically forwarded to a running instance).

Binary frames (little-endian): 6-byte header `<HHBB` (`canvas_w`, `canvas_h`, `visible_mask`, `updated_count`), followed by `updated_count` records `<BBhhHH` (`lid`, `has_pixels`, `x`, `y`, `w`, `h`) plus `w * h * 4` RGBA bytes when `has_pixels == 1`."""

    sse_description = """Stream real-time state changes over `text/event-stream`.

- Pass `?filter=round_changed,match_ended` to receive only selected event types (omit for all events).
- Pass `Last-Event-ID: <seq>` to replay buffered events (up to 64 recent events). Without it, an initial `status` event is emitted on connect.
- Idle connections receive `: keepalive` comment frames every 15 seconds.

| Event | Trigger | `data` Payload |
| --- | --- | --- |
| `status` | Initial snapshot on connect (when no `Last-Event-ID`) | Full `GET /status` object |
| `parse_progress` | Demo parsing start, progress, completion, or error | `{parsing, progress, demo_path, demo_ready, error}` |
| `cs2_state` | Launcher/CS2 connection or GSI activity/phase changes | `{watch_state, running, gsi_connected, netcon_connected, activity, gsi_phase, returned_to_menu_after_watch}` |
| `round_changed` | Active demo round changes | `{round, total_rounds, tick, round_start_tick, round_end_tick}` |
| `pov_changed` | Active POV player changes | `{pov_idx, pov_steamid, pov_name, pov_team, pov_alive}` |
| `skip_started` | Auto-skip countdown starts or switches target | `{active_skip}` |
| `skip_ended` | Auto-skip countdown ends or is cancelled | `{previous_mode}` |
| `match_ended` | Match reaches end or CS2 returns to menu | `{tick, round, total_rounds, returned_to_menu_after_watch}` |
| `web_overlay_clients` | Web Overlay WebSocket client count changes | `{running, url, clients}` |
| `settings_changed` | Settings updated, reset, preset applied, or UI language changed | `{launcher, overlay}` |"""

    control_description = """Execute a launcher, demo playback, player-lock, voice, or CS2 action.

Player queries (`lock_player`, `spec_player`, `voice`) resolve in order: exact SteamID64, exact case-insensitive name, or unique case-insensitive substring (`404` if unmatched or ambiguous).
Actions `spec_player`, `jump_round`, `jump_kill`, `jump_death`, `jump_tick`, `pause`, `resume`, `timescale`, `disconnect`, `quit_cs2`, `netcon`, and `skip_now` (when a skip is active) require an active CS2 `-netconport` connection (`409` if disconnected).

| Action | Parameters | Response (`200 OK`) |
| --- | --- | --- |
| `load` | `demo` (required), `watch`, `lock_player`, `minimize`, `focus` | `{ok, action, demo, queued_watch}` |
| `watch` | `lock_player`, `minimize` | `{ok, action, queued}` or `{ok, action, mode}` |
| `lock_player` | `enabled`, `player`/`steamid`, `death_delay`/`player_lock_delay`, `round_lead`/`player_lock_round_lead`, `kill_lead`/`player_lock_kill_lead`, `death_lead`/`player_lock_death_lead`, `save_skip`/`player_lock_save_skip`, `enemy_save_skip`/`player_lock_enemy_save_skip`, `halftime_skip` | `{ok, player_lock}` |
| `spec_player` | `player`/`steamid` (disables Player Lock if active) | `{ok, action, player}` |
| `jump_round` | `round` (1-based, clamped) or `delta` | `{ok, round, total_rounds}` |
| `jump_kill` | `kill` (1-based, clamped) or `delta` | `{ok, kill, total_kills}` |
| `jump_death` | `death` (1-based, clamped) or `delta` | `{ok, death, total_deaths}` |
| `jump_tick` | `tick` (`>= 1`) | `{ok, tick}` |
| `pause` / `resume` | — | `{ok, action, tick, round}` |
| `timescale` | `value` (`0.1`–`10.0`, clamped) | `{ok, value}` |
| `set_enemies` / `toggle_enemies` | `visible` (`bool`, for `set_enemies`) | `{ok, enemies_visible}` |
| `set_edit_mode` / `toggle_edit_mode` | `enabled` (`bool`, for `set_edit_mode`) | `{ok, edit_mode}` |
| `voice` | `mode`, `hud_enabled`, `enemy_reaction`, `enemy_reaction_sec`, `mute`, `unmute`, `solo`, `unsolo`, `clear_mixer` | `{ok, voice}` |
| `cancel_skip` | — | `{ok, cancelled}` (`cancelled`: `boolean`) |
| `skip_now` | — | `{ok, skipped}` |
| `reset_layout` | — | `SettingsResponse` |
| `reset_settings` | `launcher` (`bool`, optional) | `SettingsResponse` |
| `apply_preset` | `name` (`string`, required) | `{ok, name, launcher, overlay}` |
| `netcon` | `cmd` (requires `"allow_raw_netcon": true` in `launcher_config.json`) | `{ok, cmd}` |
| `disconnect` / `quit_cs2` | — | `{ok, action}` |
| `focus` / `restore` | — | `{ok, action}` |
| `minimize` | — | `{ok, action}` |
| `quit` | — | `{ok, action}` |"""

    return (info_description, sse_description, control_description)


def _build_api_paths(
    layout_keys: list[str],
    sse_description: str,
    control_description: str,
) -> dict[str, object]:
    err_responses = {
        "400": {"$ref": "#/components/responses/ErrorResponse"},
        "401": {"$ref": "#/components/responses/ErrorResponse"},
        "403": {"$ref": "#/components/responses/ErrorResponse"},
        "404": {"$ref": "#/components/responses/ErrorResponse"},
        "405": {"$ref": "#/components/responses/ErrorResponse"},
        "409": {"$ref": "#/components/responses/ErrorResponse"},
        "411": {"$ref": "#/components/responses/ErrorResponse"},
        "413": {"$ref": "#/components/responses/ErrorResponse"},
        "415": {"$ref": "#/components/responses/ErrorResponse"},
        "500": {"$ref": "#/components/responses/ErrorResponse"},
        "503": {"$ref": "#/components/responses/ErrorResponse"},
        "504": {"$ref": "#/components/responses/ErrorResponse"},
    }

    settings_update_examples = {
        "flat": {
            "summary": "Flat top-level keys",
            "value": {
                "radar_scale": 0.55,
                "rotate": False,
                "radar_utility": True,
                "bg_alpha": 0.45,
                "hud_color": 12,
                "insecure": True,
            },
        },
        "nested": {
            "summary": "Nested launcher/overlay objects",
            "value": {
                "launcher": {"extra_args": "-novid -windowed"},
                "overlay": {"voice_mode": "team", "player_lock_delay": 3, "halftime_skip": True},
            },
        },
    }

    settings_write_op = {
        "summary": "Update launcher and/or overlay settings",
        "description": (
            "Accepts either nested `{launcher, overlay}` objects or flat top-level keys "
            "(`insecure`, `extra_args`, and `language` route to `launcher`; all other keys route to `overlay`). "
            "Out-of-range numeric values, wrong types, unknown keys, invalid enums, or file-only keys (`last_demo_dir`, "
            "`allow_raw_netcon`, `allow_extra_args`) return `400` with both `error` and `errors`. "
            "Modifying `extra_args` returns `403` unless `\"allow_extra_args\": true` is set manually in `launcher_config.json`."
        ),
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/SettingsUpdateRequest"},
                    "examples": settings_update_examples,
                }
            },
        },
        "responses": {
            "200": {
                "description": "Updated settings",
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/SettingsResponse"},
                    }
                },
            },
            "400": err_responses["400"],
            "401": err_responses["401"],
            "403": err_responses["403"],
            "411": err_responses["411"],
            "413": err_responses["413"],
            "415": err_responses["415"],
            "500": err_responses["500"],
            "503": err_responses["503"],
            "504": err_responses["504"],
        },
    }

    paths: dict[str, object] = {
        "/status": {
            "get": {
                "summary": "Get live state snapshot",
                "operationId": "getStatus",
                "description": (
                    "`demo` is `null` before a demo is loaded. `playback`, `player_lock`, and `voice` "
                    "are `null` until the overlay is initialized. For push updates, use `GET /events`."
                ),
                "responses": {
                    "200": {
                        "description": "Current launcher, CS2, demo, playback, player lock, voice, and web overlay snapshot",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/StatusResponse"},
                            }
                        },
                    },
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "404": err_responses["404"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
        "/events": {
            "get": {
                "summary": "Subscribe to Server-Sent Events (SSE)",
                "operationId": "streamEvents",
                "description": sse_description,
                "parameters": [
                    {
                        "name": "filter",
                        "in": "query",
                        "required": False,
                        "description": "Comma-separated event names to include (omit for all events).",
                        "schema": {"type": "string", "example": "round_changed,skip_started,match_ended"},
                    },
                    {
                        "name": "Last-Event-ID",
                        "in": "header",
                        "required": False,
                        "description": "Replay buffered events with sequence ID greater than this integer.",
                        "schema": {"type": "integer"},
                    },
                ],
                "responses": {
                    "200": {
                        "description": "SSE event stream",
                        "content": {"text/event-stream": {"schema": {"type": "string"}}},
                    },
                    "400": err_responses["400"],
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "404": err_responses["404"],
                    "503": err_responses["503"],
                },
            }
        },
        "/settings": {
            "get": {
                "summary": "Read all launcher and overlay settings",
                "operationId": "getSettings",
                "responses": {
                    "200": {
                        "description": "Current launcher and overlay settings",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/SettingsResponse"},
                            }
                        },
                    },
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            },
            "post": {**settings_write_op, "operationId": "postSettings"},
            "patch": {**settings_write_op, "operationId": "patchSettings"},
            "put": {**settings_write_op, "operationId": "putSettings"},
        },
        "/settings/reset_layout": {
            "post": {
                "summary": "Reset HUD layout to defaults",
                "operationId": "resetLayout",
                "description": "Resets layout keys: " + ", ".join(f"`{k}`" for k in layout_keys) + ".",
                "responses": {
                    "200": {
                        "description": "Settings after layout reset",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/SettingsResponse"},
                            }
                        },
                    },
                    "400": err_responses["400"],
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "411": err_responses["411"],
                    "413": err_responses["413"],
                    "415": err_responses["415"],
                    "500": err_responses["500"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
        "/settings/reset": {
            "post": {
                "summary": "Reset all overlay settings (and optionally launcher settings)",
                "operationId": "resetSettings",
                "requestBody": {
                    "required": False,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "launcher": {
                                        "type": "boolean",
                                        "default": False,
                                        "description": "When true, also reset `insecure` to `true` (and `extra_args` to `\"\"` only when `allow_extra_args` is enabled; `language`, `last_demo_dir`, `allow_raw_netcon`, and `allow_extra_args` are preserved).",
                                    }
                                },
                            }
                        }
                    },
                },
                "responses": {
                    "200": {
                        "description": "Settings after reset",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/SettingsResponse"},
                            }
                        },
                    },
                    "400": err_responses["400"],
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "411": err_responses["411"],
                    "413": err_responses["413"],
                    "415": err_responses["415"],
                    "500": err_responses["500"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
        "/demo/rounds": {
            "get": {
                "summary": "List loaded demo rounds metadata",
                "operationId": "getDemoRounds",
                "responses": {
                    "200": {
                        "description": "Round boundaries and outcomes for the loaded demo",
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/DemoRoundsResponse"}}},
                    },
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "409": err_responses["409"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
        "/demo/kills": {
            "get": {
                "summary": "List loaded demo kills metadata",
                "operationId": "getDemoKills",
                "parameters": [
                    {
                        "name": "player",
                        "in": "query",
                        "required": False,
                        "description": "Filter by attacker player name or SteamID64.",
                        "schema": {"type": "string"},
                    },
                    {
                        "name": "round",
                        "in": "query",
                        "required": False,
                        "description": "Filter by 1-based round number.",
                        "schema": {"type": "integer", "minimum": 1},
                    },
                ],
                "responses": {
                    "200": {
                        "description": "Kill events and per-round counts for the loaded demo",
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/DemoKillsResponse"}}},
                    },
                    "400": err_responses["400"],
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "404": err_responses["404"],
                    "409": err_responses["409"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
        "/presets": {
            "get": {
                "summary": "List saved settings presets",
                "operationId": "listPresets",
                "responses": {
                    "200": {
                        "description": "Saved presets map",
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PresetsResponse"}}},
                    },
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            },
            "post": {
                "summary": "Save or overwrite a named settings preset",
                "operationId": "savePreset",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PresetSaveRequest"}}},
                },
                "responses": {
                    "200": {
                        "description": "Saved preset",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["ok", "name", "preset"],
                                    "properties": {
                                        "ok": {"type": "boolean", "enum": [True]},
                                        "name": {"type": "string"},
                                        "preset": {"$ref": "#/components/schemas/PresetEntry"},
                                    },
                                }
                            }
                        },
                    },
                    "400": err_responses["400"],
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "411": err_responses["411"],
                    "413": err_responses["413"],
                    "415": err_responses["415"],
                    "500": err_responses["500"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            },
        },
        "/presets/{name}/apply": {
            "post": {
                "summary": "Apply a saved settings preset",
                "operationId": "applyPreset",
                "parameters": [
                    {
                        "name": "name",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {
                        "description": "Applied settings",
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/PresetApplyResponse"}}},
                    },
                    "400": err_responses["400"],
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "404": err_responses["404"],
                    "411": err_responses["411"],
                    "413": err_responses["413"],
                    "415": err_responses["415"],
                    "500": err_responses["500"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
        "/presets/{name}": {
            "delete": {
                "summary": "Delete a saved settings preset",
                "operationId": "deletePreset",
                "parameters": [
                    {
                        "name": "name",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {
                    "200": {
                        "description": "Deleted preset confirmation",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["ok", "deleted"],
                                    "properties": {
                                        "ok": {"type": "boolean", "enum": [True]},
                                        "deleted": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "404": err_responses["404"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
        "/openapi.yaml": {
            "get": {
                "summary": "Serve this OpenAPI specification",
                "operationId": "getOpenApiSpec",
                "responses": {
                    "200": {
                        "description": "OpenAPI YAML document",
                        "content": {"application/yaml": {"schema": {"type": "string"}}},
                    },
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "404": err_responses["404"],
                },
            }
        },
        "/control": {
            "post": {
                "summary": "Execute a launcher, playback, player-lock, voice, or CS2 action",
                "operationId": "postControl",
                "description": control_description,
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/ControlRequest"},
                            "examples": {
                                "load_and_watch": {
                                    "summary": "Load demo, lock player, and watch",
                                    "value": {
                                        "action": "load",
                                        "demo": r"C:\demos\match.dem",
                                        "lock_player": "PlayerName",
                                        "watch": True,
                                        "minimize": True,
                                    },
                                },
                                "jump_round": {"summary": "Jump to round 12", "value": {"action": "jump_round", "round": 12}},
                                "timescale": {"summary": "Set playback speed", "value": {"action": "timescale", "value": 2.0}},
                                "voice": {
                                    "summary": "Configure voice mixer",
                                    "value": {
                                        "action": "voice",
                                        "mode": "team",
                                        "mute": ["PlayerA"],
                                        "solo": "76561198000000000",
                                    },
                                },
                            },
                        }
                    },
                },
                "responses": {
                    "200": {
                        "description": "Action result payload",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["ok"],
                                    "properties": {"ok": {"type": "boolean", "enum": [True]}},
                                    "additionalProperties": True,
                                }
                            }
                        },
                    },
                    "400": err_responses["400"],
                    "401": err_responses["401"],
                    "403": err_responses["403"],
                    "404": err_responses["404"],
                    "409": err_responses["409"],
                    "411": err_responses["411"],
                    "413": err_responses["413"],
                    "415": err_responses["415"],
                    "500": err_responses["500"],
                    "503": err_responses["503"],
                    "504": err_responses["504"],
                },
            }
        },
    }

    return paths


def _build_api_schemas(actions: list[str]) -> dict[str, object]:
    voice_modes = list(_ov_cfg.VOICE_MODES)
    lead_auto = _ov_cfg.PLAYER_LOCK_ROUND_LEAD_AUTO
    lead_min = _ov_cfg.PLAYER_LOCK_ROUND_LEAD_MIN
    lead_max = _ov_cfg.PLAYER_LOCK_ROUND_LEAD_MAX

    return {
        "ErrorResponse": {
                    "type": "object",
                    "required": ["ok", "error"],
                    "properties": {
                        "ok": {"type": "boolean", "enum": [False]},
                        "error": {"type": "string"},
                        "errors": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Present on multi-field validation failures (400).",
                        },
                    },
                },
                "StatusResponse": {
                    "type": "object",
                    "required": ["ok", "version", "launcher", "cs2", "demo", "playback", "player_lock", "voice", "web_overlay"],
                    "properties": {
                        "ok": {"type": "boolean", "enum": [True]},
                        "version": {"type": "string"},
                        "launcher": {"$ref": "#/components/schemas/LauncherStatus"},
                        "cs2": {"$ref": "#/components/schemas/Cs2Status"},
                        "demo": {"allOf": [{"$ref": "#/components/schemas/DemoStatus"}], "nullable": True},
                        "playback": {"allOf": [{"$ref": "#/components/schemas/PlaybackStatus"}], "nullable": True},
                        "player_lock": {"allOf": [{"$ref": "#/components/schemas/PlayerLockStatus"}], "nullable": True},
                        "voice": {"allOf": [{"$ref": "#/components/schemas/VoiceStatus"}], "nullable": True},
                        "web_overlay": {"$ref": "#/components/schemas/WebOverlayStatus"},
                    },
                },
                "LauncherStatus": {
                    "type": "object",
                    "properties": {
                        "watch_state": {"type": "string", "enum": ["idle", "launching", "connected", "watching"]},
                        "status_text": {"type": "string"},
                        "parsing": {"type": "boolean"},
                        "parse_progress": {"type": "integer", "minimum": 0, "maximum": 100},
                        "parse_error": {"type": "string", "nullable": True},
                        "demo_ready": {"type": "boolean"},
                        "demo_path": {"type": "string", "nullable": True},
                        "raw_demo_path": {"type": "string", "nullable": True},
                        "cache_json_path": {"type": "string", "nullable": True},
                        "overlay_visible": {"type": "boolean"},
                        "window_visible": {"type": "boolean"},
                        "window_minimized": {"type": "boolean"},
                        "pending_watch": {"type": "boolean"},
                        "returned_to_menu_after_watch": {"type": "boolean"},
                    },
                },
                "Cs2Window": {
                    "type": "object",
                    "properties": {
                        "x": {"type": "integer"},
                        "y": {"type": "integer"},
                        "width": {"type": "integer"},
                        "height": {"type": "integer"},
                        "focused": {"type": "boolean"},
                    },
                },
                "Cs2Status": {
                    "type": "object",
                    "properties": {
                        "running": {"type": "boolean"},
                        "gsi_connected": {"type": "boolean"},
                        "netcon_connected": {"type": "boolean"},
                        "activity": {"type": "string"},
                        "gsi_phase": {"type": "string"},
                        "gsi_phase_ends_in": {"type": "number", "nullable": True},
                        "observed_steamid": {"type": "string"},
                        "window": {"allOf": [{"$ref": "#/components/schemas/Cs2Window"}], "nullable": True},
                    },
                },
                "DemoPlayer": {
                    "type": "object",
                    "properties": {
                        "idx": {"type": "integer"},
                        "name": {"type": "string"},
                        "steamid": {"type": "string"},
                        "init_team": {"type": "integer", "description": "2 = T, 3 = CT, 0 = unknown"},
                    },
                },
                "DemoStatus": {
                    "type": "object",
                    "properties": {
                        "is_preview": {"type": "boolean"},
                        "map_name": {"type": "string"},
                        "tickrate": {"type": "number"},
                        "total_rounds": {"type": "integer"},
                        "has_voice": {"type": "boolean"},
                        "has_keystrokes": {"type": "boolean"},
                        "players": {"type": "array", "items": {"$ref": "#/components/schemas/DemoPlayer"}},
                    },
                },
                "ActiveSkip": {
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "enum": ["death_skip", "save_skip", "enemy_save_skip", "halftime_skip", "match_end_pause"],
                        },
                        "label": {"type": "string"},
                        "target_round": {"type": "integer"},
                        "target_tick": {"type": "integer"},
                        "remaining_sec": {"type": "number"},
                    },
                },
                "PlaybackStatus": {
                    "type": "object",
                    "properties": {
                        "tick": {"type": "integer"},
                        "total_ticks": {"type": "integer"},
                        "progress": {"type": "number", "minimum": 0, "maximum": 1},
                        "round": {"type": "integer", "nullable": True},
                        "total_rounds": {"type": "integer"},
                        "round_start_tick": {"type": "integer", "nullable": True},
                        "round_end_tick": {"type": "integer", "nullable": True},
                        "is_playing": {"type": "boolean"},
                        "playback_rate": {"type": "number"},
                        "pov_idx": {"type": "integer"},
                        "pov_steamid": {"type": "string"},
                        "pov_name": {"type": "string"},
                        "pov_team": {"type": "integer", "description": "2 = T, 3 = CT, 0 = unknown"},
                        "pov_alive": {"type": "boolean", "nullable": True},
                        "enemies_visible": {"type": "boolean"},
                        "edit_mode": {"type": "boolean"},
                        "active_skip": {"allOf": [{"$ref": "#/components/schemas/ActiveSkip"}], "nullable": True},
                        "final_round_paused": {"type": "boolean"},
                        "match_ended": {"type": "boolean"},
                    },
                },
                "PlayerLockStatus": {
                    "type": "object",
                    "properties": {
                        "enabled": {"type": "boolean"},
                        "target_steamid": {"type": "string"},
                        "target_name": {"type": "string"},
                        "death_delay": {"type": "integer"},
                        "round_lead": {
                            "oneOf": [
                                {"type": "string", "enum": [lead_auto]},
                                {"type": "integer", "minimum": lead_min, "maximum": lead_max},
                            ]
                        },
                        "kill_lead": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_KILL_LEAD_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_KILL_LEAD_MAX,
                        },
                        "death_lead": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_DEATH_LEAD_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_DEATH_LEAD_MAX,
                        },
                        "save_skip": {"type": "boolean"},
                        "enemy_save_skip": {"type": "boolean"},
                        "halftime_skip": {"type": "boolean"},
                        "kill_current": {"type": "integer", "nullable": True},
                        "kill_total": {"type": "integer"},
                        "death_current": {"type": "integer", "nullable": True},
                        "death_total": {"type": "integer"},
                    },
                },
                "ActiveSpeaker": {
                    "type": "object",
                    "properties": {
                        "idx": {"type": "integer"},
                        "name": {"type": "string"},
                        "steamid": {"type": "string"},
                        "team": {"type": "integer"},
                        "alive": {"type": "boolean"},
                        "is_pov": {"type": "boolean"},
                        "is_enemy_reaction": {"type": "boolean"},
                        "place": {"type": "string"},
                    },
                },
                "VoiceStatus": {
                    "type": "object",
                    "properties": {
                        "mode": {"type": "string", "enum": voice_modes},
                        "hud_enabled": {"type": "boolean"},
                        "enemy_reaction": {"type": "boolean"},
                        "enemy_reaction_sec": {"type": "integer"},
                        "muted_steamids": {"type": "array", "items": {"type": "string"}},
                        "solo_steamids": {"type": "array", "items": {"type": "string"}},
                        "active_speakers": {"type": "array", "items": {"$ref": "#/components/schemas/ActiveSpeaker"}},
                    },
                },
                "WebOverlayStatus": {
                    "type": "object",
                    "properties": {
                        "running": {"type": "boolean"},
                        "url": {"type": "string"},
                        "clients": {"type": "integer"},
                    },
                },
                "LauncherSettings": {
                    "type": "object",
                    "properties": {
                        "insecure": {
                            "type": "boolean",
                            "default": True,
                            "description": "Pass `-insecure` when launching CS2.",
                        },
                        "extra_args": {
                            "type": "string",
                            "default": "",
                            "description": "Extra CS2 launch arguments (modifying via API requires `\"allow_extra_args\": true` in `launcher_config.json`).",
                        },
                        "language": {
                            "type": "string",
                            "enum": list(_i18n.LANGUAGE_CODES),
                            "default": _i18n.DEFAULT_LANGUAGE,
                            "description": "Display language code for launcher, settings, HUD overlays, and web overlay setup.",
                        },
                        "last_demo_dir": {
                            "type": "string",
                            "readOnly": True,
                            "default": "",
                            "description": "Last directory used when opening a demo (read-only via API).",
                        },
                    },
                },
                "OverlaySettings": _build_overlay_settings_schema(),
                "SettingsResponse": {
                    "type": "object",
                    "required": ["ok", "launcher", "overlay"],
                    "properties": {
                        "ok": {"type": "boolean", "enum": [True]},
                        "launcher": {"$ref": "#/components/schemas/LauncherSettings"},
                        "overlay": {"$ref": "#/components/schemas/OverlaySettings"},
                    },
                },
                "SettingsUpdateRequest": {
                    "type": "object",
                    "description": "Accepts either nested `launcher`/`overlay` objects or flat top-level keys.",
                    "properties": {
                        "launcher": {
                            "type": "object",
                            "properties": {
                                "insecure": {"type": "boolean"},
                                "extra_args": {"type": "string"},
                                "language": {"type": "string", "enum": list(_i18n.LANGUAGE_CODES)},
                            },
                        },
                        "overlay": {"$ref": "#/components/schemas/OverlaySettings"},
                    },
                    "additionalProperties": True,
                },
                "DemoRoundItem": {
                    "type": "object",
                    "properties": {
                        "round": {"type": "integer"},
                        "start_tick": {"type": "integer"},
                        "freeze_end_tick": {"type": "integer"},
                        "end_tick": {"type": "integer"},
                        "next_round_start_tick": {"type": "integer", "nullable": True},
                        "winner": {"type": "integer"},
                        "reason": {"type": "string"},
                        "plant_tick": {"type": "integer", "nullable": True},
                        "ct_alive_end": {"type": "integer"},
                        "t_alive_end": {"type": "integer"},
                    },
                },
                "DemoRoundsResponse": {
                    "type": "object",
                    "required": ["ok", "map_name", "tickrate", "total_rounds", "rounds"],
                    "properties": {
                        "ok": {"type": "boolean", "enum": [True]},
                        "map_name": {"type": "string"},
                        "tickrate": {"type": "number"},
                        "total_rounds": {"type": "integer"},
                        "rounds": {"type": "array", "items": {"$ref": "#/components/schemas/DemoRoundItem"}},
                    },
                },
                "DemoKillItem": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "tick": {"type": "integer"},
                        "round": {"type": "integer", "nullable": True},
                        "attacker_idx": {"type": "integer"},
                        "attacker_name": {"type": "string"},
                        "attacker_steamid": {"type": "string"},
                        "victim_idx": {"type": "integer", "nullable": True},
                        "victim_name": {"type": "string", "nullable": True},
                        "victim_steamid": {"type": "string", "nullable": True},
                    },
                },
                "DemoKillsResponse": {
                    "type": "object",
                    "required": ["ok", "total_kills", "by_round", "kills"],
                    "properties": {
                        "ok": {"type": "boolean", "enum": [True]},
                        "total_kills": {"type": "integer"},
                        "by_round": {"type": "object", "additionalProperties": {"type": "integer"}},
                        "kills": {"type": "array", "items": {"$ref": "#/components/schemas/DemoKillItem"}},
                    },
                },
                "PresetEntry": {
                    "type": "object",
                    "properties": {
                        "launcher": {
                            "type": "object",
                            "properties": {
                                "insecure": {"type": "boolean"},
                                "extra_args": {"type": "string"},
                                "language": {"type": "string", "enum": list(_i18n.LANGUAGE_CODES)},
                            },
                        },
                        "overlay": {"$ref": "#/components/schemas/OverlaySettings"},
                    },
                },
                "PresetsResponse": {
                    "type": "object",
                    "required": ["ok", "presets"],
                    "properties": {
                        "ok": {"type": "boolean", "enum": [True]},
                        "presets": {"type": "object", "additionalProperties": {"$ref": "#/components/schemas/PresetEntry"}},
                    },
                },
                "PresetSaveRequest": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string"},
                        "settings": {"$ref": "#/components/schemas/SettingsUpdateRequest"},
                    },
                },
                "PresetApplyResponse": {
                    "type": "object",
                    "required": ["ok", "name", "launcher", "overlay"],
                    "properties": {
                        "ok": {"type": "boolean", "enum": [True]},
                        "name": {"type": "string"},
                        "launcher": {"$ref": "#/components/schemas/LauncherSettings"},
                        "overlay": {"$ref": "#/components/schemas/OverlaySettings"},
                    },
                },
                "ControlRequest": {
                    "type": "object",
                    "required": ["action"],
                    "properties": {
                        "action": {"type": "string", "enum": actions},
                        "demo": {"type": "string"},
                        "watch": {"type": "boolean"},
                        "lock_player": {"type": "string"},
                        "minimize": {"type": "boolean"},
                        "focus": {"type": "boolean"},
                        "enabled": {"type": "boolean"},
                        "player": {"type": "string"},
                        "steamid": {"type": "string"},
                        "death_delay": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_DEATH_DELAY_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_DEATH_DELAY_MAX,
                        },
                        "player_lock_delay": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_DEATH_DELAY_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_DEATH_DELAY_MAX,
                        },
                        "round_lead": {
                            "oneOf": [
                                {"type": "string", "enum": [lead_auto]},
                                {"type": "integer", "minimum": lead_min, "maximum": lead_max},
                            ]
                        },
                        "player_lock_round_lead": {
                            "oneOf": [
                                {"type": "string", "enum": [lead_auto]},
                                {"type": "integer", "minimum": lead_min, "maximum": lead_max},
                            ]
                        },
                        "kill_lead": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_KILL_LEAD_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_KILL_LEAD_MAX,
                        },
                        "player_lock_kill_lead": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_KILL_LEAD_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_KILL_LEAD_MAX,
                        },
                        "death_lead": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_DEATH_LEAD_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_DEATH_LEAD_MAX,
                        },
                        "player_lock_death_lead": {
                            "type": "integer",
                            "minimum": _ov_cfg.PLAYER_LOCK_DEATH_LEAD_MIN,
                            "maximum": _ov_cfg.PLAYER_LOCK_DEATH_LEAD_MAX,
                        },
                        "save_skip": {"type": "boolean"},
                        "player_lock_save_skip": {"type": "boolean"},
                        "enemy_save_skip": {"type": "boolean"},
                        "player_lock_enemy_save_skip": {"type": "boolean"},
                        "halftime_skip": {"type": "boolean"},
                        "round": {"type": "integer"},
                        "kill": {"type": "integer"},
                        "death": {"type": "integer"},
                        "delta": {"type": "integer"},
                        "tick": {"type": "integer", "minimum": 1},
                        "value": {"type": "number", "minimum": 0.1, "maximum": 10.0},
                        "visible": {"type": "boolean"},
                        "mode": {"type": "string", "enum": voice_modes},
                        "hud_enabled": {"type": "boolean"},
                        "enemy_reaction": {"type": "boolean"},
                        "enemy_reaction_sec": {
                            "type": "integer",
                            "minimum": _ov_cfg.VOICE_REACTION_SEC_MIN,
                            "maximum": _ov_cfg.VOICE_REACTION_SEC_MAX,
                        },
                        "mute": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]},
                        "unmute": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]},
                        "solo": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]},
                        "unsolo": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]},
                        "clear_mixer": {"type": "boolean"},
                        "launcher": {"type": "boolean"},
                        "name": {"type": "string"},
                        "cmd": {"type": "string"},
                    },
                    "additionalProperties": True,
                },
    }


def build_openapi_spec() -> dict[str, object]:
    routes, actions = _extract_launcher_routes_and_actions(LAUNCHER_PATH, HTTP_SERVER_PATH)
    local_http_port = int(_ov_cfg.LOCAL_HTTP_PORT)
    web_port = int(_web_overlay.WEB_OVERLAY_PORT)
    layout_keys = list(_ov_cfg.DEFAULT_HUD_LAYOUT_CFG.keys())

    info_description, sse_description, control_description = _build_api_descriptions(
        local_http_port, web_port, _web_overlay._LAYER_ALIASES
    )
    paths = _build_api_paths(layout_keys, sse_description, control_description)

    missing_routes = [r for r in routes if r not in paths]
    if missing_routes:
        raise RuntimeError(f"Routes in implementation missing from OpenAPI spec: {missing_routes}")
    extra_routes = [r for r in paths if r not in routes]
    if extra_routes:
        raise RuntimeError(f"Routes in OpenAPI spec not found in implementation: {extra_routes}")

    undoc_actions = [a for a in actions if f"`{a}`" not in control_description]
    if undoc_actions:
        raise RuntimeError(f"Actions in _handle_control_action missing from OpenAPI docs: {undoc_actions}")

    return {
        "openapi": "3.0.3",
        "info": {
            "title": "TruePOV Local HTTP API",
            "version": "1.0.0",
            "description": info_description,
        },
        "servers": [
            {
                "url": f"http://127.0.0.1:{local_http_port}",
                "description": "Local TruePOV launcher loopback server",
            }
        ],
        "security": [{"BearerAuth": []}, {"TokenHeaderAuth": []}],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "BearerAuth": {"type": "http", "scheme": "bearer"},
                "TokenHeaderAuth": {"type": "apiKey", "in": "header", "name": "X-TruePOV-Token"},
            },
            "responses": {
                "ErrorResponse": {
                    "description": "Error response",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/ErrorResponse"},
                        }
                    },
                }
            },
            "schemas": _build_api_schemas(actions),
        },
    }


def _needs_yaml_quote(s: str) -> bool:
    if s == "" or s != s.strip():
        return True
    if s.lower() in _YAML_RESERVED:
        return True
    if _NUMERIC_RE.match(s):
        return True
    if s.startswith(("-", "?", ":", "[", "]", "{", "}", ",", "&", "*", "!", "|", ">", "'", '"', "%", "@", "`", "#")):
        return True
    return _PLAIN_SAFE_RE.match(s) is None


def _yaml_escape_double(s: str) -> str:
    escaped = s.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")
    return f'"{escaped}"'


def _format_yaml_scalar(val: object) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    s = str(val)
    if _needs_yaml_quote(s):
        return _yaml_escape_double(s)
    return s


def _format_yaml_key(key: object) -> str:
    s = str(key)
    if _needs_yaml_quote(s):
        return _yaml_escape_double(s)
    return s


def _multiline_block_header(s: str) -> str:
    for ln in s.split("\n"):
        if ln:
            return "|-2" if ln.startswith(" ") else "|-"
    return "|-"


def _emit_yaml(val: object, indent: int) -> list[str]:
    pad = " " * indent
    if isinstance(val, dict):
        if not val:
            return [f"{pad}{{}}"]
        lines: list[str] = []
        for k, v in val.items():
            key_str = _format_yaml_key(k)
            if isinstance(v, str) and "\n" in v:
                lines.append(f"{pad}{key_str}: {_multiline_block_header(v)}")
                for ln in v.split("\n"):
                    lines.append(f"{pad}  {ln}" if ln else "")
            elif isinstance(v, dict) and v:
                lines.append(f"{pad}{key_str}:")
                lines.extend(_emit_yaml(v, indent + 2))
            elif isinstance(v, list) and v:
                lines.append(f"{pad}{key_str}:")
                lines.extend(_emit_yaml(v, indent + 2))
            elif isinstance(v, dict):
                lines.append(f"{pad}{key_str}: {{}}")
            elif isinstance(v, list):
                lines.append(f"{pad}{key_str}: []")
            else:
                lines.append(f"{pad}{key_str}: {_format_yaml_scalar(v)}")
        return lines
    if isinstance(val, list):
        if not val:
            return [f"{pad}[]"]
        lines = []
        for item in val:
            if isinstance(item, dict) and item:
                sub = _emit_yaml(item, indent + 2)
                first = sub[0][indent + 2 :]
                lines.append(f"{pad}- {first}")
                lines.extend(sub[1:])
            elif isinstance(item, list) and item:
                lines.append(f"{pad}-")
                lines.extend(_emit_yaml(item, indent + 2))
            elif isinstance(item, dict):
                lines.append(f"{pad}- {{}}")
            elif isinstance(item, list):
                lines.append(f"{pad}- []")
            elif isinstance(item, str) and "\n" in item:
                lines.append(f"{pad}- {_multiline_block_header(item)}")
                for ln in item.split("\n"):
                    lines.append(f"{pad}  {ln}" if ln else "")
            else:
                lines.append(f"{pad}- {_format_yaml_scalar(item)}")
        return lines
    return [f"{pad}{_format_yaml_scalar(val)}"]


def dump_yaml(obj: object) -> str:
    return "\n".join(_emit_yaml(obj, 0)) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate openapi.yaml from TruePOV source constants.")
    parser.add_argument("--check", action="store_true", help="Fail if openapi.yaml is out of date.")
    parser.add_argument("--docs-dir", type=Path, default=None, help="Write openapi.yaml and Scalar index.html into this directory.")
    args = parser.parse_args(argv)

    spec = build_openapi_spec()
    generated = dump_yaml(spec)

    if args.check:
        if not OPENAPI_PATH.is_file():
            print("openapi.yaml is missing. Run 'python tools/generate_openapi.py' to generate it.", file=sys.stderr)
            return 1
        existing = OPENAPI_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
        if existing != generated:
            diff = list(
                difflib.unified_diff(
                    existing.splitlines(),
                    generated.splitlines(),
                    fromfile="openapi.yaml (existing)",
                    tofile="openapi.yaml (generated)",
                    lineterm="",
                )
            )
            print("openapi.yaml is out of date. Run 'python tools/generate_openapi.py' to update it.", file=sys.stderr)
            for line in diff[:40]:
                print(line, file=sys.stderr)
            if len(diff) > 40:
                print(f"... ({len(diff) - 40} more diff lines)", file=sys.stderr)
            return 1
        print("openapi.yaml is up to date.")
        return 0

    if args.docs_dir is not None:
        args.docs_dir.mkdir(parents=True, exist_ok=True)
        (args.docs_dir / "openapi.yaml").write_text(generated, encoding="utf-8", newline="\n")
        (args.docs_dir / "index.html").write_text(_SCALAR_HTML, encoding="utf-8", newline="\n")
        print(f"Wrote API docs to {args.docs_dir}")
        return 0

    existing = OPENAPI_PATH.read_text(encoding="utf-8").replace("\r\n", "\n") if OPENAPI_PATH.is_file() else None
    if existing == generated:
        print("openapi.yaml is up to date.")
    else:
        OPENAPI_PATH.write_text(generated, encoding="utf-8", newline="\n")
        print("Updated openapi.yaml")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
