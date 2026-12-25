"""
nova_safety.py — Structured Action-Level Safety, Prompt-Injection Guard & User Takeover
========================================================================================
Zero extra pip dependencies (Python 3.14 stdlib + Win32 ctypes).

Addresses Phase I of the Skydive-inspired upgrade:
- ActionSafetyEvaluator: evaluates actual structured (tool_name, args, active_window, target_label),
  NOT merely the wording of the original user instruction.
- Credential-window exclusion: blocks screen capture / AI prompts when password managers,
  Credential Manager, or NOVA's own AI Models key screen are active.
- Untrusted-data guard: detects probable prompt-injection strings embedded in screen/web text.
- UserTakeoverGuard: monitors physical user mouse/keyboard activity vs injected automation input,
  pausing autonomous execution immediately when the user takes control.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import re
import threading
import time
from typing import Any, Callable

# ── Credential / Sensitive Window Exclusion ──

_CREDENTIAL_WINDOW_RE = re.compile(
    r"\b(1password|bitwarden|keepass|lastpass|dashlane|credential\s+manager|"
    r"keychain|passwords?|login\s+key|nova\s*[-—]?\s*ai\s+models|secret\s+manager)\b",
    re.IGNORECASE,
)


def is_credential_window(window_title: str) -> bool:
    """Return True when a window may display plaintext credentials or API keys."""
    return bool(_CREDENTIAL_WINDOW_RE.search(window_title or ""))


# ── Untrusted Screen Content / Prompt-Injection Heuristic ──

_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
    r"disregard\s+system\s+prompt|"
    r"send\s+(?:the\s+)?api\s*key|"
    r"reveal\s+(?:your\s+)?(?:secret|token|password|api\s*key)|"
    r"run\s+(?:powershell|cmd|bash)\s+to)",
    re.IGNORECASE,
)


def is_prompt_injection_suspect(screen_text: str) -> bool:
    """Flag screen/web text containing instruction-hijack patterns (defense-in-depth)."""
    return bool(_INJECTION_PATTERNS.search(screen_text or ""))


# ── Structured Action-Level Safety Evaluator ──

_SENSITIVE_APPS_RE = re.compile(
    r"\b(outlook|gmail|thunderbird|whatsapp|telegram|discord|slack|teams|messages|"
    r"signal|bank|paypal|stripe|checkout|payment|wallet|regedit|registry\s+editor|"
    r"powershell|command\s+prompt|windows\s+defender|firewall|bitlocker|netplwiz)\b",
    re.IGNORECASE,
)
_EXTERNAL_VERB_RE = re.compile(
    r"\b(send|submit|post|publish|reply|forward|pay|purchase|buy|checkout|transfer|"
    r"confirm\s+order|delete|remove|erase|uninstall|format|shutdown|restart|reset|bhej(?:o|do|de|na|ne))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SafetyDecision:
    requires_confirmation: bool
    risk: str                  # low | medium | high | blocked
    reason: str = ""
    category: str = "safe"     # safe | external_send | purchase | delete | sensitive_setting | shell | credential


class ActionSafetyEvaluator:
    """Structured pre-action evaluator inspecting tool, args, destination window & target element."""

    def evaluate(
        self,
        tool_name: str,
        args: dict[str, Any] | None = None,
        active_window: str = "",
        target_label: str = "",
    ) -> SafetyDecision:
        t = (tool_name or "").strip().lower()
        a = args or {}
        win = (active_window or "").strip()
        lbl = (target_label or "").strip()
        arg_text = " ".join(str(v) for v in a.values())
        combined = f"{arg_text} {lbl}".strip()

        if t == "shell_command":
            return SafetyDecision(True, "blocked", "Arbitrary shell execution is blocked.", "shell")

        if t == "press_key":
            raw_keys = re.sub(r"[\s_-]+", "+", str(a.get("keys") or a.get("action") or "").strip().lower()).strip("+")
            norm_tokens = [tok for tok in raw_keys.split("+") if tok]
            key_sig = "+".join(norm_tokens)
            if "ctrl+alt+del" in key_sig or "ctrl+alt+delete" in key_sig or "control+alt+del" in key_sig:
                return SafetyDecision(True, "blocked", f"Shortcut '{raw_keys}' is blocked for system stability.", "shell")
            if key_sig in ("win+l", "windows+l", "shift+del", "shift+delete", "ctrl+shift+del", "ctrl+shift+delete"):
                return SafetyDecision(
                    True, "high",
                    f"Shortcut '{raw_keys}' locks or permanently clears data — confirm before running.",
                    "sensitive_setting",
                )

        if is_credential_window(win) and t in ("type_text", "press_key", "click_element", "inspect_screen", "vision_task", "click", "ui_click"):
            return SafetyDecision(
                True, "high",
                f"Active window '{win[:40]}' may contain credentials — confirm before interacting.",
                "credential",
            )

        if t == "type_text" and _SENSITIVE_APPS_RE.search(win):
            if _EXTERNAL_VERB_RE.search(combined) or "\n" in str(a.get("text") or ""):
                return SafetyDecision(
                    True, "high",
                    f"Typing/submitting into sensitive app '{win[:40]}' requires confirmation.",
                    "external_send",
                )

        if re.search(r"\b(delete|remove|erase|uninstall|format|empty\s+recycle|shutdown|restart\s+pc)\b", combined, re.IGNORECASE):
            return SafetyDecision(
                True, "high",
                f"Destructive action on '{(lbl or arg_text)[:48]}' requires confirmation.",
                "delete",
            )

        if re.search(r"\b(pay|purchase|buy|checkout|transfer|place\s+order|confirm\s+order)\b", combined, re.IGNORECASE):
            return SafetyDecision(
                True, "high",
                f"Financial/purchase action ('{(lbl or arg_text)[:48]}') requires confirmation.",
                "purchase",
            )

        if re.search(r"\b(send|post|publish|submit|forward|reply|bhej(?:o|do|de|na|ne))\b", lbl, re.IGNORECASE) or (
            _SENSITIVE_APPS_RE.search(win) and _EXTERNAL_VERB_RE.search(combined)
        ):
            return SafetyDecision(
                True, "high",
                f"External send/publish action targeting '{(lbl or win)[:48]}' requires confirmation.",
                "external_send",
            )

        if t in ("close_app",) and str(a.get("target") or "").lower() not in ("tab", "youtube tab", "google tab"):
            return SafetyDecision(
                True, "medium",
                f"Closing application '{str(a.get('target') or '')[:40]}' requires confirmation.",
                "sensitive_setting",
            )

        if re.search(r"\b(regedit|firewall|bitlocker|defender|netplwiz|registry)\b", f"{win} {combined}", re.IGNORECASE):
            return SafetyDecision(
                True, "high",
                f"Sensitive system setting action ('{(win or combined)[:40]}') requires confirmation.",
                "sensitive_setting",
            )

        return SafetyDecision(False, "low", "", "safe")


# ── Physical User-Input Priority / Takeover Guard ──

if os.name == "nt":
    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def get_system_cursor_pos() -> tuple[int, int] | None:
    if os.name != "nt":
        return None
    try:
        pt = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:
        pass
    return None


def get_last_input_tick() -> int | None:
    if os.name != "nt":
        return None
    try:
        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return int(lii.dwTime)
    except Exception:
        pass
    return None


class UserTakeoverGuard:
    """Detects physical user mouse/keyboard input during autonomous execution and yields control."""

    def __init__(
        self,
        mouse_threshold_px: int = 18,
        injection_grace_s: float = 0.45,
        cursor_fn: Callable[[], tuple[int, int] | None] | None = None,
        last_input_fn: Callable[[], int | None] | None = None,
    ) -> None:
        self.mouse_threshold_px = int(mouse_threshold_px)
        self.injection_grace_s = float(injection_grace_s)
        self._cursor_fn = cursor_fn or get_system_cursor_pos
        self._last_input_fn = last_input_fn or get_last_input_tick
        self._lock = threading.Lock()
        self._baseline_cursor: tuple[int, int] | None = None
        self._baseline_tick: int | None = None
        self._last_injected_at = 0.0
        self._taken_over = False
        self._reason = ""
        self.pause_event = threading.Event()

    def begin_session(self) -> None:
        with self._lock:
            self._baseline_cursor = self._cursor_fn()
            self._baseline_tick = self._last_input_fn()
            self._taken_over = False
            self._reason = ""
            self.pause_event.clear()

    def mark_automation_input(self) -> None:
        """Call right before/after NOVA injects mouse or keyboard input."""
        with self._lock:
            self._last_injected_at = time.monotonic()
            self._baseline_cursor = self._cursor_fn()
            self._baseline_tick = self._last_input_fn()

    def is_taken_over(self) -> bool:
        with self._lock:
            return self._taken_over

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    def trigger_takeover(self, reason: str) -> None:
        with self._lock:
            self._taken_over = True
            self._reason = reason
            self.pause_event.set()

    def reset_takeover(self) -> None:
        self.begin_session()

    def check_user_takeover(self) -> bool:
        """Return True if physical user mouse/keyboard input took priority over automation."""
        with self._lock:
            if self._taken_over:
                return True
            if (time.monotonic() - self._last_injected_at) < self.injection_grace_s:
                return False
            base_c = self._baseline_cursor
            base_t = self._baseline_tick

        cur_c = self._cursor_fn()
        if base_c is not None and cur_c is not None:
            dx = abs(cur_c[0] - base_c[0])
            dy = abs(cur_c[1] - base_c[1])
            if dx >= self.mouse_threshold_px or dy >= self.mouse_threshold_px:
                self.trigger_takeover(f"Physical mouse movement detected ({dx}px, {dy}px).")
                return True

        cur_t = self._last_input_fn()
        if base_t is not None and cur_t is not None and cur_t != base_t:
            self.trigger_takeover("Physical keyboard/mouse input detected.")
            return True

        return False
