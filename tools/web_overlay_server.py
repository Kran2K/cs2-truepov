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
_MAX_WS_CLIENTS = 32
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

_WEB_OVERLAY_SETUP_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TruePOV Web Overlay Setup</title>
<style>
  :root {
    color-scheme: dark;
    --bg: #121417;
    --panel: #1a1d22;
    --border: #2a2f38;
    --text: #e6ebf2;
    --muted: #8f98a6;
    --accent: #4c90d8;
    --accent-hover: #5ca0e8;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 14px;
    line-height: 1.45;
  }
  .wrap {
    max-width: 1080px;
    margin: 0 auto;
    padding: 24px 20px 36px;
  }
  header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 18px;
  }
  h1 {
    margin: 0;
    font-size: 20px;
    font-weight: 600;
  }
  .sub {
    color: var(--muted);
    font-size: 13px;
  }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
    margin-bottom: 16px;
  }
  .section-title {
    margin: 0 0 10px;
    font-size: 12px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
  }
  .presets {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 14px;
  }
  .btn {
    border: 1px solid var(--border);
    background: #23272f;
    color: var(--text);
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 13px;
    cursor: pointer;
    transition: background 0.12s, border-color 0.12s;
  }
  .btn:hover { background: #2c313b; border-color: #3d4554; }
  .btn-primary {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
    font-weight: 600;
    white-space: nowrap;
  }
  .btn-primary:hover { background: var(--accent-hover); border-color: var(--accent-hover); }
  .layers {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
    gap: 8px;
  }
  label.layer {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 10px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: #15181d;
    cursor: pointer;
    user-select: none;
  }
  label.layer:hover { border-color: #3e4656; }
  label.layer input { accent-color: var(--accent); margin: 0; }
  label.layer code {
    margin-left: auto;
    color: var(--muted);
    font-size: 11px;
    font-family: Consolas, ui-monospace, monospace;
  }
  .url-row {
    display: flex;
    gap: 8px;
    align-items: stretch;
  }
  .url-input {
    flex: 1;
    min-width: 0;
    padding: 8px 12px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: #101216;
    color: #b8d2ef;
    font-family: Consolas, ui-monospace, monospace;
    font-size: 13px;
  }
  .hint {
    margin: 8px 0 0;
    color: var(--muted);
    font-size: 12px;
  }
  .preview-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
  }
  .status {
    font-size: 12px;
    color: var(--muted);
  }
  .status.ok { color: #5cc98e; }
  .checker {
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
    background-color: #16181c;
    background-image:
      linear-gradient(45deg, #1f2329 25%, transparent 25%),
      linear-gradient(-45deg, #1f2329 25%, transparent 25%),
      linear-gradient(45deg, transparent 75%, #1f2329 75%),
      linear-gradient(-45deg, transparent 75%, #1f2329 75%);
    background-size: 20px 20px;
    background-position: 0 0, 0 10px, 10px -10px, -10px 0;
    aspect-ratio: 16 / 9;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  #preview {
    width: 100%;
    height: 100%;
    display: block;
    object-fit: contain;
  }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>TruePOV Web Overlay Setup</h1>
    <span class="sub">Pick layers to generate a Browser Source URL</span>
  </header>

  <section class="card">
    <h2 class="section-title">Presets</h2>
    <div class="presets">
      <button class="btn" type="button" data-preset="all">All Layers</button>
      <button class="btn" type="button" data-preset="radar">Radar Only</button>
      <button class="btn" type="button" data-preset="keys,strafe,flash">HUD Only</button>
      <button class="btn" type="button" data-preset="radar,voice">Minimal (Radar + Voice)</button>
    </div>

    <h2 class="section-title">Visible Layers</h2>
    <div class="layers" id="layers"></div>
  </section>

  <section class="card">
    <h2 class="section-title">Browser Source URL</h2>
    <div class="url-row">
      <input id="url-out" class="url-input" type="text" readonly>
      <button id="copy-btn" class="btn btn-primary" type="button">Copy URL</button>
    </div>
    <p class="hint">Add as a Browser Source matching your CS2 resolution. Background is already transparent.</p>
  </section>

  <section class="card">
    <div class="preview-header">
      <h2 class="section-title" style="margin:0;">Live Preview</h2>
      <span id="conn-status" class="status">Connecting...</span>
    </div>
    <div class="checker">
      <canvas id="preview" width="1920" height="1080"></canvas>
    </div>
  </section>
</div>
<script>
(() => {
  const LAYER_DEFS = [
    { id: 0, alias: "radar", label: "POV Radar" },
    { id: 1, alias: "keys", label: "Keystrokes" },
    { id: 2, alias: "strafe", label: "Velocity / Strafe" },
    { id: 3, alias: "flash", label: "Utility Hit" },
    { id: 4, alias: "voice", label: "Voice Comms HUD" },
    { id: 5, alias: "next_round", label: "Next Round / Skip" },
    { id: 6, alias: "nade_chat", label: "Utility Chat" }
  ];

  const layersEl = document.getElementById("layers");
  const urlOut = document.getElementById("url-out");
  const copyBtn = document.getElementById("copy-btn");
  const connStatus = document.getElementById("conn-status");
  const canvas = document.getElementById("preview");
  const ctx = canvas.getContext("2d");

  const offscreen = LAYER_DEFS.map(() => {
    const c = document.createElement("canvas");
    return { canvas: c, ctx: c.getContext("2d"), x: 0, y: 0, w: 0, h: 0 };
  });

  const checkboxes = new Map();
  for (const def of LAYER_DEFS) {
    const label = document.createElement("label");
    label.className = "layer";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = true;
    input.dataset.alias = def.alias;
    const text = document.createElement("span");
    text.textContent = def.label;
    const code = document.createElement("code");
    code.textContent = def.alias;
    label.append(input, text, code);
    layersEl.appendChild(label);
    checkboxes.set(def.alias, input);
    input.addEventListener("change", applySelection);
  }

  function selectedAliases() {
    return LAYER_DEFS.map(d => d.alias).filter(a => checkboxes.get(a).checked);
  }

  function buildUrlAndQuery() {
    const sel = selectedAliases();
    const base = location.origin;
    if (sel.length === LAYER_DEFS.length) {
      return { url: base, query: "" };
    }
    if (sel.length === 0) {
      return { url: base + "/?layers=none", query: "?layers=none" };
    }
    const q = "?layers=" + sel.join(",");
    return { url: base + "/" + q, query: q };
  }

  let ws = null;
  let retryTimer = null;
  let activeQuery = "";

  function setStatus(text, ok) {
    connStatus.textContent = text;
    connStatus.className = ok ? "status ok" : "status";
  }

  function clearCanvas() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  }

  function closeWs() {
    if (retryTimer !== null) {
      clearTimeout(retryTimer);
      retryTimer = null;
    }
    if (ws !== null) {
      const old = ws;
      ws = null;
      old.onclose = null;
      old.onerror = null;
      old.onmessage = null;
      try { old.close(); } catch (_) {}
    }
  }

  function connect() {
    closeWs();
    for (const L of offscreen) {
      L.w = 0;
      L.h = 0;
    }
    clearCanvas();
    setStatus("Connecting...", false);
    const sock = new WebSocket("ws://" + location.host + "/ws" + activeQuery);
    sock.binaryType = "arraybuffer";
    ws = sock;

    sock.onopen = () => {
      if (ws === sock) setStatus("Connected", true);
    };

    sock.onmessage = (ev) => {
      if (!(ev.data instanceof ArrayBuffer) || ev.data.byteLength < 6) return;
      const buf = ev.data;
      const dv = new DataView(buf);
      const cw = dv.getUint16(0, true);
      const ch = dv.getUint16(2, true);
      const vmask = dv.getUint8(4);
      const count = dv.getUint8(5);
      let off = 6;

      if (cw > 0 && ch > 0 && (canvas.width !== cw || canvas.height !== ch)) {
        canvas.width = cw;
        canvas.height = ch;
      }

      for (let i = 0; i < count; i++) {
        if (off + 10 > buf.byteLength) break;
        const lid = dv.getUint8(off);
        const hasPx = dv.getUint8(off + 1);
        const x = dv.getInt16(off + 2, true);
        const y = dv.getInt16(off + 4, true);
        const w = dv.getUint16(off + 6, true);
        const h = dv.getUint16(off + 8, true);
        off += 10;

        const L = lid < offscreen.length ? offscreen[lid] : null;
        if (L !== null) {
          L.x = x;
          L.y = y;
        }
        if (hasPx === 1) {
          const nBytes = w * h * 4;
          if (off + nBytes > buf.byteLength) break;
          if (L !== null && w > 0 && h > 0) {
            if (L.canvas.width !== w || L.canvas.height !== h) {
              L.canvas.width = w;
              L.canvas.height = h;
            }
            L.ctx.putImageData(new ImageData(new Uint8ClampedArray(buf, off, nBytes), w, h), 0, 0);
            L.w = w;
            L.h = h;
          }
          off += nBytes;
        }
      }

      clearCanvas();
      if (vmask !== 0) {
        for (let lid = 0; lid < offscreen.length; lid++) {
          if ((vmask & (1 << lid)) !== 0) {
            const L = offscreen[lid];
            if (L.w > 0 && L.h > 0) ctx.drawImage(L.canvas, L.x, L.y);
          }
        }
      }
      setStatus(`Live · ${cw}x${ch}`, true);
    };

    sock.onclose = () => {
      if (ws === sock) {
        ws = null;
        setStatus("Reconnecting...", false);
        retryTimer = setTimeout(connect, 1000);
      }
    };

    sock.onerror = () => {
      try { sock.close(); } catch (_) {}
    };
  }

  function applySelection() {
    const { url, query } = buildUrlAndQuery();
    urlOut.value = url;
    if (query !== activeQuery || ws === null) {
      activeQuery = query;
      connect();
    }
  }

  for (const btn of document.querySelectorAll("[data-preset]")) {
    btn.addEventListener("click", () => {
      const p = btn.dataset.preset;
      const allow = p === "all" ? null : new Set(p.split(","));
      for (const def of LAYER_DEFS) {
        checkboxes.get(def.alias).checked = allow === null || allow.has(def.alias);
      }
      applySelection();
    });
  }

  let copyTimer = null;
  function flashCopied() {
    copyBtn.textContent = "Copied!";
    if (copyTimer !== null) clearTimeout(copyTimer);
    copyTimer = setTimeout(() => { copyBtn.textContent = "Copy URL"; }, 1400);
  }

  copyBtn.addEventListener("click", () => {
    const val = urlOut.value;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).then(flashCopied).catch(() => {
        urlOut.select();
        document.execCommand("copy");
        flashCopied();
      });
    } else {
      urlOut.select();
      document.execCommand("copy");
      flashCopied();
    }
  });

  applySelection();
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
                    if len(rgba) != iw * ih * 4:
                        continue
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

    def _allowed_ws_origin(self, origin: str | None) -> bool:
        if not origin:
            return True
        parsed = urllib.parse.urlsplit(origin.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            return False
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            return False
        return parsed.netloc.lower() in {
            f"127.0.0.1:{self.port}",
            f"localhost:{self.port}",
            f"[::1]:{self.port}",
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

            if path in ("/setup", "/builder"):
                self._send_http(conn, "200 OK", "text/html; charset=utf-8", _WEB_OVERLAY_SETUP_HTML)
                return

            if path == "/ws":
                if not self._allowed_ws_origin(headers.get("origin")):
                    self._send_http(conn, "403 Forbidden", "text/plain; charset=utf-8", b"Forbidden origin")
                    return
                ws_key = headers.get("sec-websocket-key", "")
                if headers.get("upgrade", "").lower() != "websocket" or not ws_key:
                    self._send_http(conn, "400 Bad Request", "text/plain; charset=utf-8", b"WebSocket upgrade required")
                    return
                with self._cond:
                    if self._stopped:
                        return
                    if len(self._clients) >= _MAX_WS_CLIENTS:
                        self._send_http(conn, "503 Service Unavailable", "text/plain; charset=utf-8", b"Too many clients")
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
                    if self._stopped or len(self._clients) >= _MAX_WS_CLIENTS:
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
