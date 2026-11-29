# cs2-truepov

POV radar and input overlays for CS2 demos. Drop a `.dem` (`.zst`, `.zip`) file into the launcher to start.

CS2's default demo viewer shows a radar with both teams visible. TruePOV hides it via console and draws a simulated player radar on top, so you can see the exact radar info a player actually had in game.

Other tools out there are mostly built for recording, paid, difficult to install, or closed source, and YouTube POV channels only let you watch demos the uploader picked. This is just a simple, open-source tool you can use on any demo.

## Features

- **POV radar** — simulates an in game player radar instead of the spectator one
- **Keystrokes** — Mouse / WASD / control / space / shift input display
- **Velocity & accuracy graph** — check counter strafing and whether you stopped properly before shooting
- **Flash hit** — shows whether your flashes actually blinded enemies
- **Player lock** — lock onto one player and auto skip

## Usage

Requires Windows and Python 3.10+.
CS2 must be set to Windowed or Fullscreen Windowed mode since this runs as an overlay.

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Run `Start_TruePOV.bat` or `.venv\Scripts\python.exe truepov_launcher.py`, drop a demo file, and click Watch.

- `F7` — toggle enemy visibility on/off
- `F8` — settings / move and resize overlays

Keep `-insecure` checked and close any anti-cheat before launching, just in case.

The launcher sets `cl_drawhud_force_radar -1` to hide CS2's default radar. Run `cl_drawhud_force_radar 0` in the console to restore it when playing normal matches.

## Build

```bash
.venv\Scripts\python.exe tools/build_portable.py
```