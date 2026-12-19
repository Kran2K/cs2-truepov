from __future__ import annotations

import base64
import hashlib
import socket
import struct
import threading
import urllib.parse

WEB_OVERLAY_PORT = 8767
WEB_OVERLAY_URL = f"http://127.0.0.1:{WEB_OVERLAY_PORT}"
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_LAYERS = 7
_ALL_LAYERS_MASK = (1 << _MAX_LAYERS) - 1
_LAYER_ALIASES: dict[str, int] = {
    "0": 0,
    "radar": 0,
    "1": 1,
    "keys": 1,
    "keystrokes": 1,
    "2": 2,
    "strafe": 2,
    "velocity": 2,
    "3": 3,
    "flash": 3,
    "utility_hit": 3,
    "4": 4,
    "voice": 4,
    "5": 5,
    "next_round": 5,
    "skip": 5,
    "6": 6,
    "nade_chat": 6,
    "utility_chat": 6,
}


def parse_layers_mask(query: str) -> int:
    raw_vals = urllib.parse.parse_qs(query).get("layers")
    if not raw_vals:
        return _ALL_LAYERS_MASK
    tokens: list[str] = []
    for v in raw_vals:
        for part in v.split(","):
            t = part.strip().lower()
            if t:
                tokens.append(t)
    if not tokens:
        return _ALL_LAYERS_MASK
    mask = 0
    for t in tokens:
        if t in ("all", "*"):
            return _ALL_LAYERS_MASK
        lid = _LAYER_ALIASES.get(t)
        if lid is not None:
            mask |= 1 << lid
    return mask

_WEB_OVERLAY_HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
html, body {
  margin: 0;
  padding: 0;
  overflow: hidden;
  background: transparent;
  width: 100vw;
  height: 100vh;
}
#c {
  display: block;
  width: 100vw;
  height: 100vh;
}
</style>
</head>
<body>
<canvas id="c" width="1920" height="1080"></canvas>
<script>
(() => {
  const c = document.getElementById("c");
  const ctx = c.getContext("2d");
  const layers = [];
  for (let i = 0; i < 7; i++) {
    const lc = document.createElement("canvas");
    layers.push({ canvas: lc, ctx: lc.getContext("2d"), x: 0, y: 0, w: 0, h: 0 });
  }
  let ws = null;
  let retryTimer = null;

  function clearMain() {
    ctx.clearRect(0, 0, c.width, c.height);
  }

  function scheduleReconnect() {
    if (retryTimer !== null) return;
    retryTimer = setTimeout(() => {
      retryTimer = null;
      connect();
    }, 1000);
  }

  function connect() {
    if (ws !== null) {
      try { ws.close(); } catch (_) {}
      ws = null;
    }
    const sock = new WebSocket("ws://" + location.host + "/ws" + location.search);
    sock.binaryType = "arraybuffer";
    ws = sock;

    sock.onmessage = (ev) => {
      if (!(ev.data instanceof ArrayBuffer) || ev.data.byteLength < 6) return;
      const buf = ev.data;
      const dv = new DataView(buf);
      const canvasW = dv.getUint16(0, true);
      const canvasH = dv.getUint16(2, true);
      const visibleMask = dv.getUint8(4);
      const updatedCount = dv.getUint8(5);
      let off = 6;

      if (canvasW > 0 && canvasH > 0 && (c.width !== canvasW || c.height !== canvasH)) {
        c.width = canvasW;
        c.height = canvasH;
      }

      for (let i = 0; i < updatedCount; i++) {
        if (off + 10 > buf.byteLength) break;
        const lid = dv.getUint8(off);
        const hasPixels = dv.getUint8(off + 1);
        const x = dv.getInt16(off + 2, true);
        const y = dv.getInt16(off + 4, true);
        const w = dv.getUint16(off + 6, true);
        const h = dv.getUint16(off + 8, true);
        off += 10;

        const L = lid < 7 ? layers[lid] : null;
        if (L !== null) {
          L.x = x;
          L.y = y;
        }
        if (hasPixels === 1) {
          const nBytes = w * h * 4;
          if (off + nBytes > buf.byteLength) break;
          if (L !== null && w > 0 && h > 0) {
            if (L.canvas.width !== w || L.canvas.height !== h) {
              L.canvas.width = w;
              L.canvas.height = h;
            }
            const img = new ImageData(new Uint8ClampedArray(buf, off, nBytes), w, h);
            L.ctx.putImageData(img, 0, 0);
            L.w = w;
            L.h = h;
          }
          off += nBytes;
        }
      }

      ctx.clearRect(0, 0, c.width, c.height);
      if (visibleMask !== 0) {
        for (let lid = 0; lid < 7; lid++) {
          if ((visibleMask & (1 << lid)) !== 0) {
            const L = layers[lid];
            if (L.w > 0 && L.h > 0) {
              ctx.drawImage(L.canvas, L.x, L.y);
            }
          }
        }
      }
    };

    sock.onclose = () => {
      if (ws === sock) ws = null;
      clearMain();
      scheduleReconnect();
    };

    sock.onerror = () => {
      try { sock.close(); } catch (_) {}
    };
  }

  connect();
})();
</script>
</body>
</html>
""".encode("utf-8")


def _ws_encode_frame(opcode: int, payload: bytes) -> bytes:
    n = len(payload)
    b0 = 0x80 | (opcode & 0x0F)
    if n < 126:
        hdr = struct.pack("!BB", b0, n)
    elif n <= 0xFFFF:
        hdr = struct.pack("!BBH", b0, 126, n)
    else:
        hdr = struct.pack("!BBQ", b0, 127, n)
    return hdr + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except OSError:
            return None
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _ws_read_frame(sock: socket.socket) -> tuple[int, bytes] | None:
    hdr = _recv_exact(sock, 2)
    if hdr is None:
        return None
    b0, b1 = hdr[0], hdr[1]
    opcode = b0 & 0x0F
    masked = (b1 & 0x80) != 0
    length = b1 & 0x7F
    if length == 126:
        ext = _recv_exact(sock, 2)
        if ext is None:
            return None
        (length,) = struct.unpack("!H", ext)
    elif length == 127:
        ext = _recv_exact(sock, 8)
        if ext is None:
            return None
        (length,) = struct.unpack("!Q", ext)
    if length > 65536:
        return None
    mask_key = _recv_exact(sock, 4) if masked else b""
    if masked and mask_key is None:
        return None
    payload = _recv_exact(sock, length) if length > 0 else b""
    if payload is None:
        return None
    if masked and length > 0:
        unmasked = bytearray(length)
        for i in range(length):
            unmasked[i] = payload[i] ^ mask_key[i & 3]
        payload = bytes(unmasked)
    return (opcode, payload)


class _WsClient:
    def __init__(self, sock: socket.socket, allowed_mask: int = _ALL_LAYERS_MASK):
        self.sock = sock
        self.write_lock = threading.Lock()
        self.closed = False
        self.allowed_mask = int(allowed_mask) & _ALL_LAYERS_MASK
        self.sent_vers: dict[int, int] = {}
        self.sent_pos: dict[int, tuple[int, int, int, int]] = {}
        self.last_seq = -1

    def send_raw(self, data: bytes) -> bool:
        with self.write_lock:
            if self.closed:
                return False
            try:
                self.sock.sendall(data)
                return True
            except OSError:
                self.closed = True
                return False

    def close(self):
        with self.write_lock:
            self.closed = True
            try:
                self.sock.close()
            except OSError:
                pass


class WebOverlayServer:
    def __init__(self, port: int = WEB_OVERLAY_PORT):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", port))
        self._sock.listen(16)
        self.port = int(self._sock.getsockname()[1])

        self._cond = threading.Condition()
        self._seq: int = 0
        self._ver_counter: int = 0
        self._canvas_w: int = 1920
        self._canvas_h: int = 1080
        self._visible_mask: int = 0
        self._layers: dict[int, tuple[int, int, int, int, int, bytes]] = {}
        self._clients: set[_WsClient] = set()
        self._stopped: bool = False

        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def has_clients(self) -> bool:
        with self._cond:
            return len(self._clients) > 0

    def client_count(self) -> int:
        with self._cond:
            return len(self._clients)

    def publish_frame(
        self,
        canvas_w: int,
        canvas_h: int,
        visible_mask: int,
        updated_layers: dict[int, tuple[int, int, int, int, bytes | None]],
    ) -> None:
        cw = max(1, min(65535, int(canvas_w)))
        ch = max(1, min(65535, int(canvas_h)))
        vmask = int(visible_mask) & 0x7F
        with self._cond:
            if self._stopped:
                return
            self._canvas_w = cw
            self._canvas_h = ch
            self._visible_mask = vmask
            for lid, (x, y, w, h, rgba) in updated_layers.items():
                if not (0 <= lid < _MAX_LAYERS):
                    continue
                ix = max(-32768, min(32767, int(x)))
                iy = max(-32768, min(32767, int(y)))
                iw = max(0, min(65535, int(w)))
                ih = max(0, min(65535, int(h)))
                if rgba is not None:
                    self._ver_counter += 1
                    self._layers[lid] = (self._ver_counter, ix, iy, iw, ih, rgba)
                elif lid in self._layers:
                    prev_ver, _, _, prev_w, prev_h, prev_rgba = self._layers[lid]
                    self._layers[lid] = (prev_ver, ix, iy, prev_w, prev_h, prev_rgba)
            self._seq += 1
            self._cond.notify_all()

    def clear(self) -> None:
        with self._cond:
            if self._stopped or self._visible_mask == 0:
                return
            self._visible_mask = 0
            self._seq += 1
            self._cond.notify_all()

    def stop(self) -> None:
        with self._cond:
            if self._stopped:
                return
            self._stopped = True
            self._visible_mask = 0
            clients = list(self._clients)
            self._clients.clear()
            self._cond.notify_all()
        try:
            self._sock.close()
        except OSError:
            pass
        for client in clients:
            client.close()

    def _accept_loop(self):
        while True:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                break
            threading.Thread(target=self._handle_conn, args=(conn,), daemon=True).start()

    def _allowed_host(self, host: str) -> bool:
        h = host.strip().lower()
        return h in {
            f"127.0.0.1:{self.port}",
            f"localhost:{self.port}",
            f"[::1]:{self.port}",
            "127.0.0.1",
            "localhost",
            "[::1]",
        }

    def _send_http(self, conn: socket.socket, status: str, content_type: str, body: bytes):
        hdr = (
            f"HTTP/1.1 {status}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("ascii")
        try:
            conn.sendall(hdr + body)
        except OSError:
            pass

    def _read_http_request(self, conn: socket.socket) -> tuple[str, str, str, dict[str, str]] | None:
        conn.settimeout(2.0)
        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            try:
                chunk = conn.recv(2048)
            except OSError:
                return None
            if not chunk:
                return None
            buf.extend(chunk)
            if len(buf) > 8192:
                return None
        head = buf.split(b"\r\n\r\n", 1)[0].decode("latin-1", errors="replace")
        lines = head.split("\r\n")
        if not lines:
            return None
        parts = lines[0].split(" ", 2)
        if len(parts) < 2:
            return None
        method = parts[0].upper()
        if "?" in parts[1]:
            raw_path, query_str = parts[1].split("?", 1)
        else:
            raw_path, query_str = parts[1], ""
        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        return (method, raw_path, query_str, headers)

    def _ws_reader_loop(self, client: _WsClient):
        try:
            while not client.closed:
                frame = _ws_read_frame(client.sock)
                if frame is None:
                    break
                opcode, payload = frame
                if opcode == 0x8:
                    client.send_raw(_ws_encode_frame(0x8, b""))
                    break
                if opcode == 0x9:
                    if not client.send_raw(_ws_encode_frame(0xA, payload[:125])):
                        break
        finally:
            with self._cond:
                client.closed = True
                self._clients.discard(client)
                self._cond.notify_all()
            client.close()

    def _build_client_packet(self, client: _WsClient) -> bytes:
        records: list[bytes] = []
        vmask = self._visible_mask & client.allowed_mask
        for lid in range(_MAX_LAYERS):
            if (vmask & (1 << lid)) == 0:
                continue
            layer = self._layers.get(lid)
            if layer is None:
                continue
            ver, x, y, w, h, rgba = layer
            pos = (x, y, w, h)
            if client.sent_vers.get(lid) != ver:
                records.append(struct.pack("<BBhhHH", lid, 1, x, y, w, h) + rgba)
                client.sent_vers[lid] = ver
                client.sent_pos[lid] = pos
            elif client.sent_pos.get(lid) != pos:
                records.append(struct.pack("<BBhhHH", lid, 0, x, y, w, h))
                client.sent_pos[lid] = pos
        hdr = struct.pack("<HHBB", self._canvas_w, self._canvas_h, vmask, len(records))
        return hdr + b"".join(records)

    def _handle_conn(self, conn: socket.socket):
        keep_open = False
        try:
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            req = self._read_http_request(conn)
            if req is None:
                return
            method, path, query_str, headers = req
            if not self._allowed_host(headers.get("host", "")):
                self._send_http(conn, "403 Forbidden", "text/plain; charset=utf-8", b"Forbidden host")
                return
            if method != "GET":
                self._send_http(conn, "405 Method Not Allowed", "text/plain; charset=utf-8", b"Method not allowed")
                return

            if path in ("/", "/overlay"):
                self._send_http(conn, "200 OK", "text/html; charset=utf-8", _WEB_OVERLAY_HTML)
                return

            if path == "/ws":
                ws_key = headers.get("sec-websocket-key", "")
                if headers.get("upgrade", "").lower() != "websocket" or not ws_key:
                    self._send_http(conn, "400 Bad Request", "text/plain; charset=utf-8", b"WebSocket upgrade required")
                    return
                accept = base64.b64encode(hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
                resp = (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n"
                    "\r\n"
                ).encode("ascii")
                conn.sendall(resp)
                conn.settimeout(None)
                try:
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, struct.pack("I", 2000))
                except OSError:
                    pass

                allowed_mask = parse_layers_mask(query_str)
                client = _WsClient(conn, allowed_mask=allowed_mask)
                keep_open = True
                with self._cond:
                    if self._stopped:
                        client.close()
                        return
                    self._clients.add(client)

                threading.Thread(target=self._ws_reader_loop, args=(client,), daemon=True).start()

                try:
                    while True:
                        with self._cond:
                            while not self._stopped and not client.closed and client.last_seq == self._seq:
                                self._cond.wait(timeout=1.0)
                            if self._stopped or client.closed:
                                break
                            payload = self._build_client_packet(client)
                            client.last_seq = self._seq
                        frame = _ws_encode_frame(0x2, payload)
                        if not client.send_raw(frame):
                            break
                finally:
                    with self._cond:
                        client.closed = True
                        self._clients.discard(client)
                    client.close()
                return

            self._send_http(conn, "404 Not Found", "text/plain; charset=utf-8", b"Not found")
        except OSError:
            pass
        finally:
            if not keep_open:
                try:
                    conn.close()
                except OSError:
                    pass


def start_web_overlay_server(port: int = WEB_OVERLAY_PORT) -> WebOverlayServer | None:
    try:
        return WebOverlayServer(port=port)
    except OSError:
        return None
