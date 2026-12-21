"""NOVA Chrome/Edge Native Messaging Host (stdlib-only, zero network ports).

Implements the official length-prefixed JSON protocol on binary stdin/stdout:
- 4-byte unsigned little-endian length prefix + UTF-8 JSON payload
- Strict 1 MB max frame size
- Zero debug output to stdout (logs go strictly to runs/native_host.log)
- Persists sanitized tab snapshots to runs/browser_bridge_state.json
"""

from __future__ import annotations

import json
import struct
import sys
import time
from pathlib import Path
from typing import Any

MAX_MSG_BYTES = 1_048_576  # 1 MB hard cap
APP_DIR = Path(__file__).resolve().parent
RUNS_DIR = APP_DIR.parent / "runs"
STATE_PATH = RUNS_DIR / "browser_bridge_state.json"
LOG_PATH = RUNS_DIR / "native_host.log"


def _log(msg: str) -> None:
    try:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def read_native_message() -> dict[str, Any] | None:
    raw_len = sys.stdin.buffer.read(4)
    if not raw_len or len(raw_len) < 4:
        return None
    length = struct.unpack("<I", raw_len)[0]
    if length == 0 or length > MAX_MSG_BYTES:
        raise ValueError(f"Invalid native message length: {length}")
    payload = sys.stdin.buffer.read(length)
    if len(payload) < length:
        return None
    obj = json.loads(payload.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("Native message must be a JSON object")
    return obj


def write_native_message(obj: dict[str, Any]) -> None:
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    if len(raw) > MAX_MSG_BYTES:
        raise ValueError("Response exceeds max native message size")
    sys.stdout.buffer.write(struct.pack("<I", len(raw)))
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()


def _save_snapshot(tabs: list[Any]) -> None:
    try:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        clean_tabs = []
        for t in tabs[:100]:
            if not isinstance(t, dict):
                continue
            clean_tabs.append({
                "id": str(t.get("id") or ""),
                "windowId": t.get("windowId"),
                "active": bool(t.get("active", False)),
                "title": str(t.get("title") or "")[:200],
                "url": str(t.get("url") or "")[:500],
            })
        data = {"updated_at": time.time(), "tabs": clean_tabs}
        tmp = STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE_PATH)
    except Exception as exc:
        _log(f"save_snapshot error: {exc}")


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    mtype = str(msg.get("type") or "")
    if mtype == "ping":
        return {"req_id": msg.get("req_id", ""), "ok": True, "host": "nova_native_host"}
    if mtype == "tabs_snapshot":
        tabs = msg.get("tabs")
        if isinstance(tabs, list):
            _save_snapshot(tabs)
        return {"req_id": msg.get("req_id", ""), "ok": True}
    return {"req_id": msg.get("req_id", ""), "ok": True}


def main() -> None:
    _log("Native messaging host started")
    try:
        while True:
            msg = read_native_message()
            if msg is None:
                break
            resp = handle_message(msg)
            if resp is not None:
                write_native_message(resp)
    except Exception as exc:
        _log(f"Fatal error: {exc}")
    finally:
        _log("Native messaging host stopped")


if __name__ == "__main__":
    main()
