from __future__ import annotations

import hmac
import http.server
import json
import math
import threading
import time
import urllib.parse
from collections import deque

from truepov.config import (
    BASE_DIR,
    LOCAL_HTTP_PORT,
    _MAX_API_BODY_BYTES,
    _MAX_GSI_BODY_BYTES,
    _is_allowed_loopback_host,
)
from truepov.models import SyncState


_MAX_HTTP_CONCURRENT_CONNS = 64
_MAX_SSE_SUBSCRIBERS = 32
_SSE_KEEPALIVE_SEC = 15.0


def _reject_json_constant(token: str):
    raise ValueError(f"Non-standard JSON constant not allowed: {token}")


def _safe_urlsplit(raw_path: str) -> urllib.parse.SplitResult | None:
    try:
        return urllib.parse.urlsplit(raw_path)
    except ValueError:
        return None


class EventBroadcaster:
    def __init__(self, maxlen: int = 64):
        self._cond = threading.Condition()
        self._closed = False
        self._seq = 0
        self._subscribers = 0
        self._ever_subscribed = False
        self._history: deque[tuple[int, str, bytes]] = deque(maxlen=maxlen)

    def publish(self, event_name: str, data: dict) -> int:
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False)
        with self._cond:
            if self._closed:
                return self._seq
            self._seq += 1
            seq = self._seq
            raw = f"id: {seq}\nevent: {event_name}\ndata: {payload}\n\n".encode("utf-8")
            self._history.append((seq, event_name, raw))
            self._cond.notify_all()
            return seq

    def close(self) -> None:
        with self._cond:
            if self._closed:
                return
            self._closed = True
            self._cond.notify_all()

    def current_seq(self) -> int:
        with self._cond:
            return self._seq

    def has_subscribers(self) -> bool:
        with self._cond:
            return self._subscribers > 0

    def has_ever_subscribed(self) -> bool:
        with self._cond:
            return self._ever_subscribed

    def add_subscriber(self) -> None:
        with self._cond:
            self._subscribers += 1
            self._ever_subscribed = True

    def try_add_subscriber(self, max_subscribers: int = _MAX_SSE_SUBSCRIBERS) -> bool:
        with self._cond:
            if self._subscribers >= max_subscribers:
                return False
            self._subscribers += 1
            self._ever_subscribed = True
            return True

    def remove_subscriber(self) -> None:
        with self._cond:
            self._subscribers = max(0, self._subscribers - 1)

    def has_history_gap(self, last_seq: int) -> bool:
        with self._cond:
            if last_seq >= self._seq:
                return False
            if not self._history:
                return True
            return self._history[0][0] > last_seq + 1

    def wait_next(self, last_seq: int, timeout: float = 15.0) -> tuple[list[tuple[int, str, bytes]], bool]:
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                pending = [item for item in self._history if item[0] > last_seq]
                if pending:
                    return (pending, self._closed)
                if self._closed:
                    return ([], True)
                rem = deadline - time.monotonic()
                if rem <= 0.0:
                    return ([], False)
                self._cond.wait(timeout=rem)


class LocalHttpHandler(http.server.BaseHTTPRequestHandler):
    sync_state: SyncState = None
    api_handler = None
    api_token: str | None = None
    event_broadcaster: EventBroadcaster | None = None

    def setup(self):
        try:
            self.request.settimeout(1.0)
        except OSError:
            pass
        super().setup()

    def _send_json(self, status: int, data: dict):
        try:
            body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError):
            status = 500
            body = b'{"ok": false, "error": "Failed to serialize response"}'
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def _check_loopback_origin(self) -> tuple[int, dict] | None:
        host_vals = self.headers.get_all("Host") or []
        if len(host_vals) != 1:
            return (403, {"ok": False, "error": "Forbidden host"})
        host = (host_vals[0] or "").strip().lower()
        if not _is_allowed_loopback_host(host, self.server.server_port):
            return (403, {"ok": False, "error": "Forbidden host"})
        if self.headers.get("Origin") is not None or self.headers.get("Sec-Fetch-Site") is not None:
            return (403, {"ok": False, "error": "Browser requests are not allowed"})
        return None

    def _check_api_security(self) -> tuple[int, dict] | None:
        origin_err = self._check_loopback_origin()
        if origin_err is not None:
            return origin_err
        if self.api_token:
            auth = (self.headers.get("Authorization") or "").strip()
            if auth.lower().startswith("bearer "):
                provided = auth[7:].strip()
            else:
                provided = (self.headers.get("X-TruePOV-Token") or "").strip()
            if not provided or not hmac.compare_digest(
                provided.encode("utf-8"),
                self.api_token.encode("utf-8"),
            ):
                return (401, {"ok": False, "error": "Unauthorized"})
        return None

    def _read_bounded_body(
        self,
        max_bytes: int,
        *,
        require_json_content_type: bool = False,
    ) -> tuple[bytes | None, tuple[int, dict] | None]:
        if self.headers.get("Transfer-Encoding") is not None:
            return (None, (411, {"ok": False, "error": "Transfer-Encoding is not supported; provide Content-Length"}))
        cl_vals = self.headers.get_all("Content-Length") or []
        if len(cl_vals) > 1:
            return (None, (400, {"ok": False, "error": "Duplicate Content-Length header"}))
        try:
            length = int(cl_vals[0]) if cl_vals else 0
        except ValueError:
            return (None, (400, {"ok": False, "error": "Invalid Content-Length"}))
        if length < 0:
            return (None, (400, {"ok": False, "error": "Invalid Content-Length"}))
        if length > max_bytes:
            return (None, (413, {"ok": False, "error": "Request body too large"}))
        if length == 0:
            return (b"", None)
        if require_json_content_type:
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                return (None, (415, {"ok": False, "error": "Content-Type must be application/json"}))
        try:
            data = self.rfile.read(length)
        except OSError:
            return (None, None)
        if len(data) < length:
            return (None, (400, {"ok": False, "error": "Incomplete request body"}))
        return (data, None)

    def _handle_api(self, method: str):
        if self.api_handler is None:
            self._send_json(404, {"ok": False, "error": "API not enabled"})
            return
        sec_err = self._check_api_security()
        if sec_err is not None:
            self._send_json(sec_err[0], sec_err[1])
            return
        parsed = _safe_urlsplit(self.path)
        if parsed is None:
            self._send_json(400, {"ok": False, "error": "Malformed request URI"})
            return
        query = {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query).items() if v}
        payload: dict = {}
        if method in ("POST", "PATCH", "PUT"):
            raw_body, body_err = self._read_bounded_body(
                _MAX_API_BODY_BYTES,
                require_json_content_type=True,
            )
            if body_err is not None:
                self._send_json(body_err[0], body_err[1])
                return
            if raw_body is None:
                return
            if raw_body.strip():
                try:
                    decoded = json.loads(raw_body.decode("utf-8"), parse_constant=_reject_json_constant)
                except Exception:
                    self._send_json(400, {"ok": False, "error": "Invalid JSON body"})
                    return
                if not isinstance(decoded, dict):
                    self._send_json(400, {"ok": False, "error": "JSON body must be an object"})
                    return
                payload = decoded
        try:
            status, body = self.api_handler(method, parsed.path, query, payload)
        except Exception as e:
            self._send_json(500, {"ok": False, "error": str(e)})
            return
        self._send_json(status, body)

    def _handle_sse(self):
        if self.event_broadcaster is None:
            self._send_json(404, {"ok": False, "error": "Events not enabled"})
            return
        sec_err = self._check_api_security()
        if sec_err is not None:
            self._send_json(sec_err[0], sec_err[1])
            return
        parsed = _safe_urlsplit(self.path)
        if parsed is None:
            self._send_json(400, {"ok": False, "error": "Malformed request URI"})
            return
        query = urllib.parse.parse_qs(parsed.query)
        raw_filters = query.get("filter")
        event_filter: set[str] | None = None
        if raw_filters:
            names = {part.strip() for v in raw_filters for part in v.split(",") if part.strip()}
            if names:
                event_filter = names

        replay_from: int | None = None
        last_id_hdr = (self.headers.get("Last-Event-ID") or "").strip()
        if last_id_hdr:
            try:
                replay_from = int(last_id_hdr)
            except ValueError:
                replay_from = None

        if not self.event_broadcaster.try_add_subscriber():
            self._send_json(503, {"ok": False, "error": "Too many active event subscribers"})
            return
        try:
            cur_seq = self.event_broadcaster.current_seq()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                self.wfile.flush()
            except OSError:
                return
            self.close_connection = True

            try:
                self.request.settimeout(5.0)
            except OSError:
                pass

            can_replay = (
                replay_from is not None
                and 0 <= replay_from <= cur_seq
                and not self.event_broadcaster.has_history_gap(replay_from)
            )
            if can_replay:
                last_seq = replay_from
            else:
                last_seq = cur_seq
                if self.api_handler is not None and (event_filter is None or "status" in event_filter):
                    try:
                        status_code, status_body = self.api_handler("GET", "/status", {}, {})
                        if status_code == 200:
                            init_raw = (
                                f"id: {last_seq}\nevent: status\n"
                                f"data: {json.dumps(status_body, ensure_ascii=False, allow_nan=False)}\n\n"
                            ).encode("utf-8")
                            self.wfile.write(init_raw)
                            self.wfile.flush()
                    except OSError:
                        return
                    except Exception:
                        pass

            last_write_ts = time.monotonic()
            while True:
                wait_timeout = max(0.05, _SSE_KEEPALIVE_SEC - (time.monotonic() - last_write_ts))
                events, closed = self.event_broadcaster.wait_next(last_seq, timeout=wait_timeout)
                wrote_any = False
                if events:
                    try:
                        for seq, ev_name, raw in events:
                            last_seq = seq
                            if event_filter is None or ev_name in event_filter:
                                self.wfile.write(raw)
                                wrote_any = True
                        if wrote_any:
                            self.wfile.flush()
                            last_write_ts = time.monotonic()
                    except OSError:
                        break
                if not wrote_any and not closed and (time.monotonic() - last_write_ts) >= _SSE_KEEPALIVE_SEC:
                    try:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        last_write_ts = time.monotonic()
                    except OSError:
                        break
                if closed:
                    break
        finally:
            self.event_broadcaster.remove_subscriber()

    def _handle_openapi(self):
        sec_err = self._check_api_security()
        if sec_err is not None:
            self._send_json(sec_err[0], sec_err[1])
            return
        spec_path = BASE_DIR / "openapi.yaml"
        if not spec_path.is_file():
            self._send_json(404, {"ok": False, "error": "openapi.yaml not found"})
            return
        try:
            body = spec_path.read_bytes()
        except OSError as e:
            self._send_json(500, {"ok": False, "error": str(e)})
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/yaml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def do_OPTIONS(self):
        self._send_json(403, {"ok": False, "error": "Preflight not allowed"})

    def do_GET(self):
        parsed = _safe_urlsplit(self.path)
        if parsed is None:
            self._send_json(400, {"ok": False, "error": "Malformed request URI"})
            return
        req_path = parsed.path
        if req_path == "/events":
            self._handle_sse()
            return
        if req_path == "/openapi.yaml":
            self._handle_openapi()
            return
        self._handle_api("GET")

    def do_PATCH(self):
        self._handle_api("PATCH")

    def do_PUT(self):
        self._handle_api("PUT")

    def do_DELETE(self):
        self._handle_api("DELETE")

    @staticmethod
    def _parse_vec3(raw) -> tuple[float, float, float] | None:
        if not isinstance(raw, str):
            return None
        parts = raw.split(",")
        if len(parts) < 2:
            return None
        try:
            fx = float(parts[0])
            fy = float(parts[1])
            fz = float(parts[2]) if len(parts) >= 3 else 0.0
        except ValueError:
            return None
        if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(fz)):
            return None
        return (round(fx, 1), round(fy, 1), round(fz, 1))

    @staticmethod
    def _extract_pose(p_obj: dict, prev_yaw: float) -> tuple[float, float, float, float] | None:
        pos_str = p_obj.get("position")
        if not pos_str:
            return None
        pos = LocalHttpHandler._parse_vec3(pos_str)
        if pos is None:
            return None
        yaw = prev_yaw
        fwd_str = p_obj.get("forward")
        if isinstance(fwd_str, str) and fwd_str:
            fparts = fwd_str.split(",")
            if len(fparts) >= 2:
                try:
                    fx, fy = float(fparts[0]), float(fparts[1])
                    if math.isfinite(fx) and math.isfinite(fy) and (abs(fx) > 1e-6 or abs(fy) > 1e-6):
                        yaw = round(math.degrees(math.atan2(fy, fx)), 1)
                except ValueError:
                    pass
        return (*pos, yaw)

    @classmethod
    def _ingest_player(
        cls,
        sid_s: str,
        p_obj: dict,
        prev_poses: dict[str, tuple[float, float, float, float]],
        pose_map: dict[str, tuple[float, float, float, float]],
        observer_slots: dict[str, int],
        p_names: dict[str, str],
    ) -> None:
        slot_raw = p_obj.get("observer_slot")
        if slot_raw is not None and not isinstance(slot_raw, bool) and sid_s not in observer_slots:
            try:
                observer_slots[sid_s] = int(slot_raw)
            except (TypeError, ValueError, OverflowError):
                pass
        pname_raw = p_obj.get("name")
        if isinstance(pname_raw, str) and pname_raw and sid_s not in p_names:
            p_names[sid_s] = pname_raw
        st = p_obj.get("state")
        if isinstance(st, dict):
            hp_raw = st.get("health", 1)
            try:
                if isinstance(hp_raw, bool):
                    hp_val = 1
                else:
                    hp_val = float(hp_raw)
                if math.isfinite(hp_val) and hp_val <= 0:
                    return
            except (TypeError, ValueError):
                pass
        if sid_s not in pose_map:
            prev_yaw = prev_poses[sid_s][3] if sid_s in prev_poses else 0.0
            pose = cls._extract_pose(p_obj, prev_yaw)
            if pose is not None:
                pose_map[sid_s] = pose

    def do_POST(self):
        parsed = _safe_urlsplit(self.path)
        if parsed is None:
            self._send_json(400, {"ok": False, "error": "Malformed request URI"})
            return
        parsed_path = parsed.path
        if parsed_path != "/":
            if self.api_handler is not None:
                self._handle_api("POST")
            else:
                self._send_json(404, {"ok": False, "error": "API not enabled"})
            return
        origin_err = self._check_loopback_origin()
        if origin_err is not None:
            self._send_json(origin_err[0], origin_err[1])
            return
        body, body_err = self._read_bounded_body(_MAX_GSI_BODY_BYTES)
        if body_err is not None:
            self._send_json(body_err[0], body_err[1])
            return
        if body is None:
            return
        try:
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except OSError:
            return
        try:
            payload = json.loads(body.decode("utf-8"), parse_constant=_reject_json_constant)
        except Exception:
            return
        if not isinstance(payload, dict):
            return

        now = time.monotonic()
        with self.sync_state.lock:
            self.sync_state.gsi_connected = True
            self.sync_state.gsi_last_ts = now
            raw_player = payload.get("player")
            player = raw_player if isinstance(raw_player, dict) else {}
            self.sync_state.activity = str(player.get("activity", ""))
            sid = player.get("steamid")
            if isinstance(sid, (str, int)) and not isinstance(sid, bool) and str(sid):
                self.sync_state.observed_steamid = str(sid)
            else:
                sid = None
            raw_mp = payload.get("map")
            mp = raw_mp if isinstance(raw_mp, dict) else {}
            if "round" in mp and not isinstance(mp["round"], bool):
                try:
                    self.sync_state.round_num = int(mp["round"])
                except (TypeError, ValueError, OverflowError):
                    pass

            pose_map: dict[str, tuple[float, float, float, float]] = {}

            prev_poses = self.sync_state.gsi_live_poses
            raw_allp = payload.get("allplayers")
            allp = raw_allp if isinstance(raw_allp, dict) else {}
            observer_slots: dict[str, int] = {}
            p_names: dict[str, str] = {}
            for p_sid, p_obj in allp.items():
                if not isinstance(p_obj, dict):
                    continue
                self._ingest_player(str(p_sid), p_obj, prev_poses, pose_map, observer_slots, p_names)

            if sid is not None:
                self._ingest_player(str(sid), player, prev_poses, pose_map, observer_slots, p_names)

            if observer_slots:
                if allp:
                    self.sync_state.gsi_observer_slots = observer_slots
                else:
                    merged_slots = dict(self.sync_state.gsi_observer_slots)
                    merged_slots.update(observer_slots)
                    self.sync_state.gsi_observer_slots = merged_slots
            if p_names:
                if allp:
                    self.sync_state.gsi_player_names = p_names
                else:
                    merged_names = dict(self.sync_state.gsi_player_names)
                    merged_names.update(p_names)
                    self.sync_state.gsi_player_names = merged_names

            if pose_map and pose_map != prev_poses:
                self.sync_state.gsi_live_poses = pose_map
                self.sync_state.gsi_last_change_ts = now
                self.sync_state.gsi_pos_seq += 1

            bomb_obj = payload.get("bomb")
            pc = payload.get("phase_countdowns")
            cur_phase = str(pc.get("phase", "")) if isinstance(pc, dict) else ""
            ends_raw = pc.get("phase_ends_in") if isinstance(pc, dict) else None
            if ends_raw is None and isinstance(bomb_obj, dict) and bomb_obj.get("countdown") is not None:
                cur_phase = f"bomb:{bomb_obj.get('state', '')}"
                ends_raw = bomb_obj.get("countdown")
            if ends_raw is not None and not isinstance(ends_raw, bool):
                try:
                    ends_f = float(ends_raw)
                    if not math.isfinite(ends_f):
                        ends_f = None
                except (TypeError, ValueError):
                    ends_f = None
                if ends_f is not None:
                    prev_phase = self.sync_state.gsi_phase
                    prev_ends = self.sync_state.gsi_phase_ends_in
                    if cur_phase == prev_phase and 0.0 < (prev_ends - ends_f) <= 2.0:
                        wall_dt = (now - self.sync_state.gsi_timer_ts) if self.sync_state.gsi_timer_ts > 0.0 else 0.0
                        self.sync_state.gsi_timer_seq += 1
                        self.sync_state.gsi_timer_delta_sec = prev_ends - ends_f
                        self.sync_state.gsi_timer_wall_dt = wall_dt
                        self.sync_state.gsi_timer_ts = now
                    elif cur_phase != prev_phase or self.sync_state.gsi_timer_ts == 0.0:
                        self.sync_state.gsi_timer_ts = now
                    self.sync_state.gsi_phase = cur_phase
                    self.sync_state.gsi_phase_ends_in = ends_f
                    self.sync_state.gsi_phase_ts = now

    def log_message(self, format, *args):
        return


def start_local_http_server(
    sync_state: SyncState,
    api_handler=None,
    api_token: str | None = None,
    event_broadcaster: EventBroadcaster | None = None,
    port: int = LOCAL_HTTP_PORT,
):
    class BoundHandler(LocalHttpHandler):
        pass

    class ExclusiveHTTPServer(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False
        request_queue_size = 64

        def __init__(self, server_address, RequestHandlerClass):
            self._conn_sem = threading.BoundedSemaphore(_MAX_HTTP_CONCURRENT_CONNS)
            super().__init__(server_address, RequestHandlerClass)

        def process_request(self, request, client_address):
            if not self._conn_sem.acquire(blocking=False):
                try:
                    busy_body = b'{"ok": false, "error": "Busy"}'
                    request.settimeout(0.2)
                    request.sendall(
                        b"HTTP/1.1 503 Service Unavailable\r\n"
                        b"Content-Type: application/json; charset=utf-8\r\n"
                        + f"Content-Length: {len(busy_body)}\r\n".encode("ascii")
                        + b"Connection: close\r\n\r\n"
                        + busy_body
                    )
                except OSError:
                    pass
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except Exception:
                self._conn_sem.release()
                self.shutdown_request(request)

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                self._conn_sem.release()

    BoundHandler.sync_state = sync_state
    BoundHandler.api_handler = staticmethod(api_handler) if api_handler else None
    BoundHandler.api_token = api_token
    BoundHandler.event_broadcaster = event_broadcaster
    server = ExclusiveHTTPServer(("127.0.0.1", port), BoundHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server
