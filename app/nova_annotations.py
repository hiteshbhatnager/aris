"""
nova_annotations.py — Screen Guide Annotations, Validation & Anti-Spoofing Filter
================================================================================
Pure Python stdlib validator and state manager for click-through on-screen Guide
markups (`box`, `circle`, `arrow`, `step`, `label`, `card`, `clear`).

Security properties (inspired by Freefall's draw safety rules):
- Strips clickable Markdown / autolinks so overlays never create one-click trap links.
- Rejects text asking the user for passwords, PINs, OTPs, or secrets so overlays cannot
  spoof OS/browser credential prompts.
- Caps lengths, alpha floor (no near-invisible tricks), and concurrent active items.
"""

from __future__ import annotations

import re
import time
from typing import Any

MAX_ITEMS = 16
MAX_LABEL_CHARS = 120
MAX_CARD_CHARS = 480
DEFAULT_TTL_S = 8.0

ALLOWED_KINDS = frozenset({"box", "circle", "arrow", "step", "label", "card", "clear"})

ALLOWED_COLORS: dict[str, str] = {
    "blue": "#5275ED",
    "accent": "#5275ED",
    "sky": "#60A5FA",
    "indigo": "#818CF8",
    "green": "#4ADE80",
    "amber": "#FBBF24",
    "yellow": "#FBBF24",
    "red": "#F87171",
    "orange": "#FB923C",
    "white": "#F1F5F9",
}

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_MD_LINK_RE = re.compile(r"\[([^\]\n]*)\]\(([^)\n]*)\)")
_AUTOLINK_RE = re.compile(r"<([a-zA-Z][a-zA-Z0-9+.-]*:[^>\s]*)>")
_ASKS_SECRET_RE = re.compile(
    r"\b(?:enter|type|give|send|share|tell|provide|paste|input|write|re-?enter|confirm|submit|say|read out|"
    r"what(?:'s| is))\b[^.\n]{0,36}?\b(?:password|passcode|passphrase|pin|"
    r"(?:verification|security|one[- ]time|2fa|otp|login|sms|authentication)\s+code|api\s*key|secret)s?\b",
    re.IGNORECASE,
)


def asks_for_secret(text: str) -> bool:
    """Reject annotation text that tries to solicit credentials on screen."""
    return bool(_ASKS_SECRET_RE.search(text or ""))


def strip_links(text: str) -> str:
    """Neutralize Markdown links and autolinks so overlays show plain text only."""
    return _AUTOLINK_RE.sub(r"\1", _MD_LINK_RE.sub(r"\1", str(text or "")))


def resolve_color(color: str | None, default: str = "#5275ED") -> str:
    raw = str(color or "").strip().lower()
    if raw in ALLOWED_COLORS:
        return ALLOWED_COLORS[raw]
    if _HEX_RE.match(raw):
        if len(raw) == 9:
            alpha = int(raw[7:9], 16)
            if alpha < 0x40:
                return default
        return raw.upper()
    return default


def _clamp_int(val: Any, lo: int, hi: int, fallback: int) -> int:
    try:
        v = int(round(float(val)))
        return max(lo, min(hi, v))
    except Exception:
        return fallback


def validate_annotation(
    payload: dict[str, Any],
    *,
    screen_rect: tuple[int, int, int, int] = (0, 0, 1920, 1080),
) -> tuple[bool, dict[str, Any], str]:
    """Validate and map normalized [0..1000] (or pixel) geometry to virtual screen space."""
    if not isinstance(payload, dict):
        return False, {}, "Annotation payload must be a dictionary."
    kind = str(payload.get("kind") or payload.get("action") or "box").strip().lower()
    alias = {"rect": "box", "rectangle": "box", "highlight": "box", "badge": "step", "callout": "card"}
    kind = alias.get(kind, kind)
    if kind not in ALLOWED_KINDS:
        return False, {}, f"Unsupported annotation kind: {kind!r}"
    if kind == "clear":
        return True, {"kind": "clear"}, "Cleared screen annotations."

    raw_label = strip_links(str(payload.get("label") or payload.get("text") or "")).strip()
    if raw_label and asks_for_secret(raw_label):
        return False, {}, "Blocked screen annotation asking for a credential, OTP, or secret."
    cap = MAX_CARD_CHARS if kind == "card" else MAX_LABEL_CHARS
    label = " ".join(raw_label.split())[:cap]

    sl, st, sr, sb = screen_rect
    sw = max(320, sr - sl)
    sh = max(240, sb - st)
    is_norm = bool(payload.get("normalized", True))

    def _map_x(v: Any, default_n: int = 500) -> int:
        if is_norm:
            n = _clamp_int(v, 0, 1000, default_n)
            return int(round(sl + sw * (n / 1000.0)))
        return _clamp_int(v, sl, sr, sl + sw // 2)

    def _map_y(v: Any, default_n: int = 500) -> int:
        if is_norm:
            n = _clamp_int(v, 0, 1000, default_n)
            return int(round(st + sh * (n / 1000.0)))
        return _clamp_int(v, st, sb, st + sh // 2)

    x = _map_x(payload.get("x"), 500)
    y = _map_y(payload.get("y"), 500)
    if is_norm:
        w = max(28, int(round(sw * (_clamp_int(payload.get("w"), 40, 1000, 140) / 1000.0))))
        h = max(24, int(round(sh * (_clamp_int(payload.get("h"), 30, 1000, 70) / 1000.0))))
    else:
        w = _clamp_int(payload.get("w"), 24, sw, 140)
        h = _clamp_int(payload.get("h"), 20, sh, 70)

    x2 = _map_x(payload.get("x2"), 560)
    y2 = _map_y(payload.get("y2"), 560)
    if kind == "arrow" and abs(x2 - x) < 4 and abs(y2 - y) < 4:
        x2 = min(sr - 8, x + 72)

    radius = max(14, min(min(sw, sh) // 2, int(round(min(w, h) * 0.5))))
    step_num = _clamp_int(payload.get("step_num", payload.get("step", 1)), 1, 99, 1)
    keep = bool(payload.get("keep", False))
    ttl = 3600.0 if keep else max(2.0, min(30.0, float(payload.get("ttl_s", DEFAULT_TTL_S))))
    item_id = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("id") or ""))[:24] or f"{kind}_{int(time.monotonic() * 1000) % 100000}"

    if kind == "circle":
        # Center on (x, y) if box omitted
        bx = max(sl, min(sr - radius * 2, x - radius))
        by = max(st, min(sb - radius * 2, y - radius))
        bw, bh = radius * 2, radius * 2
    elif kind == "box":
        bx = max(sl, min(sr - 24, x - (w // 2 if is_norm else 0)))
        by = max(st, min(sb - 20, y - (h // 2 if is_norm else 0)))
        bw, bh = min(w, sr - bx), min(h, sb - by)
    else:
        bx, by, bw, bh = x, y, w, h

    item = {
        "id": item_id,
        "kind": kind,
        "x": bx,
        "y": by,
        "w": bw,
        "h": bh,
        "x2": x2,
        "y2": y2,
        "step_num": step_num,
        "label": label,
        "color": resolve_color(payload.get("color")),
        "keep": keep,
        "expires_at": time.monotonic() + ttl,
    }
    return True, item, f"Showing guide {kind}" + (f": {label}" if label else ".")
