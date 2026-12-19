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

While the launcher is running in your desktop session, it exposes a local HTTP/JSON control and settings API on `http://127.0.0.1:8766` (alongside CS2 GSI on `POST /`). You can use this from local scripts or over SSH.

> **Note:** Run `TruePOV` in an interactive Windows desktop session (not from a headless SSH shell) so CS2 and overlays can render.

### Authentication & Security

- **Loopback & headers:** The server binds to `127.0.0.1:8766` only, rejects non-loopback `Host` headers (DNS rebinding protection), rejects browser requests containing `Origin` or `Sec-Fetch-Site` headers (CSRF protection), and requires `Content-Type: application/json` for non-empty request bodies.
- **Session token:** On startup, the launcher generates a random token and writes it to `api_token` in the TruePOV folder (deleted automatically on clean exit). Pass it on every `/status`, `/settings`, and `/control` request using `Authorization: Bearer <token>` or `X-TruePOV-Token: <token>`. (`POST /` for CS2 GSI does not use this token.)
- **Raw console gate:** The `netcon` action is disabled by default (`403`). To enable it, manually add `"allow_raw_netcon": true` to `launcher_config.json` and restart TruePOV (it cannot be enabled through the API).

### Endpoints

| Method & Path | Description |
| --- | --- |
| `GET /status` | Live state snapshot (`launcher` incl. `overlay_visible` & `cache_json_path`, `cs2` incl. `window` geometry/focus, `demo`, `playback`, `player_lock`, `voice`) |
| `GET /settings` | Read all `launcher` and `overlay` settings |
| `POST\|PATCH\|PUT /settings` | Update any subset of `launcher` / `overlay` settings (accepts `{"launcher": {...}, "overlay": {...}}` or flat top-level keys) |
| `POST /settings/reset_layout` | Reset all HUD positions and scale/width layout keys to defaults |
| `POST /control` | Execute a launcher, demo playback, player-lock, voice, or CS2 action |

### Settings Reference

**Launcher (`launcher_config.json`)**
- `insecure` (`bool`) — pass `-insecure` when launching CS2
- `extra_args` (`string`) — extra CS2 launch arguments

**Radar & Theme (`overlay_config.json`)**
- `radar_enabled` (`bool`), `trueview_sync` (`bool`), `rotate` (`bool`), `always_centered` (`bool`), `square` (`bool`), `stretch_43` (`bool`), `radar_utility` (`bool`), `radar_elev_arrows` (`bool`)
- `radar_scale` (`float`, `0.25`–`1.00`), `icon_scale` (`float`, `0.40`–`1.40`), `bg_alpha` (`float`, `0.10`–`0.95`), `sync_offset_ticks` (`int`, `-8`–`8`)
- `hud_color` (`int` preset ID: `0` Team Color, `12` Player Color, `1` White, `2` Bright White, `3` Light Blue, `4` Blue, `5` Purple, `6` Red, `7` Orange, `8` Yellow, `9` Green, `10` Aqua, `11` Pink)
- `rel_x`, `rel_y` (`float`, `-0.5`–`1.5`), `rel_size` (`float`, `0.10`–`0.90`)

**HUD & Hotkeys (`overlay_config.json`)**
- `hud_alpha` (`float`, `0.15`–`0.95`)
- `key_enemies` (`string`, e.g. `"F7"`), `key_settings` (`string`, e.g. `"F8"`)
- `keys_enabled` (`bool`), `keys_style` (`"classic" \| "mouse" \| "wide" \| "compact" \| "stacked" \| "minimal"`), `keys_scale` (`float`, `0.50`–`1.80`), `keys_rel_x`, `keys_rel_y` (`float`, `-0.5`–`1.5`)
- `strafe_enabled` (`bool`), `strafe_style` (`"gauge" \| "graph"`), `strafe_scale` (`float`, `0.50`–`1.80`), `strafe_width` (`int`, `200`–`800`), `strafe_window_sec` (`float`, `0.5`–`10.0`), `strafe_rel_x`, `strafe_rel_y` (`float`, `-0.5`–`1.5`)
- `flash_enabled` (`bool`), `flash_scale` (`float`, `0.50`–`1.80`), `flash_rel_x`, `flash_rel_y` (`float`, `-0.5`–`1.5`)
- `next_round_enabled` (`bool`), `next_round_scale` (`float`, `0.50`–`1.80`), `next_round_rel_x`, `next_round_rel_y` (`float`, `-0.5`–`1.5`)
- `nade_chat_enabled` (`bool`), `nade_chat_scale` (`float`, `0.50`–`1.80`), `nade_chat_rel_x`, `nade_chat_rel_y` (`float`, `-0.5`–`1.5`)

**Voice & Player Lock (`overlay_config.json`)**
- `voice_mode` (`"off" \| "team" \| "all"`), `voice_hud_enabled` (`bool`), `voice_enemy_reaction` (`bool`), `voice_enemy_reaction_sec` (`int`, `1`–`15`)
- `voice_scale` (`float`, `0.50`–`1.80`), `voice_rel_x`, `voice_rel_y` (`float`, `-0.5`–`1.5`)
- `player_lock_delay` (`int`, `0`–`10`), `player_lock_round_lead` (`"auto"` or `int` `0`–`20`)
- `player_lock_save_skip` (`bool`), `player_lock_enemy_save_skip` (`bool`), `halftime_skip` (`bool`)

### `/control` Actions

| Action | Parameters | Description |
| --- | --- | --- |
| `load` | `demo` (path), `watch` (`bool`), `lock_player` (name/SteamID), `minimize` (`bool`), `focus` (`bool`) | Load and parse a `.dem`/`.dem.zst`/`.zip` file (optionally lock player and auto-launch CS2 when ready) |
| `watch` | `lock_player` (optional), `minimize` (`bool`) | Launch CS2 or switch demo over existing netcon |
| `lock_player` | `enabled` (`bool`), `player` / `steamid`, `death_delay`, `round_lead`, `save_skip`, `enemy_save_skip`, `halftime_skip` | Enable/disable Player Lock and optionally update lock rules |
| `jump_round` | `round` (1-based `int`) or `delta` (`int`) | Jump to a specific round or relative round |
| `jump_kill` | `delta` (`int`, default `1`) | Jump to next/previous kill of locked player |
| `jump_tick` | `tick` (`int`) | Jump to a specific demo tick |
| `pause` / `resume` | — | Pause or resume demo playback (returns current `tick` and `round`) |
| `timescale` | `value` (`float`, `0.1`–`10.0`) | Set `demo_timescale` |
| `set_enemies` / `toggle_enemies` | `visible` (`bool` for `set_enemies`) | Show/hide enemies on radar |
| `voice` | `mode`, `hud_enabled`, `enemy_reaction`, `enemy_reaction_sec`, `mute`, `unmute`, `solo`, `unsolo`, `clear_mixer` (`bool`) | Configure voice mode and per-player mute/solo (name or SteamID, string or list) |
| `cancel_skip` / `skip_now` | — | Cancel active skip countdown or skip death-wait immediately |
| `reset_layout` | — | Reset HUD layout positions and scales |
| `netcon` | `cmd` (`string`) | Send raw console command to CS2 `-netconport` (disabled by default; requires `"allow_raw_netcon": true` in `launcher_config.json`) |
| `disconnect` / `quit_cs2` | — | Restore cvars and disconnect from demo or quit CS2 |
| `focus` / `minimize` / `quit` | — | Focus, minimize, or close the TruePOV launcher |

### Example

```bash
TOKEN=$(cat api_token)

# 1. Configure settings
curl -X POST http://127.0.0.1:8766/settings \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"hud_color": 12, "voice_mode": "team", "player_lock_delay": 3, "halftime_skip": true}'

# 2. Load a demo, lock onto a player, and launch CS2
curl -X POST http://127.0.0.1:8766/control \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"action": "load", "demo": "C:\\demos\\match.dem", "lock_player": "PlayerName", "watch": true, "minimize": true}'

# 3. Poll playback and match status
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8766/status
```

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
