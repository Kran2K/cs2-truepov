# cs2-truepov

POV radar and input overlays for Counter Strike 2 demos. Drop a `.dem` file into the launcher to start.

[Website](https://truepov.app/) · [Releases](../../releases) · [YouTube](https://www.youtube.com/@TruePOV-CS)

<img width="1330" height="453" alt="image" src="https://github.com/user-attachments/assets/4d78dc1a-2f36-49ca-a339-a677d690bdf7" />
CS2's default demo viewer shows a radar with both teams visible. TruePOV hides it via console and draws a simulated player radar on top, so you can see the exact radar info a player actually had in game.

Other tools out there are mostly built for recording, paid, difficult to install, or closed source, and YouTube POV channels only let you watch demos the uploader picked. This is just a simple, open-source tool you can use on any demo.

Use it to review your own demos, study your favorite players' POVs, or record demos for YouTube.

## Features
<img width="1451" height="984" alt="image" src="https://github.com/user-attachments/assets/9f8175ad-e16a-4e44-be01-965f7ecd3274" />

- **POV radar** — simulates an in game player radar instead of the spectator one
- **Keystrokes** — Mouse / WASD / Ctrl / Space / Shift input display
- **Velocity / Strafe** — gauge or graph to check counter-strafing and shooting accuracy
- **Utility hit** — shows enemy Flash, HE Grenade, and Molotov / Incendiary hits
- **Utility chat** — simulated CS2 team radio chat for grenades, planting, and defusing
- **Player lock** — lock onto one player with auto-skip for deaths and save rounds
- **Demo remote** — jump between rounds and kills or manage player lock and voice in game
- **Voice comms** — listen to voice chat in demos with a HUD
- **Enemy reaction** — briefly unmute enemies you kill to hear their reaction

## Download:

Download the portable zip from [Releases](../../releases), extract it, and run `TruePOV.exe`

## Requirements

Windows 10/11

Counter-Strike 2 in Windowed or Fullscreen Windowed mode (required for overlay)

Python 3.10+ & .NET 10 SDK (only if running or building from source)

## Usage
<img width="422" height="253" alt="image" src="https://github.com/user-attachments/assets/4c53f875-51f5-4b65-9bb5-349dae5a2901" />

Run `TruePOV`, drop a demo file (`.dem`, `.dem.zst`, or `.zip`), and click Watch.

- `F7` — toggle enemy visibility on/off
- `F8` — settings, demo remote, and move/resize overlays

Keep `-insecure` checked and close any anti-cheat before launching, just in case.

The launcher sets `cl_drawhud_force_radar -1` while watching a demo and restores `cl_drawhud_force_radar 0` automatically when returning to the menu or closing TruePOV. If CS2 was closed mid-demo, run `cl_drawhud_force_radar 0` in the console before normal matches.

## Local HTTP API

While the launcher is running in an interactive Windows desktop session, it exposes a local HTTP/JSON control, settings, telemetry, and SSE API on `http://127.0.0.1:8766` (alongside CS2 GSI on `POST /`).

For full request/response schemas, all settings keys, SSE event types, `/control` actions, and error codes, see the **[Interactive API Docs](https://truepov.app/api/)** or **[openapi.yaml](openapi.yaml)** (auto-generated from source via `tools/generate_openapi.py`).

### Authentication & Security

- **Loopback only:** binds to `127.0.0.1:8766`, rejects non-loopback `Host` headers, browser `Origin`/`Sec-Fetch-Site` requests, and `OPTIONS` preflights (`403`), and requires `Content-Type: application/json` for non-empty request bodies (`415`).
- **Session token:** written to `api_token` in the TruePOV folder on startup (removed on clean exit). Pass via `Authorization: Bearer <token>` or `X-TruePOV-Token: <token>` on every endpoint except `POST /`.
- **Raw console gate:** the `netcon` action is disabled by default (`403`). Set `"allow_raw_netcon": true` manually in `launcher_config.json` and restart TruePOV to enable it.

### Endpoints

| Method & Path | Description |
| --- | --- |
| `GET /status` | Live state snapshot (`launcher`, `cs2`, `demo`, `playback`, `player_lock`, `voice`, `web_overlay`) |
| `GET /events` | Server-Sent Events (SSE) stream for live state transitions (`?filter=...`, `Last-Event-ID`) |
| `GET /demo/rounds` | Loaded demo round tick boundaries and outcomes |
| `GET /demo/kills` | Loaded demo kill events (`?player=...`, `?round=...`) |
| `GET /settings` | Read all `launcher` and `overlay` settings |
| `POST\|PATCH\|PUT /settings` | Update any subset of `launcher` / `overlay` settings (nested or flat keys) |
| `POST /settings/reset_layout` | Reset all HUD positions, scales, and widths to defaults |
| `POST /settings/reset` | Reset all overlay settings (and optionally launcher settings) to defaults |
| `GET\|POST /presets` | List saved settings presets or save/overwrite a named preset |
| `POST /presets/<name>/apply` | Apply a saved settings preset |
| `DELETE /presets/<name>` | Delete a saved settings preset |
| `POST /control` | Execute a launcher, demo playback, player-lock, voice, preset, or CS2 action |
| `GET /openapi.yaml` | Serve the OpenAPI specification generated from source |

- **Discovery & CLI:** On startup, TruePOV also writes `api_info.json` (`pid`, `api_url`, `web_overlay_url`, `web_overlay_setup_url`, `token_path`). Launch flags `TruePOV.exe [demo] [--watch] [--lock-player NAME] [--minimize] [--preset NAME]` forward automatically to a running instance.
- **Python client:** [tools/truepov_client.py](tools/truepov_client.py) provides a zero-dependency `TruePOVClient` class and CLI (`python -m tools.truepov_client status`).

### Example

```bash
TOKEN=$(cat api_token)

# Update settings
curl -X POST http://127.0.0.1:8766/settings \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"radar_scale": 0.55, "hud_color": 12, "voice_mode": "team"}'

# Load a demo, lock onto a player, and launch CS2
curl -X POST http://127.0.0.1:8766/control \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"action": "load", "demo": "C:\\demos\\match.dem", "lock_player": "PlayerName", "watch": true, "minimize": true}'

# Poll status or stream events
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8766/status
curl -N -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:8766/events?filter=round_changed,match_ended"
```

<details>
<summary>PowerShell Example (Windows)</summary>

```powershell
$token = (Get-Content api_token -Raw).Trim()
$headers = @{ Authorization = "Bearer $token" }

$settings = @{ radar_scale = 0.55; hud_color = 12; voice_mode = "team" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8766/settings" -Headers $headers -ContentType "application/json" -Body $settings

$control = @{
  action      = "load"
  demo        = "C:\demos\match.dem"
  lock_player = "PlayerName"
  watch       = $true
  minimize    = $true
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8766/control" -Headers $headers -ContentType "application/json" -Body $control

Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8766/status" -Headers $headers
```

</details>

## Web Overlay (Browser Source)

While TruePOV is running, it serves a local transparent browser overlay at `http://127.0.0.1:8767` (loopback only, no API token required, up to `60` FPS). Copy the URL from the `F8` settings window under **Browser Source**.

- **OBS Studio:** add a **Browser** source matching your CS2 resolution with URL `http://127.0.0.1:8767`, and leave **Custom CSS** empty.
- **Layer picker & live preview:** open `http://127.0.0.1:8767/setup` in your browser to toggle layers, preview them live, and copy a filtered `?layers=...` URL (e.g. `?layers=radar` or `?layers=keys,strafe`).

<details>
<summary>Binary WebSocket Protocol &amp; Layer Aliases</summary>

| ID | Layer | `?layers=` Aliases |
| --- | --- | --- |
| `0` | POV Radar | `0`, `radar` |
| `1` | Keystrokes | `1`, `keys`, `keystrokes` |
| `2` | Velocity / Strafe | `2`, `strafe`, `velocity` |
| `3` | Utility Hit (Flash / HE / Molotov) | `3`, `flash`, `utility_hit` |
| `4` | Voice Comms HUD | `4`, `voice` |
| `5` | Next Round / Auto-Skip banner | `5`, `next_round`, `skip` |
| `6` | Utility Chat | `6`, `nade_chat`, `utility_chat` |

WebSocket endpoint `GET /ws` forwards `?layers=...` and sends little-endian binary frames (`opcode 0x2`): a 6-byte header `<HHBB` (`canvas_w`, `canvas_h`, `visible_mask`, `updated_count`) followed by `updated_count` records `<BBhhHH` (`lid`, `has_pixels`, `x`, `y`, `w`, `h`) plus `w * h * 4` raw RGBA bytes when `has_pixels == 1`.

</details>

## Build

Install python packages.

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Build portable

```bash
.venv\Scripts\python.exe tools/build_portable.py
```

## Support

If you use this tool in videos or streams, linking [truepov.app](https://truepov.app/) is appreciated.

If you find TruePOV useful, you can support development on [Ko-fi](https://ko-fi.com/kran2k).

## License

Licensed under the [GPL-3.0](LICENSE) license.
