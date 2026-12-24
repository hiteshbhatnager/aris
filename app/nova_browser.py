"""NOVA Browser Intelligence Bridge — Zero-Dependency Localhost CDP Client.

Connects strictly to 127.0.0.1:9222 (Chrome/Edge DevTools Protocol) using Python
stdlib only (urllib + minimal RFC 6455 WebSocket over socket).

Gracefully reports unavailable when CDP is not enabled — never exposes ports
publicly, never touches private browser profiles, and never crashes NOVA.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

CDP_HOST = "127.0.0.1"
CDP_PORTS = (9222, 9223)
_PROBE_TIMEOUT_S = 0.18
_REQ_TIMEOUT_S = 1.5
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
def _resolve_runs_dir() -> Path:
    env_dir = (os.environ.get("NOVA_RUNTIME_DIR") or "").strip()
    if env_dir:
        return Path(env_dir) / "runs"
    if getattr(sys, "frozen", False):
        la = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
        return ((Path(la) / "NOVA") if la else (Path.home() / ".nova")) / "runs"
    return Path(__file__).resolve().parent.parent / "runs"


_RUNS_DIR = _resolve_runs_dir()
_EXT_STATE_PATH = _RUNS_DIR / "browser_bridge_state.json"
_EXT_CMD_PATH = _RUNS_DIR / "browser_bridge_cmd.json"
_EXT_RESULT_PATH = _RUNS_DIR / "browser_bridge_result.json"
_EXT_MAX_AGE_S = 15.0


def enqueue_extension_command(cmd: str, req_id: str = "", **params: Any) -> str:
    """Queue a validated bidirectional command for the MV3 extension (no open network ports)."""
    rid = req_id or f"cmd_{int(time.time() * 1000)}"
    payload: dict[str, Any] = {"req_id": rid, "cmd": cmd, "ts": time.time()}
    payload.update(params)
    _EXT_CMD_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _EXT_CMD_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_EXT_CMD_PATH)
    return rid


_MAX_WS_PAYLOAD = 2_000_000


def _http_request_json(url: str, method: str = "GET", timeout: float = _PROBE_TIMEOUT_S) -> Any:
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Refusing non-localhost CDP HTTP URL")
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else None


def _http_get_json(url: str, timeout: float = _PROBE_TIMEOUT_S) -> Any:
    return _http_request_json(url, method="GET", timeout=timeout)


def _http_get_text(url: str, timeout: float = _REQ_TIMEOUT_S) -> str:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


_CDP_CACHE_TTL_S = 8.0
_cdp_cached_port: int | None = None
_cdp_cached_at: float = 0.0


def reset_cdp_cache() -> None:
    global _cdp_cached_port, _cdp_cached_at
    _cdp_cached_port = None
    _cdp_cached_at = 0.0


def detect_cdp_port(use_cache: bool = True) -> int | None:
    """Return active localhost CDP port (9222/9223), caching negative probes briefly."""
    global _cdp_cached_port, _cdp_cached_at
    now = time.monotonic()
    if use_cache and _cdp_cached_at > 0 and (now - _cdp_cached_at) < _CDP_CACHE_TTL_S:
        return _cdp_cached_port
    for port in CDP_PORTS:
        try:
            data = _http_get_json(f"http://{CDP_HOST}:{port}/json/version", timeout=_PROBE_TIMEOUT_S)
            if isinstance(data, dict) and ("webSocketDebuggerUrl" in data or "Browser" in data):
                _cdp_cached_port = port
                _cdp_cached_at = now
                return port
        except Exception:
            continue
    _cdp_cached_port = None
    _cdp_cached_at = now
    return None


def is_available() -> bool:
    return detect_cdp_port() is not None


def list_extension_tabs() -> list[dict[str, Any]]:
    """Read fresh tab snapshot pushed by the authorized MV3 Chrome/Edge extension."""
    try:
        if not _EXT_STATE_PATH.is_file():
            return []
        data = json.loads(_EXT_STATE_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return []
        if (time.time() - float(data.get("updated_at", 0))) > _EXT_MAX_AGE_S:
            return []
        tabs = []
        for it in data.get("tabs") or []:
            if not isinstance(it, dict):
                continue
            tabs.append({
                "id": str(it.get("id") or ""),
                "title": str(it.get("title") or "").strip(),
                "url": str(it.get("url") or "").strip(),
                "active": bool(it.get("active", False)),
                "ws_url": "",
                "source": "extension",
            })
        return tabs
    except Exception:
        return []


def list_tabs(port: int | None = None) -> list[dict[str, Any]]:
    """Return open page tabs: authorized extension first, then CDP (9222/9223)."""
    if port is None:
        ext_tabs = list_extension_tabs()
        if ext_tabs:
            return ext_tabs
    p = port if port is not None else detect_cdp_port()
    if p is None:
        return []
    try:
        items = _http_get_json(f"http://{CDP_HOST}:{p}/json/list", timeout=_REQ_TIMEOUT_S)
        if not isinstance(items, list):
            return []
        tabs: list[dict[str, Any]] = []
        for it in items:
            if not isinstance(it, dict) or it.get("type") != "page":
                continue
            tabs.append({
                "id": str(it.get("id") or ""),
                "title": str(it.get("title") or "").strip(),
                "url": str(it.get("url") or "").strip(),
                "ws_url": str(it.get("webSocketDebuggerUrl") or ""),
                "port": p,
            })
        return tabs
    except Exception:
        return []


def find_tab(query: str, tabs: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Match an open tab by title or URL substring (case-insensitive)."""
    q = (query or "").strip().lower()
    if not q:
        return None
    pool = tabs if tabs is not None else list_tabs()
    for t in pool:
        if q in t["title"].lower() or q in t["url"].lower():
            return t
    return None


def activate_tab(tab_id: str, port: int | None = None) -> bool:
    p = port if port is not None else detect_cdp_port()
    if p is None or not tab_id:
        return False
    try:
        _http_get_text(f"http://{CDP_HOST}:{p}/json/activate/{urllib.parse.quote(tab_id)}")
        return True
    except Exception:
        return False


def open_tab(url: str, port: int | None = None) -> dict[str, Any] | None:
    p = port if port is not None else detect_cdp_port()
    if p is None:
        return None
    enc = urllib.parse.quote(url, safe="")
    # Modern Chrome (>=111) requires HTTP PUT for /json/new (GET returns 405)
    for method in ("PUT", "GET"):
        try:
            data = _http_request_json(f"http://{CDP_HOST}:{p}/json/new?{enc}", method=method, timeout=_REQ_TIMEOUT_S)
            if isinstance(data, dict):
                return data
        except Exception:
            continue
    return None


def close_tab(tab_id: str, port: int | None = None) -> bool:
    p = port if port is not None else detect_cdp_port()
    if p is None or not tab_id:
        return False
    try:
        _http_get_text(f"http://{CDP_HOST}:{p}/json/close/{urllib.parse.quote(tab_id)}")
        return True
    except Exception:
        return False


def get_tabs_summary(max_tabs: int = 8) -> str:
    """Compact summary of open browser tabs for Gemini context."""
    tabs = list_tabs()
    if not tabs:
        return ""
    parts = []
    for t in tabs[:max_tabs]:
        title = (t["title"] or t["url"])[:30]
        parts.append(title)
    return "Browser tabs: " + ", ".join(parts)


# ── Minimal RFC 6455 localhost WebSocket RPC for single CDP commands ──

def _ws_send_text(sock: socket.socket, text: str) -> None:
    payload = text.encode("utf-8")
    mask = os.urandom(4)
    header = bytearray([0x81])  # FIN + text frame
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes(header) + masked)


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("WebSocket closed")
        buf.extend(chunk)
    return bytes(buf)


def _ws_recv_text(sock: socket.socket) -> str:
    while True:
        b1, b2 = _recv_exact(sock, 2)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
        if length > _MAX_WS_PAYLOAD:
            raise ValueError(f"CDP WebSocket frame exceeds max size ({length} bytes)")
        mask = _recv_exact(sock, 4) if masked else b""
        data = _recv_exact(sock, length)
        if masked:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        if opcode == 0x01:
            return data.decode("utf-8", errors="replace")
        if opcode == 0x08:
            raise ConnectionError("WebSocket close frame")


def cdp_command(ws_url: str, method: str, params: dict[str, Any] | None = None, timeout: float = 2.0) -> dict[str, Any]:
    """Execute a single CDP JSON-RPC command over a localhost WebSocket."""
    parsed = urllib.parse.urlparse(ws_url)
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Refusing non-localhost CDP WebSocket URL")
    port = parsed.port or 9222
    path = parsed.path or "/"
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    expected_accept = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")

    sock = socket.create_connection((parsed.hostname, port), timeout=timeout)
    try:
        sock.settimeout(timeout)
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {parsed.hostname}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(handshake.encode("ascii"))
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("Handshake closed")
            resp += chunk
        hdr = resp.decode("latin1", errors="replace")
        if "101" not in hdr.splitlines()[0] or expected_accept not in hdr:
            raise ConnectionError("Invalid WebSocket upgrade response")

        _ws_send_text(sock, json.dumps({"id": 1, "method": method, "params": params or {}}))
        for _ in range(12):
            msg = json.loads(_ws_recv_text(sock))
            if msg.get("id") == 1:
                return msg
        raise TimeoutError(f"No CDP response for {method}")
    finally:
        sock.close()


def navigate_tab(tab: dict[str, Any], url: str) -> bool:
    ws_url = str(tab.get("ws_url") or "")
    if not ws_url:
        return False
    try:
        res = cdp_command(ws_url, "Page.navigate", {"url": url})
        return "error" not in res
    except Exception:
        return False


def eval_js(tab: dict[str, Any], expression: str) -> Any:
    ws_url = str(tab.get("ws_url") or "")
    if not ws_url:
        return None
    try:
        res = cdp_command(
            ws_url,
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True},
        )
        return res.get("result", {}).get("result", {}).get("value")
    except Exception:
        return None


def get_page_state(tab: dict[str, Any]) -> dict[str, Any]:
    """Read structured DOM summary (url, title, selected text, media playing state)."""
    js = (
        "({title: document.title, url: location.href, "
        "selected: String(window.getSelection ? window.getSelection() : '').slice(0, 300), "
        "media: Array.from(document.querySelectorAll('video,audio')).map(m => ({paused: m.paused, ended: m.ended})).slice(0, 3)})"
    )
    val = eval_js(tab, js)
    return val if isinstance(val, dict) else {"title": tab.get("title", ""), "url": tab.get("url", "")}


def control_tab_media(tab: dict[str, Any], action: str) -> bool:
    """Direct HTML5 <video>/<audio> control inside an exact tab."""
    if action == "pause":
        expr = "Array.from(document.querySelectorAll('video,audio')).forEach(m => m.pause()) || true"
    elif action == "resume":
        expr = "Array.from(document.querySelectorAll('video,audio')).map(m => m.play()).length > 0"
    else:
        return False
    return bool(eval_js(tab, expr))
