from __future__ import annotations

import base64
import hashlib
import html
import json
import math
import re
import socket
import struct
import sys
import threading
import time
import urllib.parse

from truepov.config import WEB_OVERLAY_PORT_DEFAULT as WEB_OVERLAY_PORT, _is_allowed_loopback_host
from truepov.i18n import SUPPORTED_LANGUAGES, get_language, normalize_language, t, ui_font_css

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_LAYERS = 7
_MAX_WS_CLIENTS = 32
_MAX_CONCURRENT_CONNS = _MAX_WS_CLIENTS + 16
_WS_PING_INTERVAL_SEC = 30.0
_ALL_LAYERS_MASK = (1 << _MAX_LAYERS) - 1
WEB_OVERLAY_LAYER_NAMES: dict[int, str] = {
    0: "POV Radar",
    1: "Keystrokes",
    2: "Velocity / Strafe",
    3: "Utility Hit (Flash / HE / Molotov)",
    4: "Voice Comms HUD",
    5: "Skip Banner",
    6: "Utility Chat",
}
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
    "utility_hit": 3,
    "4": 4,
    "voice": 4,
    "5": 5,
    "skip_banner": 5,
    "skip": 5,
    "6": 6,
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

_WEB_OVERLAY_DECODER_JS = """
  function createOverlayDecoder(canvas, maxLayers) {
    const ctx = canvas.getContext("2d");
    const layers = [];
    for (let i = 0; i < maxLayers; i++) {
      const lc = document.createElement("canvas");
      layers.push({ canvas: lc, ctx: lc.getContext("2d"), x: 0, y: 0, w: 0, h: 0 });
    }
    return {
      clear() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
      },
      reset() {
        for (const L of layers) {
          L.w = 0;
          L.h = 0;
        }
        ctx.clearRect(0, 0, canvas.width, canvas.height);
      },
      applyFrame(buf) {
        if (!(buf instanceof ArrayBuffer) || buf.byteLength < 6) return null;
        const dv = new DataView(buf);
        const canvasW = dv.getUint16(0, true);
        const canvasH = dv.getUint16(2, true);
        const visibleMask = dv.getUint8(4);
        const updatedCount = dv.getUint8(5);
        let off = 6;

        if (canvasW > 0 && canvasH > 0 && (canvas.width !== canvasW || canvas.height !== canvasH)) {
          canvas.width = canvasW;
          canvas.height = canvasH;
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

          const L = lid < layers.length ? layers[lid] : null;
          if (L !== null) {
            L.x = x;
            L.y = y;
          }
          if (hasPixels === 1) {
            const nBytes = w * h * 4;
            if (off + nBytes > buf.byteLength) break;
            if (L !== null) {
              if (w > 0 && h > 0) {
                if (L.canvas.width !== w || L.canvas.height !== h) {
                  L.canvas.width = w;
                  L.canvas.height = h;
                }
                L.ctx.putImageData(new ImageData(new Uint8ClampedArray(buf, off, nBytes), w, h), 0, 0);
                L.w = w;
                L.h = h;
              } else {
                L.w = 0;
                L.h = 0;
              }
            }
            off += nBytes;
          }
        }

        ctx.clearRect(0, 0, canvas.width, canvas.height);
        if (visibleMask !== 0) {
          for (let lid = 0; lid < layers.length; lid++) {
            if ((visibleMask & (1 << lid)) !== 0) {
              const L = layers[lid];
              if (L.w > 0 && L.h > 0) {
                ctx.drawImage(L.canvas, L.x, L.y);
              }
            }
          }
        }
        return { canvasW, canvasH };
      }
    };
  }
"""

_WEB_OVERLAY_HTML = ("""<!DOCTYPE html>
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
""" + _WEB_OVERLAY_DECODER_JS + """
  const decoder = createOverlayDecoder(document.getElementById("c"), 7);
  let ws = null;
  let retryTimer = null;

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
    const wsProto = location.protocol === "https:" ? "wss://" : "ws://";
    const sock = new WebSocket(wsProto + location.host + "/ws" + location.search);
    sock.binaryType = "arraybuffer";
    ws = sock;

    sock.onmessage = (ev) => {
      decoder.applyFrame(ev.data);
    };

    sock.onclose = () => {
      if (ws === sock) ws = null;
      decoder.reset();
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
""").encode("utf-8")

def _json_for_script(obj: object) -> str:
    return (
        json.dumps(obj, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_web_overlay_setup_html(lang: str | None = None) -> bytes:
    code = normalize_language(lang) if lang is not None else get_language()
    font_css = ui_font_css(code).replace(", sans-serif", ", -apple-system, BlinkMacSystemFont, Roboto, sans-serif")

    def _tr(key: str, **kw: object) -> str:
        return html.escape(t(key, lang=code, **kw))

    def _js(key: str) -> str:
        return _json_for_script(t(key, lang=code))

    lang_options = "\n".join(
        f'        <option value="{html.escape(c)}"{" selected" if c == code else ""}>{html.escape(name)}</option>'
        for c, name in SUPPORTED_LANGUAGES
    )
    layer_defs_js = _json_for_script(
        [
            {"id": 0, "alias": "radar", "label": t("hud.title.radar", lang=code)},
            {"id": 1, "alias": "keys", "label": t("hud.title.keystrokes", lang=code)},
            {"id": 2, "alias": "strafe", "label": t("hud.title.strafe", lang=code)},
            {"id": 3, "alias": "utility_hit", "label": t("hud.title.utility_hit", lang=code)},
            {"id": 4, "alias": "voice", "label": t("hud.title.voice", lang=code)},
            {"id": 5, "alias": "skip_banner", "label": t("settings.hud.skip_banner", lang=code)},
            {"id": 6, "alias": "utility_chat", "label": t("hud.title.utility_chat", lang=code)},
        ]
    )

    page = ("""<!DOCTYPE html>
<html lang="__LANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__PAGE_TITLE__</title>
<style>
  :root {
    color-scheme: dark;
    --bg: #15171a;
    --panel: #1b1f25;
    --inset: #16191e;
    --elevated: #1f2329;
    --elevated-hover: #282d35;
    --border: #272d37;
    --border-input: #2e343f;
    --border-control: #303640;
    --border-hover: #487bb0;
    --focus: #8cc4ff;
    --text: #dcdfe4;
    --strong: #eef2f7;
    --muted: #8c96a6;
    --accent: #335d8a;
    --accent-border: #487bb0;
    --accent-hover: #3d6da1;
    --accent-pressed: #284a6e;
    --ok: #4cc38a;
    --warn: #e5a95c;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: __FONT_CSS__;
    font-size: 13px;
    line-height: 1.45;
  }
  .wrap {
    max-width: 1020px;
    margin: 0 auto;
    padding: 22px 20px 32px;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
    margin-bottom: 16px;
  }
  .hdr-title {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 10px;
  }
  h1 {
    margin: 0;
    font-size: 18px;
    font-weight: 700;
    color: var(--strong);
  }
  .sub {
    color: var(--muted);
    font-size: 12.5px;
  }
  .lang-select {
    background: var(--inset);
    color: var(--text);
    border: 1px solid var(--border-control);
    border-radius: 4px;
    padding: 4px 8px;
    font-family: inherit;
    font-size: 12px;
    cursor: pointer;
  }
  .lang-select:hover { border-color: var(--border-hover); }
  .lang-select:focus-visible {
    border-color: var(--focus);
    outline: 2px solid var(--focus);
    outline-offset: 1px;
  }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 14px 16px;
    margin-bottom: 14px;
  }
  .section-title {
    margin: 0 0 10px;
    font-size: 11.5px;
    font-weight: 600;
    color: #9aa4b2;
  }
  .presets {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 14px;
  }
  .btn {
    border: 1px solid var(--border-control);
    background: var(--elevated);
    color: var(--text);
    border-radius: 4px;
    padding: 5px 11px;
    font-family: inherit;
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    transition: background 0.12s, border-color 0.12s, color 0.12s;
  }
  .btn:hover { background: var(--elevated-hover); border-color: var(--border-hover); color: var(--strong); }
  .btn:active { background: var(--inset); border-color: #699dd1; }
  .btn.active {
    background: var(--accent);
    border-color: var(--accent-border);
    color: #f4f7fb;
    font-weight: 600;
  }
  .btn.active:hover { background: var(--accent-hover); }
  .btn.active:active { background: var(--accent-pressed); }
  .btn-primary {
    background: var(--accent);
    border-color: var(--accent-border);
    color: #f4f7fb;
    font-weight: 600;
    white-space: nowrap;
    min-width: 86px;
  }
  .btn-primary:hover { background: var(--accent-hover); border-color: var(--accent-border); }
  .btn-primary:active { background: var(--accent-pressed); border-color: var(--accent-border); }
  .btn:focus-visible, .url-input:focus-visible, label.layer input:focus-visible {
    outline: 2px solid var(--focus);
    outline-offset: 1px;
  }
  .layers {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 7px;
  }
  label.layer {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 7px 10px;
    border: 1px solid var(--border);
    border-radius: 4px;
    background: var(--inset);
    cursor: pointer;
    user-select: none;
    transition: border-color 0.12s, background 0.12s;
  }
  label.layer:hover { border-color: var(--border-hover); background: #1a1f26; }
  label.layer input { accent-color: var(--accent-border); margin: 0; }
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
    padding: 7px 10px;
    border-radius: 4px;
    border: 1px solid var(--border-input);
    background: var(--inset);
    color: #b8d2ef;
    font-family: Consolas, ui-monospace, monospace;
    font-size: 12.5px;
  }
  .hint {
    margin: 7px 0 0;
    color: var(--muted);
    font-size: 11.5px;
  }
  .preview-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
  }
  .status {
    font-size: 11.5px;
    font-weight: 600;
    color: var(--muted);
  }
  .status.ok { color: var(--ok); }
  .status.warn { color: var(--warn); }
  .checker {
    position: relative;
    border: 1px solid var(--border);
    border-radius: 6px;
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
  .empty-overlay {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--muted);
    font-size: 12.5px;
    pointer-events: none;
    background: rgba(21, 23, 26, 0.45);
  }
  .empty-overlay.hidden { display: none; }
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
    <div class="hdr-title">
      <h1>__HEADING__</h1>
      <span class="sub">__SUBTITLE__</span>
    </div>
    <select id="lang-select" class="lang-select" aria-label="__LANG_LABEL__">
__LANG_OPTIONS__
    </select>
  </header>

  <section class="card">
    <h2 class="section-title">__PRESETS__</h2>
    <div class="presets">
      <button class="btn" type="button" data-preset="all">__PRESET_ALL__</button>
      <button class="btn" type="button" data-preset="radar">__PRESET_RADAR__</button>
      <button class="btn" type="button" data-preset="keys,strafe,utility_hit,voice,skip_banner,utility_chat">__PRESET_HUD__</button>
      <button class="btn" type="button" data-preset="radar,voice">__PRESET_RADAR_VOICE__</button>
    </div>

    <h2 class="section-title">__LAYERS__</h2>
    <div class="layers" id="layers"></div>
  </section>

  <section class="card">
    <h2 class="section-title">__URL__</h2>
    <div class="url-row">
      <input id="url-out" class="url-input" type="text" readonly>
      <button id="copy-btn" class="btn btn-primary" type="button">__COPY_URL__</button>
    </div>
    <p class="hint">__URL_HINT__</p>
  </section>

  <section class="card">
    <div class="preview-header">
      <h2 class="section-title" style="margin:0;">__LIVE_PREVIEW__</h2>
      <span id="conn-status" class="status">__CONNECTING__</span>
    </div>
    <div class="checker">
      <canvas id="preview" width="1920" height="1080"></canvas>
      <div id="empty-hint" class="empty-overlay">__WAITING_HINT__</div>
    </div>
  </section>
</div>
<script>
(() => {
""" + _WEB_OVERLAY_DECODER_JS + """
  const I18N = {
    copyUrl: __JS_COPY_URL__,
    copied: __JS_COPIED__,
    connecting: __JS_CONNECTING__,
    connected: __JS_CONNECTED__,
    reconnecting: __JS_RECONNECTING__,
    liveRes: __JS_LIVE_RES__
  };
  const LAYER_DEFS = __LAYER_DEFS__;

  const layersEl = document.getElementById("layers");
  const urlOut = document.getElementById("url-out");
  const copyBtn = document.getElementById("copy-btn");
  const connStatus = document.getElementById("conn-status");
  const emptyHint = document.getElementById("empty-hint");
  const langSelect = document.getElementById("lang-select");
  const presetBtns = Array.from(document.querySelectorAll("[data-preset]"));
  const decoder = createOverlayDecoder(document.getElementById("preview"), LAYER_DEFS.length);

  if (langSelect) {
    langSelect.addEventListener("change", () => {
      const next = new URL(location.href);
      next.searchParams.set("lang", langSelect.value);
      const sel = selectedAliases();
      if (sel.length === LAYER_DEFS.length) {
        next.searchParams.delete("layers");
      } else if (sel.length === 0) {
        next.searchParams.set("layers", "none");
      } else {
        next.searchParams.set("layers", sel.join(","));
      }
      location.href = next.toString();
    });
  }

  const initLayersParam = new URLSearchParams(location.search).get("layers");
  const initLayerSet = initLayersParam === null
    ? null
    : (initLayersParam.trim().toLowerCase() === "none"
        ? new Set()
        : new Set(initLayersParam.split(",").map(s => s.trim().toLowerCase()).filter(Boolean)));

  const checkboxes = new Map();
  for (const def of LAYER_DEFS) {
    const label = document.createElement("label");
    label.className = "layer";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = initLayerSet === null || initLayerSet.has(def.alias) || initLayerSet.has(String(def.id));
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

  function syncActivePreset(sel) {
    const key = sel.length === LAYER_DEFS.length ? "all" : sel.join(",");
    for (const btn of presetBtns) {
      btn.classList.toggle("active", btn.dataset.preset === key);
    }
  }

  function buildUrlAndQuery() {
    const sel = selectedAliases();
    const base = location.origin;
    if (sel.length === LAYER_DEFS.length) {
      return { url: base, query: "", sel };
    }
    if (sel.length === 0) {
      return { url: base + "/?layers=none", query: "?layers=none", sel };
    }
    const q = "?layers=" + sel.join(",");
    return { url: base + "/" + q, query: q, sel };
  }

  let ws = null;
  let retryTimer = null;
  let activeQuery = "";

  function setStatus(text, state) {
    connStatus.textContent = text;
    connStatus.className = state ? ("status " + state) : "status";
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
    decoder.reset();
    emptyHint.classList.remove("hidden");
    setStatus(I18N.connecting, "");
    const wsProto = location.protocol === "https:" ? "wss://" : "ws://";
    const sock = new WebSocket(wsProto + location.host + "/ws" + activeQuery);
    sock.binaryType = "arraybuffer";
    ws = sock;

    sock.onopen = () => {
      if (ws === sock) {
        setStatus(I18N.connected, "ok");
        if (selectedAliases().length === 0) {
          emptyHint.classList.add("hidden");
        }
      }
    };

    sock.onmessage = (ev) => {
      const res = decoder.applyFrame(ev.data);
      if (res !== null) {
        const dv = new DataView(ev.data);
        const visibleMask = dv.byteLength >= 5 ? dv.getUint8(4) : 0;
        const noneSelected = selectedAliases().length === 0;
        emptyHint.classList.toggle("hidden", visibleMask !== 0 || noneSelected);
        setStatus(I18N.liveRes.replace("{w}", String(res.canvasW)).replace("{h}", String(res.canvasH)), "ok");
      }
    };

    sock.onclose = () => {
      if (ws === sock) {
        ws = null;
        emptyHint.classList.remove("hidden");
        setStatus(I18N.reconnecting, "warn");
        retryTimer = setTimeout(connect, 1000);
      }
    };

    sock.onerror = () => {
      try { sock.close(); } catch (_) {}
    };
  }

  function applySelection() {
    const { url, query, sel } = buildUrlAndQuery();
    urlOut.value = url;
    syncActivePreset(sel);
    if (query !== activeQuery || ws === null) {
      activeQuery = query;
      connect();
    }
  }

  for (const btn of presetBtns) {
    btn.addEventListener("click", () => {
      const p = btn.dataset.preset;
      const allow = p === "all" ? null : new Set(p.split(","));
      for (const def of LAYER_DEFS) {
        checkboxes.get(def.alias).checked = allow === null || allow.has(def.alias);
      }
      applySelection();
    });
  }

  urlOut.addEventListener("focus", () => urlOut.select());

  let copyTimer = null;
  function flashCopied() {
    copyBtn.textContent = I18N.copied;
    if (copyTimer !== null) clearTimeout(copyTimer);
    copyTimer = setTimeout(() => { copyBtn.textContent = I18N.copyUrl; }, 1500);
  }

  function fallbackCopy() {
    urlOut.select();
    try {
      if (document.execCommand("copy")) flashCopied();
    } catch (_) {}
  }

  copyBtn.addEventListener("click", () => {
    const val = urlOut.value;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).then(flashCopied).catch(fallbackCopy);
    } else {
      fallbackCopy();
    }
  });

  applySelection();
})();
</script>
</body>
</html>
""")
    replacements = {
        "__LANG__": html.escape(code),
        "__FONT_CSS__": font_css,
        "__PAGE_TITLE__": _tr("web_setup.page_title"),
        "__HEADING__": _tr("web_setup.heading"),
        "__SUBTITLE__": _tr("web_setup.subtitle"),
        "__LANG_LABEL__": _tr("web_setup.language_label"),
        "__LANG_OPTIONS__": lang_options,
        "__PRESETS__": _tr("web_setup.presets"),
        "__PRESET_ALL__": _tr("web_setup.preset_all"),
        "__PRESET_RADAR__": _tr("web_setup.preset_radar"),
        "__PRESET_HUD__": _tr("web_setup.preset_hud"),
        "__PRESET_RADAR_VOICE__": _tr("web_setup.preset_radar_voice"),
        "__LAYERS__": _tr("web_setup.layers"),
        "__URL__": _tr("web_setup.url"),
        "__COPY_URL__": _tr("web_setup.copy_url"),
        "__URL_HINT__": _tr("web_setup.url_hint"),
        "__LIVE_PREVIEW__": _tr("web_setup.live_preview"),
        "__CONNECTING__": _tr("web_setup.connecting"),
        "__WAITING_HINT__": _tr("web_setup.waiting_hint"),
        "__JS_COPY_URL__": _js("web_setup.copy_url"),
        "__JS_COPIED__": _js("web_setup.copied"),
        "__JS_CONNECTING__": _js("web_setup.connecting"),
        "__JS_CONNECTED__": _js("web_setup.connected"),
        "__JS_RECONNECTING__": _js("web_setup.reconnecting"),
        "__JS_LIVE_RES__": _js("web_setup.live_res"),
        "__LAYER_DEFS__": layer_defs_js,
    }
    token_pat = re.compile("|".join(re.escape(k) for k in replacements))
    page = token_pat.sub(lambda m: replacements[m.group(0)], page)
    return page.encode("utf-8")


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
        self._closed_ev = threading.Event()
        self.allowed_mask = int(allowed_mask) & _ALL_LAYERS_MASK
        self.sent_vers: dict[int, int] = {}
        self.sent_pos: dict[int, tuple[int, int, int, int]] = {}
        self.last_seq = -1

    @property
    def closed(self) -> bool:
        return self._closed_ev.is_set()

    def mark_closed(self) -> None:
        self._closed_ev.set()

    def send_raw(self, data: bytes) -> bool:
        with self.write_lock:
            if self._closed_ev.is_set():
                return False
            try:
                self.sock.sendall(data)
                return True
            except OSError:
                self._closed_ev.set()
                return False

    def close(self):
        self._closed_ev.set()
        with self.write_lock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass


class WebOverlayServer:
    def __init__(self, port: int = WEB_OVERLAY_PORT):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self._sock.bind(("127.0.0.1", port))
            self._sock.listen(16)
        except OSError:
            try:
                self._sock.close()
            except OSError:
                pass
            raise
        self.port = int(self._sock.getsockname()[1])

        self._cond = threading.Condition()
        self._seq: int = 0
        self._ver_counter: int = 0
        self._canvas_w: int = 1920
        self._canvas_h: int = 1080
        self._visible_mask: int = 0
        self._layers: dict[int, tuple[int, int, int, int, int, bytes]] = {}
        self._clients: set[_WsClient] = set()
        self._conn_sem = threading.BoundedSemaphore(_MAX_CONCURRENT_CONNS)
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
        if not (math.isfinite(canvas_w) and math.isfinite(canvas_h)):
            return
        cw = max(1, min(65535, int(canvas_w)))
        ch = max(1, min(65535, int(canvas_h)))
        vmask = int(visible_mask) & _ALL_LAYERS_MASK
        with self._cond:
            if self._stopped:
                return
            self._canvas_w = cw
            self._canvas_h = ch
            self._visible_mask = vmask
            for lid, (x, y, w, h, rgba) in updated_layers.items():
                if not (0 <= lid < _MAX_LAYERS):
                    continue
                if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(w) and math.isfinite(h)):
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
            if not self._conn_sem.acquire(blocking=False):
                try:
                    conn.settimeout(0.2)
                    self._send_http(conn, "503 Service Unavailable", "text/plain; charset=utf-8", b"Server busy")
                except OSError:
                    pass
                finally:
                    try:
                        conn.close()
                    except OSError:
                        pass
                continue
            try:
                threading.Thread(target=self._handle_conn_guarded, args=(conn,), daemon=True).start()
            except Exception:
                self._conn_sem.release()
                try:
                    conn.close()
                except OSError:
                    pass

    def _handle_conn_guarded(self, conn: socket.socket):
        try:
            self._handle_conn(conn)
        finally:
            self._conn_sem.release()

    def _allowed_host(self, host: str) -> bool:
        return _is_allowed_loopback_host(host, self.port)

    def _allowed_ws_origin(self, origin: str | None) -> bool:
        if origin is None:
            return True
        stripped = origin.strip()
        if not stripped:
            return False
        try:
            parsed = urllib.parse.urlsplit(stripped)
        except ValueError:
            return False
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
        dup_host = False
        dup_origin = False
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                kl = k.strip().lower()
                if kl == "host" and "host" in headers:
                    dup_host = True
                elif kl == "origin" and "origin" in headers:
                    dup_origin = True
                headers[kl] = v.strip()
        if dup_host:
            headers["host"] = ""
        if dup_origin:
            headers["origin"] = ""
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
            client.mark_closed()
            with self._cond:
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

            if path == "/setup":
                q_langs = urllib.parse.parse_qs(query_str).get("lang")
                req_lang = normalize_language(q_langs[0]) if q_langs else get_language()
                self._send_http(conn, "200 OK", "text/html; charset=utf-8", render_web_overlay_setup_html(req_lang))
                return

            if path == "/ws":
                if not self._allowed_ws_origin(headers.get("origin")):
                    self._send_http(conn, "403 Forbidden", "text/plain; charset=utf-8", b"Forbidden origin")
                    return
                ws_key = headers.get("sec-websocket-key", "")
                if headers.get("upgrade", "").lower() != "websocket" or not ws_key or not ws_key.isascii():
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
                    sndtimeo = struct.pack("I", 2000) if sys.platform == "win32" else struct.pack("ll", 2, 0)
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, sndtimeo)
                except OSError:
                    pass

                allowed_mask = parse_layers_mask(query_str)
                client = _WsClient(conn, allowed_mask=allowed_mask)
                keep_open = True
                try:
                    with self._cond:
                        if self._stopped or len(self._clients) >= _MAX_WS_CLIENTS:
                            return
                        self._clients.add(client)

                    threading.Thread(target=self._ws_reader_loop, args=(client,), daemon=True).start()

                    last_send_ts = time.monotonic()
                    while True:
                        payload: bytes | None = None
                        need_ping = False
                        with self._cond:
                            while not self._stopped and not client.closed and client.last_seq == self._seq:
                                if (time.monotonic() - last_send_ts) >= _WS_PING_INTERVAL_SEC:
                                    need_ping = True
                                    break
                                self._cond.wait(timeout=1.0)
                            if self._stopped or client.closed:
                                break
                            if not need_ping:
                                payload = self._build_client_packet(client)
                                client.last_seq = self._seq
                        if need_ping:
                            if not client.send_raw(_ws_encode_frame(0x9, b"")):
                                break
                            last_send_ts = time.monotonic()
                            continue
                        assert payload is not None
                        frame = _ws_encode_frame(0x2, payload)
                        if not client.send_raw(frame):
                            break
                        last_send_ts = time.monotonic()
                finally:
                    client.mark_closed()
                    with self._cond:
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
