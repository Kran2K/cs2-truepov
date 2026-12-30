from __future__ import annotations

import argparse
import ctypes
import http.client
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from truepov.config import (
    LOCAL_HTTP_PORT,
    atomic_write_text,
    get_app_dir,
    is_loopback_http_url,
    migrate_overlay_cfg_keys,
    resolve_player_record,
    validate_overlay_cfg_updates,
)
from truepov.i18n import LANGUAGE_CODES, is_supported_language

GITHUB_LATEST_RELEASE_URL = "https://api.github.com/repos/Kran2K/cs2-truepov/releases/latest"
UPDATE_DOWNLOAD_URL = "https://truepov.app/"
_VERSION_RE = re.compile(r"^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-.](.+))?$", re.ASCII)
_PRESET_NAME_RE = re.compile(r"^[A-Za-z0-9 _.-]{1,64}$")
_DEMO_SUFFIXES = (".dem", ".dem.zst", ".zip")
_MAX_RELEASE_RESPONSE_BYTES = 256 * 1024

API_ROUTES: tuple[str, ...] = (
    "/status",
    "/events",
    "/settings",
    "/settings/reset_layout",
    "/settings/reset",
    "/demo/rounds",
    "/demo/kills",
    "/presets",
    "/presets/{name}/apply",
    "/presets/{name}",
    "/control",
    "/openapi.yaml",
)

CONTROL_ACTIONS: tuple[str, ...] = (
    "load",
    "watch",
    "lock_player",
    "spec_player",
    "jump_round",
    "jump_kill",
    "jump_death",
    "jump_tick",
    "pause",
    "resume",
    "timescale",
    "set_enemies",
    "toggle_enemies",
    "set_edit_mode",
    "toggle_edit_mode",
    "voice",
    "cancel_skip",
    "skip_now",
    "reset_layout",
    "reset_settings",
    "apply_preset",
    "netcon",
    "disconnect",
    "quit_cs2",
    "focus",
    "restore",
    "minimize",
    "quit",
)

GSI_CFG_CONTENT = f""""CS2 TruePOV Radar Integration"
{{
    "uri" "http://127.0.0.1:{LOCAL_HTTP_PORT}"
    "timeout" "5.0"
    "buffer" "0.0"
    "throttle" "0.01"
    "heartbeat" "10.0"
    "data"
    {{
        "provider"                  "1"
        "map"                       "1"
        "round"                     "1"
        "player_id"                 "1"
        "player_state"              "1"
        "player_weapons"            "1"
        "allplayers_id"             "1"
        "allplayers_state"          "1"
        "allplayers_position"       "1"
        "allplayers_weapons"        "1"
        "bomb"                      "1"
        "phase_countdowns"          "1"
    }}
}}
"""


def _api_error(status: int, message: str) -> tuple[int, dict]:
    return (status, {"ok": False, "error": message})


def _api_validation_error(errors: list[str]) -> tuple[int, dict]:
    return (400, {"ok": False, "error": "; ".join(errors), "errors": errors})


def _as_str_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x) for x in value]
    return [str(value)]


def _is_demo_filename(name: str) -> bool:
    return name.lower().endswith(_DEMO_SUFFIXES)


def _validate_preset_name(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    name = raw.strip()
    if not name or not _PRESET_NAME_RE.match(name) or name in (".", ".."):
        return None
    return name


def load_presets_file(presets_path: Path) -> dict[str, dict]:
    if not presets_path.is_file():
        return {}
    try:
        raw = json.loads(presets_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            presets: dict[str, dict] = {}
            any_migrated = False
            for k, v in raw.items():
                if not isinstance(v, dict):
                    continue
                entry = dict(v)
                ov_sub = entry.get("overlay")
                if isinstance(ov_sub, dict):
                    mig_ov, changed = migrate_overlay_cfg_keys(ov_sub)
                    if changed:
                        entry["overlay"] = mig_ov
                        any_migrated = True
                mig_flat, flat_changed = migrate_overlay_cfg_keys(entry)
                if flat_changed:
                    entry = mig_flat
                    any_migrated = True
                presets[str(k)] = entry
            if any_migrated:
                try:
                    save_presets_file(presets_path, presets)
                except OSError:
                    pass
            return presets
    except (OSError, ValueError):
        pass
    return {}


def save_presets_file(presets_path: Path, presets: dict[str, dict]) -> None:
    atomic_write_text(presets_path, json.dumps(presets, indent=2, ensure_ascii=False))


def _resolve_demo_player(data: dict, query: str) -> dict | None:
    return resolve_player_record(data.get("players", []), query)


def _tick_to_round_num(rounds: list[dict], tick: int) -> int | None:
    for ri, r in enumerate(rounds):
        start_t = int(r.get("start_tick") or 0) - 320
        end_t = int(r.get("end_tick") or 0) + 192
        nrs = r.get("next_round_start_tick")
        upper = max(end_t, int(nrs) - 1) if nrs is not None else end_t
        if start_t <= tick <= upper:
            return ri + 1
    return None


def _split_launch_args(raw: str) -> list[str]:
    text = raw.strip()
    if not text:
        return []
    try:
        tokens = shlex.split(text, posix=False)
    except ValueError:
        tokens = text.split()
    cleaned: list[str] = []
    for tok in tokens:
        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'"):
            tok = tok[1:-1]
        if tok:
            cleaned.append(tok)
    return cleaned


def get_app_version(*, allow_git: bool = True, app_dir: Path | None = None) -> str | None:
    """Return embedded release tag or (optionally) git tag when running from source."""
    root = app_dir if app_dir is not None else get_app_dir()
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "version.txt")
    candidates.append(root / "_internal" / "version.txt")
    candidates.append(root / "version.txt")
    for p in candidates:
        try:
            if p.is_file():
                txt = p.read_text(encoding="utf-8").strip()
                if txt:
                    return txt
        except OSError:
            pass

    if allow_git and not getattr(sys, "frozen", False):
        try:
            res = subprocess.run(
                ["git", "describe", "--tags", "--abbrev=0"],
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def get_app_version_fast() -> str | None:
    return get_app_version(allow_git=False)


def _parse_version(ver: str | None) -> tuple[tuple[int, int, int], int, tuple] | None:
    if not isinstance(ver, str) or not ver:
        return None
    m = _VERSION_RE.match(ver.strip())
    if not m:
        return None
    major = int(m.group(1))
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    pre_raw = m.group(4)
    if pre_raw is None:
        is_stable = 1
        pre_key: tuple = ()
    else:
        is_stable = 0
        pre_key = tuple(
            (0, int(part)) if (part.isascii() and part.isdigit()) else (1, part.lower())
            for part in re.split(r"[.-]", pre_raw)
            if part
        )
    return ((major, minor, patch), is_stable, pre_key)


def _is_newer_version(current: str | None, latest: str | None) -> bool:
    parsed_cur = _parse_version(current)
    parsed_lat = _parse_version(latest)
    if parsed_cur is None or parsed_lat is None:
        return False
    return parsed_lat > parsed_cur


def _fetch_latest_release_tag(current_version: str | None, timeout: float = 4.0) -> str | None:
    try:
        req = urllib.request.Request(
            GITHUB_LATEST_RELEASE_URL,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"cs2-truepov/{current_version or 'dev'}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read(_MAX_RELEASE_RESPONSE_BYTES + 1)
            if len(raw_bytes) > _MAX_RELEASE_RESPONSE_BYTES:
                return None
            data = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            return None
        if data.get("draft") or data.get("prerelease"):
            return None
        tag = str(data.get("tag_name") or "").strip()
        return tag or None
    except (OSError, ValueError, http.client.HTTPException):
        return None


def validate_settings_payload(
    payload: dict,
    *,
    current_overlay_cfg: dict | None = None,
) -> tuple[dict, dict, tuple[int, dict] | None]:
    if not isinstance(payload, dict):
        return ({}, {}, (400, {"ok": False, "error": "Settings payload must be a JSON object"}))

    launcher_updates: dict = {}
    overlay_updates: dict = {}

    if "launcher" in payload:
        if not isinstance(payload["launcher"], dict):
            return ({}, {}, (400, {"ok": False, "error": "'launcher' must be a JSON object"}))
        launcher_updates.update(payload["launcher"])
    if "overlay" in payload:
        if not isinstance(payload["overlay"], dict):
            return ({}, {}, (400, {"ok": False, "error": "'overlay' must be a JSON object"}))
        overlay_updates.update(payload["overlay"])

    for k, v in payload.items():
        if k in ("launcher", "overlay"):
            continue
        if k in ("insecure", "extra_args", "language", "allow_raw_netcon", "allow_extra_args"):
            launcher_updates[k] = v
        else:
            overlay_updates[k] = v

    errors: list[str] = []
    clean_launcher: dict = {}
    for k, v in launcher_updates.items():
        if k == "insecure":
            if not isinstance(v, bool):
                errors.append("'insecure' must be a boolean.")
            else:
                clean_launcher["insecure"] = v
        elif k == "extra_args":
            if not isinstance(v, str):
                errors.append("'extra_args' must be a string.")
            else:
                clean_launcher["extra_args"] = v.strip()
        elif k == "language":
            if not is_supported_language(v):
                errors.append(f"'language' must be one of {list(LANGUAGE_CODES)}.")
            else:
                clean_launcher["language"] = str(v).strip()
        elif k in ("allow_raw_netcon", "allow_extra_args"):
            errors.append(f"'{k}' can only be configured manually in launcher_config.json.")
        else:
            errors.append(f"Unknown launcher setting: {k}")

    clean_overlay, ov_errors = validate_overlay_cfg_updates(
        overlay_updates, current_cfg=current_overlay_cfg
    )
    errors.extend(ov_errors)
    if errors:
        return ({}, {}, _api_validation_error(errors))
    return (clean_launcher, clean_overlay, None)


def install_gsi_cfg(cs2_dir: Path) -> None:
    gsi_path = cs2_dir / "game" / "csgo" / "cfg" / "gamestate_integration_truepov.cfg"
    if gsi_path.parent.exists():
        txt = gsi_path.read_text(encoding="utf-8", errors="ignore") if gsi_path.exists() else ""
        if txt != GSI_CFG_CONTENT:
            atomic_write_text(gsi_path, GSI_CFG_CONTENT)


def stage_demo_for_cs2(raw_dem: Path, cs2_dir: Path) -> str:
    replays_dir = cs2_dir / "game" / "csgo" / "replays"
    replays_dir.mkdir(parents=True, exist_ok=True)
    candidates = ("truepov_active.dem", "truepov_active_2.dem", "truepov_active_3.dem")
    src_resolved = raw_dem.resolve()
    src_stat = raw_dem.stat()
    for name in candidates:
        dst = replays_dir / name
        if not dst.exists():
            continue
        try:
            if dst.resolve() == src_resolved:
                return f"replays/{name}"
            dst_stat = dst.stat()
            if dst_stat.st_size == src_stat.st_size and dst_stat.st_mtime_ns == src_stat.st_mtime_ns:
                return f"replays/{name}"
        except OSError:
            continue

    last_perm_err: PermissionError | None = None
    for name in candidates:
        dst = replays_dir / name
        try:
            if dst.exists():
                try:
                    os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
            shutil.copy2(raw_dem, dst)
            try:
                os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
            return f"replays/{name}"
        except PermissionError as e:
            last_perm_err = e
            continue
    if last_perm_err is not None:
        raise last_perm_err
    return f"replays/{candidates[0]}"


def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="TruePOV", add_help=True)
    parser.add_argument("demo", nargs="?", default=None, help="Optional demo file (.dem, .dem.zst, .zip)")
    parser.add_argument("--watch", action="store_true", help="Automatically launch CS2 once demo is ready")
    parser.add_argument("--lock-player", dest="lock_player", default=None, help="Lock onto player name or SteamID")
    parser.add_argument("--minimize", action="store_true", help="Minimize the launcher window")
    parser.add_argument("--preset", default=None, help="Apply a saved settings preset by name")
    return parser.parse_args(argv)


def _is_pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
            kernel32.GetExitCodeProcess.restype = ctypes.c_int
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_int
            h = kernel32.OpenProcess(0x1000, 0, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED -> elevated live process
            try:
                code = ctypes.c_uint32(0)
                if not kernel32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return False
                return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(h)
        except OSError:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _send_control_request(api_url: str, token: str, payload: dict) -> tuple[bool, int | None, str]:
    req = urllib.request.Request(
        f"{api_url.rstrip('/')}/control",
        data=json.dumps(payload, allow_nan=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    timeout = 10.0 if payload.get("action") in ("load", "watch") else 2.0
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            return (resp.status == 200, int(resp.status), "")
    except urllib.error.HTTPError as e:
        err_msg = f"HTTP {e.code}"
        try:
            body = json.loads(e.read().decode("utf-8", errors="replace"))
            if isinstance(body, dict) and body.get("error"):
                err_msg = f"HTTP {e.code}: {body['error']}"
        except (OSError, ValueError):
            pass
        finally:
            e.close()
        return (False, int(e.code), err_msg)
    except Exception as e:
        return (False, None, str(e))


def forward_to_running_instance(
    init_demo: Path | None,
    *,
    auto_watch: bool = False,
    lock_player: str | None = None,
    minimize: bool = False,
    preset: str | None = None,
    token_path: Path,
    info_path: Path,
    send_fn: Callable[[str, str, dict], tuple[bool, int | None, str]] = _send_control_request,
) -> bool:
    if not token_path.is_file():
        return False
    try:
        token = token_path.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    if not token:
        return False

    api_url = f"http://127.0.0.1:{LOCAL_HTTP_PORT}"
    try:
        if info_path.is_file():
            info = json.loads(info_path.read_text(encoding="utf-8"))
            if isinstance(info, dict):
                raw_pid = info.get("pid")
                if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) and not _is_pid_alive(raw_pid):
                    return False
                cand_url = str(info["api_url"]).strip() if info.get("api_url") else ""
                if cand_url and is_loopback_http_url(cand_url):
                    api_url = cand_url
    except (OSError, ValueError):
        pass

    actions: list[dict] = []
    if preset:
        actions.append({"action": "apply_preset", "name": preset})

    if init_demo is not None:
        payload: dict = {"action": "load", "demo": str(init_demo.resolve())}
        if auto_watch:
            payload["watch"] = True
        if lock_player:
            payload["lock_player"] = lock_player
        if minimize:
            payload["minimize"] = True
        actions.append(payload)
    elif auto_watch:
        payload = {"action": "watch"}
        if lock_player:
            payload["lock_player"] = lock_player
        if minimize:
            payload["minimize"] = True
        actions.append(payload)
    elif lock_player:
        actions.append({"action": "lock_player", "enabled": True, "player": lock_player})
        if minimize:
            actions.append({"action": "minimize"})
    elif minimize:
        actions.append({"action": "minimize"})
    elif not preset:
        actions.append({"action": "focus"})

    any_reached = False
    for act in actions:
        ok, status, err = send_fn(api_url, token, act)
        if status is None:
            return any_reached
        if not any_reached and status in (401, 403):
            return False
        any_reached = True
        if not ok:
            print(f"TruePOV control request failed ({act.get('action')}): {err}", file=sys.stderr)
            return True
    return any_reached
