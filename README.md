# cs2-truepov

POV radar and input overlays for Counter Strike 2 demos. Drop a `.dem` file into the launcher to start.

[Website](https://truepov.app/) · [Releases](../../releases) · [YouTube](https://www.youtube.com/@TruePOV-CS)

<img width="1330" height="453" alt="image" src="https://github.com/user-attachments/assets/4d78dc1a-2f36-49ca-a339-a677d690bdf7" />
CS2's default demo viewer shows a radar with both teams visible. TruePOV hides it via console and draws a simulated player radar on top, so you can see the exact radar info a player actually had in game.

Other tools out there are mostly built for recording, paid, difficult to install, or closed source, and YouTube POV channels only let you watch demos the uploader picked. This is just a simple, open-source tool you can use on any demo.

Use it to review your own demos, study your favorite players' POVs, or record demos for YouTube.

## Features
<img width="1049" height="732" alt="image" src="https://github.com/user-attachments/assets/41dc90cc-d71f-4d35-bfc4-58e19f4c8083" />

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

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

See [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md) for details on build provenance and signing scope.

## Support

If you use this tool in videos or streams, linking [truepov.app](https://truepov.app/) is appreciated.

If you find TruePOV useful, you can support development on [Ko-fi](https://ko-fi.com/kran2k).

## License

Licensed under the [GPL-3.0](LICENSE) license.
