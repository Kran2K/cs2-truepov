from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterator

DEFAULT_API_URL = "http://127.0.0.1:8766"


class TruePOVError(RuntimeError):
    def __init__(self, status: int, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.status = int(status)
        self.message = str(message)
        self.errors = list(errors) if errors else []


def _default_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _is_loopback_http_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return False
    if parsed.scheme.lower() != "http":
        return False
    host = (parsed.hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def _discover_api_info(app_dir: Path) -> tuple[str | None, Path | None]:
    info_path = app_dir / "api_info.json"
    if not info_path.is_file():
        return (None, None)
    try:
        info = json.loads(info_path.read_text(encoding="utf-8"))
        if isinstance(info, dict):
            raw_url = str(info["api_url"]).strip() if info.get("api_url") else ""
            api_url = raw_url if (raw_url and _is_loopback_http_url(raw_url)) else None
            tok_path: Path | None = None
            if info.get("token_path"):
                try:
                    app_root = app_dir.resolve()
                    raw_tok = Path(str(info["token_path"]))
                    cand = (raw_tok if raw_tok.is_absolute() else (app_root / raw_tok)).resolve()
                    cand.relative_to(app_root)
                    tok_path = cand
                except (OSError, ValueError):
                    tok_path = None
            return (api_url, tok_path)
    except (OSError, ValueError):
        pass
    return (None, None)


def _reject_json_constant(token: str):
    raise ValueError(f"Non-standard JSON constant not allowed: {token}")


def _raise_http_error(e: urllib.error.HTTPError) -> None:
    try:
        raw = e.read().decode("utf-8", errors="replace")
    finally:
        e.close()
    errs: list[str] | None = None
    try:
        body = json.loads(raw, parse_constant=_reject_json_constant)
        if isinstance(body, dict):
            msg = str(body.get("error") or f"HTTP {e.code}")
            if isinstance(body.get("errors"), list):
                errs = [str(item) for item in body["errors"]]
        else:
            msg = raw.strip() or f"HTTP {e.code}"
    except ValueError:
        msg = raw.strip() or f"HTTP {e.code}"
    raise TruePOVError(e.code, msg, errs) from None


class TruePOVClient:
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        *,
        app_dir: Path | str | None = None,
        timeout: float = 10.0,
    ):
        root = Path(app_dir) if app_dir is not None else _default_app_dir()
        discovered_url, discovered_token_path = _discover_api_info(root)

        env_url = os.environ.get("TRUEPOV_API_URL", "").strip()
        self.base_url = (base_url or env_url or discovered_url or DEFAULT_API_URL).rstrip("/")

        try:
            host = (urllib.parse.urlsplit(self.base_url).hostname or "").lower()
        except ValueError:
            host = ""
        is_loopback = host in ("127.0.0.1", "localhost", "::1")

        if token is not None:
            self.token = token.strip()
        else:
            env_tok = os.environ.get("TRUEPOV_API_TOKEN", "").strip()
            if env_tok:
                self.token = env_tok
            elif is_loopback:
                tok_path = discovered_token_path or (root / "api_token")
                try:
                    self.token = tok_path.read_text(encoding="utf-8").strip() if tok_path.is_file() else ""
                except OSError:
                    self.token = ""
            else:
                self.token = ""

        self.timeout = float(timeout)
        self._opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if is_loopback
            else urllib.request.build_opener()
        )

    def _headers(self, *, json_body: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, object] | None = None,
        payload: dict | None = None,
    ) -> dict:
        url = f"{self.base_url}{path}"
        if query:
            clean_q = {k: str(v) for k, v in query.items() if v is not None and str(v) != ""}
            if clean_q:
                url = f"{url}?{urllib.parse.urlencode(clean_q)}"
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, allow_nan=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers=self._headers(json_body=data is not None),
            method=method.upper(),
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read(16 * 1024 * 1024 + 1)
                if len(raw_bytes) > 16 * 1024 * 1024:
                    raise TruePOVError(502, "Response body too large")
                if not raw_bytes:
                    return {}
                try:
                    parsed = json.loads(raw_bytes.decode("utf-8"), parse_constant=_reject_json_constant)
                except (UnicodeDecodeError, ValueError) as exc:
                    raise TruePOVError(502, f"Invalid JSON response: {exc}") from None
                if not isinstance(parsed, dict):
                    raise TruePOVError(502, "Expected JSON object response")
                return parsed
        except urllib.error.HTTPError as e:
            _raise_http_error(e)

    def status(self) -> dict:
        return self._request_json("GET", "/status")

    def demo_rounds(self) -> dict:
        return self._request_json("GET", "/demo/rounds")

    def demo_kills(self, player: str | None = None, round_num: int | None = None) -> dict:
        return self._request_json("GET", "/demo/kills", query={"player": player, "round": round_num})

    def get_settings(self) -> dict:
        return self._request_json("GET", "/settings")

    def update_settings(self, updates: dict) -> dict:
        return self._request_json("POST", "/settings", payload=updates)

    def reset_layout(self) -> dict:
        return self._request_json("POST", "/settings/reset_layout", payload={})

    def reset_settings(self, *, launcher: bool = False) -> dict:
        return self._request_json("POST", "/settings/reset", payload={"launcher": bool(launcher)})

    def list_presets(self) -> dict:
        return self._request_json("GET", "/presets")

    def save_preset(self, name: str, settings: dict | None = None) -> dict:
        body: dict = {"name": name}
        if settings is not None:
            body["settings"] = settings
        return self._request_json("POST", "/presets", payload=body)

    def apply_preset(self, name: str) -> dict:
        encoded = urllib.parse.quote(name, safe="")
        return self._request_json("POST", f"/presets/{encoded}/apply", payload={})

    def delete_preset(self, name: str) -> dict:
        encoded = urllib.parse.quote(name, safe="")
        return self._request_json("DELETE", f"/presets/{encoded}")

    def control(self, action: str, **params) -> dict:
        payload = {"action": action, **params}
        return self._request_json("POST", "/control", payload=payload)

    def load(
        self,
        demo: str | Path,
        *,
        watch: bool = False,
        lock_player: str | None = None,
        minimize: bool = False,
        focus: bool = True,
    ) -> dict:
        demo_path = str(Path(demo).expanduser().resolve())
        params: dict[str, object] = {
            "demo": demo_path,
            "watch": bool(watch),
            "minimize": bool(minimize),
            "focus": bool(focus),
        }
        if lock_player:
            params["lock_player"] = lock_player
        return self.control("load", **params)

    def watch(self, *, lock_player: str | None = None, minimize: bool = False) -> dict:
        params: dict[str, object] = {"minimize": bool(minimize)}
        if lock_player:
            params["lock_player"] = lock_player
        return self.control("watch", **params)

    def lock_player(self, player: str | None = None, *, enabled: bool = True, **rules) -> dict:
        params: dict[str, object] = {"enabled": bool(enabled), **rules}
        if player is not None:
            params["player"] = player
        return self.control("lock_player", **params)

    def spec_player(self, player: str) -> dict:
        return self.control("spec_player", player=player)

    def jump_round(self, round_num: int | None = None, *, delta: int = 1) -> dict:
        if round_num is not None:
            return self.control("jump_round", round=int(round_num))
        return self.control("jump_round", delta=int(delta))

    def jump_kill(self, kill_num: int | None = None, *, delta: int = 1) -> dict:
        if kill_num is not None:
            return self.control("jump_kill", kill=int(kill_num))
        return self.control("jump_kill", delta=int(delta))

    def jump_death(self, death_num: int | None = None, *, delta: int = 1) -> dict:
        if death_num is not None:
            return self.control("jump_death", death=int(death_num))
        return self.control("jump_death", delta=int(delta))

    def jump_tick(self, tick: int) -> dict:
        return self.control("jump_tick", tick=int(tick))

    def pause(self) -> dict:
        return self.control("pause")

    def resume(self) -> dict:
        return self.control("resume")

    def timescale(self, value: float) -> dict:
        return self.control("timescale", value=float(value))

    def set_enemies(self, visible: bool) -> dict:
        return self.control("set_enemies", visible=bool(visible))

    def toggle_enemies(self) -> dict:
        return self.control("toggle_enemies")

    def set_edit_mode(self, enabled: bool) -> dict:
        return self.control("set_edit_mode", enabled=bool(enabled))

    def toggle_edit_mode(self) -> dict:
        return self.control("toggle_edit_mode")

    def voice(self, **params) -> dict:
        return self.control("voice", **params)

    def cancel_skip(self) -> dict:
        return self.control("cancel_skip")

    def skip_now(self) -> dict:
        return self.control("skip_now")

    def openapi_yaml(self) -> str:
        req = urllib.request.Request(
            f"{self.base_url}/openapi.yaml",
            headers=self._headers(json_body=False),
            method="GET",
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            _raise_http_error(e)

    def events(
        self,
        filters: list[str] | tuple[str, ...] | None = None,
        *,
        last_event_id: int | None = None,
        timeout: float | None = 30.0,
    ) -> Iterator[tuple[int | None, str, dict]]:
        url = f"{self.base_url}/events"
        if filters:
            url = f"{url}?{urllib.parse.urlencode({'filter': ','.join(filters)})}"
        headers = self._headers(json_body=False)
        if last_event_id is not None:
            headers["Last-Event-ID"] = str(int(last_event_id))
        req = urllib.request.Request(url, headers=headers, method="GET")

        def _parse_event_data(lines: list[str]) -> dict:
            raw_data = "\n".join(lines)
            try:
                parsed = json.loads(raw_data, parse_constant=_reject_json_constant)
                return parsed if isinstance(parsed, dict) else {"value": parsed}
            except ValueError:
                return {"raw": raw_data}

        try:
            with self._opener.open(req, timeout=timeout) as resp:
                ev_id: int | None = None
                ev_name = "message"
                data_lines: list[str] = []
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                    if line == "":
                        if data_lines:
                            yield (ev_id, ev_name, _parse_event_data(data_lines))
                        ev_id = None
                        ev_name = "message"
                        data_lines = []
                        continue
                    if line.startswith(":"):
                        continue
                    if line.startswith("id:"):
                        try:
                            ev_id = int(line[3:].strip())
                        except ValueError:
                            ev_id = None
                    elif line.startswith("event:"):
                        ev_name = line[6:].strip() or "message"
                    elif line.startswith("data:"):
                        val = line[5:]
                        data_lines.append(val[1:] if val.startswith(" ") else val)
        except urllib.error.HTTPError as e:
            _raise_http_error(e)


def _print_json(obj: object) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="truepov_client", description="CLI client for the TruePOV Local HTTP API.")
    parser.add_argument("--url", default=None, help="Override API base URL")
    parser.add_argument("--token", default=None, help="Override API bearer token")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Show live status snapshot")
    sub.add_parser("rounds", help="List demo rounds metadata")

    p_kills = sub.add_parser("kills", help="List demo kills metadata")
    p_kills.add_argument("--player", default=None, help="Filter by player name or SteamID")
    p_kills.add_argument("--round", dest="round_num", type=int, default=None, help="Filter by 1-based round number")

    p_settings = sub.add_parser("settings", help="Read or update settings")
    p_settings.add_argument("--set", dest="set_json", default=None, help="JSON object of settings to update")

    p_presets = sub.add_parser("presets", help="Manage settings presets")
    p_presets.add_argument("action", nargs="?", default="list", choices=["list", "save", "apply", "delete"])
    p_presets.add_argument("name", nargs="?", default=None)

    p_load = sub.add_parser("load", help="Load a demo file")
    p_load.add_argument("demo")
    p_load.add_argument("--watch", action="store_true")
    p_load.add_argument("--lock-player", dest="lock_player", default=None)
    p_load.add_argument("--minimize", action="store_true")

    p_watch = sub.add_parser("watch", help="Launch CS2 for the loaded demo")
    p_watch.add_argument("--lock-player", dest="lock_player", default=None)
    p_watch.add_argument("--minimize", action="store_true")

    p_ctl = sub.add_parser("control", help="Send a raw /control action")
    p_ctl.add_argument("action")
    p_ctl.add_argument("--params", default="{}", help="JSON object of extra action parameters")

    p_ev = sub.add_parser("events", help="Stream Server-Sent Events (SSE)")
    p_ev.add_argument("--filter", default=None, help="Comma-separated event names")
    p_ev.add_argument("--last-event-id", dest="last_event_id", type=int, default=None)

    args = parser.parse_args(argv)
    client = TruePOVClient(base_url=args.url, token=args.token)

    try:
        if args.cmd == "status":
            _print_json(client.status())
        elif args.cmd == "rounds":
            _print_json(client.demo_rounds())
        elif args.cmd == "kills":
            _print_json(client.demo_kills(player=args.player, round_num=args.round_num))
        elif args.cmd == "settings":
            if args.set_json is not None:
                parsed_set = json.loads(args.set_json, parse_constant=_reject_json_constant)
                if not isinstance(parsed_set, dict):
                    raise ValueError("--set must be a JSON object")
                _print_json(client.update_settings(parsed_set))
            else:
                _print_json(client.get_settings())
        elif args.cmd == "presets":
            if args.action == "list":
                _print_json(client.list_presets())
            elif not args.name:
                print(f"Preset name required for '{args.action}'", file=sys.stderr)
                return 2
            elif args.action == "save":
                _print_json(client.save_preset(args.name))
            elif args.action == "apply":
                _print_json(client.apply_preset(args.name))
            elif args.action == "delete":
                _print_json(client.delete_preset(args.name))
        elif args.cmd == "load":
            _print_json(
                client.load(args.demo, watch=args.watch, lock_player=args.lock_player, minimize=args.minimize)
            )
        elif args.cmd == "watch":
            _print_json(client.watch(lock_player=args.lock_player, minimize=args.minimize))
        elif args.cmd == "control":
            extra = json.loads(args.params, parse_constant=_reject_json_constant)
            if not isinstance(extra, dict):
                raise ValueError("--params must be a JSON object")
            if "action" in extra:
                raise ValueError("--params must not override 'action'")
            _print_json(client.control(args.action, **extra))
        elif args.cmd == "events":
            filters = [s.strip() for s in args.filter.split(",") if s.strip()] if args.filter else None
            for ev_id, ev_name, data in client.events(filters=filters, last_event_id=args.last_event_id):
                print(json.dumps({"id": ev_id, "event": ev_name, "data": data}, ensure_ascii=False), flush=True)
    except ValueError as e:
        print(f"Invalid argument: {e}", file=sys.stderr)
        return 2
    except TruePOVError as e:
        print(f"Error ({e.status}): {e.message}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError) as e:
        print(f"Connection error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
