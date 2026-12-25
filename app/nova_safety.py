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

from collections import OrderedDict
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
from pathlib import Path
import re
import sys
import threading
import time
import unicodedata
from typing import Any, Callable

# Fixed constant tag placed in SendInput dwExtraInfo so low-level hooks & UserTakeoverGuard
# distinguish NOVA-injected input from real physical user mouse/keyboard activity.
NOVA_INPUT_TAG: int = 0x4E564131  # "NVA1"

# ── Credential / Sensitive Window Exclusion (Title + Process EXE Matching) ──

_CREDENTIAL_WINDOW_RE = re.compile(
    r"\b(1password|bitwarden|keepass|lastpass|dashlane|proton\s*pass|credential\s+manager|"
    r"keychain|passwords?|login\s+key|nova\s*[-—]?\s*ai\s+models|secret\s+manager)\b",
    re.IGNORECASE,
)

PASSWORD_MANAGER_EXES: frozenset[str] = frozenset({
    "1password",
    "bitwarden",
    "keepassxc",
    "keepass",
    "dashlane",
    "lastpass",
    "protonpass",
    "credentialuibroker",
})

_INVISIBLE_CHARS_RE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0]"
)
_LOOKALIKES_TRANS = str.maketrans({
    "а": "a", "А": "A", "в": "b", "В": "B", "е": "e", "Е": "E", "ё": "e",
    "з": "3", "і": "i", "І": "I", "ї": "i", "ј": "j", "к": "k", "К": "K",
    "м": "m", "М": "M", "н": "h", "Н": "H", "о": "o", "О": "O", "р": "p",
    "Р": "P", "с": "c", "С": "C", "т": "t", "Т": "T", "у": "y", "У": "Y",
    "х": "x", "Х": "X", "ѕ": "s", "Ѕ": "S", "α": "a", "β": "b", "ε": "e",
    "ο": "o", "ρ": "p", "τ": "t", "χ": "x",
})


def strip_obfuscation(text: str) -> str:
    """Normalize invisible zero-width format characters and homoglyphs before risk matching."""
    if not text:
        return ""
    cleaned = _INVISIBLE_CHARS_RE.sub("", unicodedata.normalize("NFKC", str(text)))
    return cleaned.translate(_LOOKALIKES_TRANS)


def is_credential_window(window_title: str, exe_name: str = "") -> bool:
    """Return True when a window or its owning executable may display credentials or API keys."""
    if _CREDENTIAL_WINDOW_RE.search(window_title or ""):
        return True
    exe = re.sub(r"[^a-z0-9]", "", Path(exe_name or "").stem.lower())
    if exe and any(exe.startswith(p) for p in PASSWORD_MANAGER_EXES):
        return True
    title_sq = re.sub(r"[^a-z0-9]", "", (window_title or "").lower())
    if exe == "explorer" and title_sq == "credentialmanager":
        return True
    return False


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


    always_ask: bool = False  # True for credentials, payments, and quit/close shortcuts (even when confirmations=False)


class ActionSafetyEvaluator:
    """Structured pre-action evaluator inspecting tool, args, destination window & target element."""

    def evaluate(
        self,
        tool_name: str,
        args: dict[str, Any] | None = None,
        active_window: str = "",
        target_label: str = "",
        active_exe: str = "",
    ) -> SafetyDecision:
        t = (tool_name or "").strip().lower()
        a = args or {}
        win = (active_window or "").strip()
        lbl = strip_obfuscation(target_label or "").strip()
        arg_text = strip_obfuscation(" ".join(str(v) for v in a.values()))
        combined = f"{arg_text} {lbl}".strip()

        if t == "shell_command":
            return SafetyDecision(True, "blocked", "Arbitrary shell execution is blocked.", "shell", always_ask=True)

        if t == "press_key":
            raw_keys = re.sub(r"[\s_-]+", "+", str(a.get("keys") or a.get("action") or "").strip().lower()).strip("+")
            norm_tokens = [tok for tok in raw_keys.split("+") if tok]
            key_sig = "+".join(norm_tokens)
            if "ctrl+alt+del" in key_sig or "ctrl+alt+delete" in key_sig or "control+alt+del" in key_sig:
                return SafetyDecision(True, "blocked", f"Shortcut '{raw_keys}' is blocked for system stability.", "shell", always_ask=True)
            if key_sig in ("win+l", "windows+l", "shift+del", "shift+delete", "ctrl+shift+del", "ctrl+shift+delete"):
                return SafetyDecision(
                    True, "high",
                    f"Shortcut '{raw_keys}' locks or permanently clears data — confirm before running.",
                    "sensitive_setting",
                    always_ask=True,
                )
            if key_sig in ("alt+f4", "ctrl+w", "control+w", "ctrl+q", "control+q", "ctrl+f4", "control+f4"):
                return SafetyDecision(
                    True, "medium",
                    f"Shortcut '{raw_keys}' closes a window, tab, or app — confirm before running.",
                    "sensitive_setting",
                    always_ask=True,
                )

        if is_credential_window(win, active_exe) and t in ("type_text", "press_key", "click_element", "inspect_screen", "vision_task", "click", "ui_click"):
            return SafetyDecision(
                True, "high",
                f"Active window '{win[:40] or active_exe[:24]}' may contain credentials — confirm before interacting.",
                "credential",
                always_ask=True,
            )

        if t == "type_text" and _SENSITIVE_APPS_RE.search(strip_obfuscation(win)):
            if _EXTERNAL_VERB_RE.search(combined) or "\n" in str(a.get("text") or ""):
                return SafetyDecision(
                    True, "high",
                    f"Typing/submitting into sensitive app '{win[:40]}' requires confirmation.",
                    "external_send",
                )

        if re.search(r"\b(delete|remove|erase|uninstall|format|empty\s+recycle|shutdown|restart\s+pc)\b", combined, re.IGNORECASE):
            return SafetyDecision(
                True, "high",
                f"Destructive action on '{(target_label or 'target')[:48]}' requires confirmation.",
                "delete",
            )

        if re.search(r"\b(pay|purchase|buy|checkout|transfer|place\s+order|confirm\s+order|sign\s+in|log\s+in|password)\b", combined, re.IGNORECASE):
            is_cred = bool(re.search(r"\b(sign\s+in|log\s+in|password)\b", combined, re.IGNORECASE))
            return SafetyDecision(
                True, "high",
                f"{'Credential' if is_cred else 'Financial/purchase'} action ('{(target_label or 'target')[:48]}') always requires confirmation.",
                "credential" if is_cred else "purchase",
                always_ask=True,
            )

        if re.search(r"\b(send|post|publish|submit|forward|reply|bhej(?:o|do|de|na|ne))\b", lbl, re.IGNORECASE) or (
            _SENSITIVE_APPS_RE.search(strip_obfuscation(win)) and _EXTERNAL_VERB_RE.search(combined)
        ):
            return SafetyDecision(
                True, "high",
                f"External send/publish action targeting '{(target_label or win)[:48]}' requires confirmation.",
                "external_send",
            )

        if t in ("close_app",) and str(a.get("target") or "").lower() not in ("tab", "youtube tab", "google tab"):
            return SafetyDecision(
                True, "medium",
                f"Closing application '{str(a.get('target') or '')[:40]}' requires confirmation.",
                "sensitive_setting",
                always_ask=True,
            )

        if re.search(r"\b(regedit|firewall|bitlocker|defender|netplwiz|registry)\b", f"{win} {combined}", re.IGNORECASE):
            return SafetyDecision(
                True, "high",
                f"Sensitive system setting action ('{(win or 'target')[:40]}') requires confirmation.",
                "sensitive_setting",
            )

        return SafetyDecision(False, "low", "", "safe", always_ask=False)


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


class KillSwitch:
    """Emergency stop: Esc pressed twice within window_s stops all active execution."""

    def __init__(self, window_s: float = 1.0):
        self.window_s = float(window_s)
        self._last_esc: float | None = None
        self._stopped = threading.Event()
        self.reason: str | None = None

    def on_escape(self, t: float | None = None) -> bool:
        now = time.monotonic() if t is None else float(t)
        if self._last_esc is not None and 0.0 <= (now - self._last_esc) <= self.window_s:
            self.trigger("Esc pressed twice")
            self._last_esc = None
            return True
        self._last_esc = now
        return False

    def trigger(self, reason: str) -> None:
        if not self._stopped.is_set():
            self.reason = str(reason or "Stopped")
            self._stopped.set()

    def reset(self) -> None:
        self._last_esc = None
        self.reason = None
        self._stopped.clear()

    @property
    def stopped(self) -> bool:
        return self._stopped.is_set()


# ── Typed Secret Scrubber (typed text never reaches disk logs/memory) ──

_TYPED_LINE_RE = re.compile(
    r"""\b(type|write)(?:\s+|\s*:\s*)(["'“”‘’`])([^\r\n]*)""",
    re.IGNORECASE,
)
_TYPED_BARE_RE = re.compile(
    r"""(?:^|(?<=: ))(type|write)(?:\s*:\s*|\s+)(?![\[#"'“”‘’`])([^\r\n]+)""",
    re.MULTILINE | re.IGNORECASE,
)
_TYPED_PLACEHOLDER_RE = re.compile(r"^\[typed \d+ chars?: [a-z ]+\]$")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        d = int(ch)
        if idx % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


class TypedTextScrubber:
    """Tracks recently typed strings in memory so logs/activity show only length & kind."""

    MAX_VALUES = 256
    KINDS = ("text", "payment", "credential", "password", "card number")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: OrderedDict[str, str] = OrderedDict()
        self._pattern: re.Pattern[str] | None = None

    @classmethod
    def classify_kind(cls, value: str, hint: str = "text") -> str:
        digits = re.sub(r"[\s-]", "", value or "")
        if 13 <= len(digits) <= 19 and digits.isdigit() and _luhn_ok(digits):
            return "card number"
        return hint if hint in cls.KINDS else "text"

    def placeholder(self, value: str, kind: str | None = None) -> str:
        with self._lock:
            hint = self._values.get(value, "text")
        k = kind or self.classify_kind(value, hint)
        n = len(value)
        return f"[typed {n} char{'' if n == 1 else 's'}: {k}]"

    def remember(self, value: Any, kind: str = "text") -> None:
        if not isinstance(value, str) or not value:
            return
        k = self.classify_kind(value, kind)
        with self._lock:
            prev = self._values.pop(value, None)
            if prev is not None and self.KINDS.index(prev) > self.KINDS.index(k):
                k = prev
            self._values[value] = k
            while len(self._values) > self.MAX_VALUES:
                self._values.popitem(last=False)
            self._pattern = None

    def forget_all(self) -> None:
        with self._lock:
            self._values.clear()
            self._pattern = None

    def _compile(self) -> re.Pattern[str] | None:
        with self._lock:
            if self._pattern is None:
                parts: list[str] = []
                for val in sorted((v for v in self._values if len(v) >= 3), key=len, reverse=True):
                    esc = re.escape(val)
                    parts.append(rf"(?<!\w){esc}(?!\w)" if len(val) < 6 else esc)
                self._pattern = re.compile("|".join(parts)) if parts else re.compile(r"(?!)")
            return self._pattern

    def scrub(self, text: Any) -> Any:
        if not isinstance(text, str) or not text:
            return text
        qmap = {'"': '"', "'": "'", "“": "”", "”": "”", "‘": "’", "’": "’", "`": "`"}

        def _repl_q(m: re.Match[str]) -> str:
            verb, q, body = m.group(1), m.group(2), m.group(3)
            end = body.rfind(qmap.get(q, q))
            val, tail = (body[:end], body[end + 1 :]) if end >= 0 else (body, "")
            if _TYPED_PLACEHOLDER_RE.fullmatch(val.strip()):
                return m.group(0)
            return f"{verb} {self.placeholder(val)}{tail}"

        out = _TYPED_LINE_RE.sub(_repl_q, text)
        out = _TYPED_BARE_RE.sub(lambda m: f"{m.group(1)} {self.placeholder(m.group(2))}", out)
        pat = self._compile()
        if pat is not None and pat.pattern != "(?!)":
            out = pat.sub(lambda m: self.placeholder(m.group(0)), out)
        return out


_TYPED_SCRUBBER = TypedTextScrubber()


def remember_typed_secret(value: Any, kind: str = "text") -> None:
    _TYPED_SCRUBBER.remember(value, kind=kind)


def scrub_typed_secrets(text: Any) -> Any:
    return _TYPED_SCRUBBER.scrub(text)


def forget_typed_secrets() -> None:
    _TYPED_SCRUBBER.forget_all()


# ── Cross-Process Acting Lock (one live pointer/keyboard agent at a time) ──

class ActingLock:
    """Exclusive non-blocking lock preventing concurrent NOVA runs from fighting over input."""

    def __init__(self, lock_file: Path | None = None) -> None:
        self.lock_file = Path(lock_file) if lock_file else (Path.home() / ".nova" / "acting.lock")
        self._fd: int | None = None

    def acquire(self) -> tuple[bool, str]:
        try:
            self.lock_file.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self.lock_file), os.O_CREAT | os.O_RDWR, 0o600)
        except OSError as exc:
            return False, f"Unable to open acting lock: {exc.strerror or type(exc).__name__}"
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                except OSError:
                    os.close(fd)
                    return False, "Another NOVA session is already acting on this computer. Stop it first (Esc twice)."
            else:
                import fcntl
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    os.close(fd)
                    return False, "Another NOVA session is already acting on this computer."
            self._fd = fd
            return True, ""
        except Exception:
            try:
                os.close(fd)
            except Exception:
                pass
            return False, "Unable to lock acting state."

    def release(self) -> None:
        fd = self._fd
        self._fd = None
        if fd is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                try:
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        finally:
            try:
                os.close(fd)
            except Exception:
                pass


# ── Listen-Only Global Esc-Esc Kill Switch & Physical User-Input Tap ──

class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class GlobalKillSwitchMonitor:
    """Listen-only Win32 low-level hook detecting Esc x2 globally and real user takeover input."""

    ESC_VK = 0x1B
    WH_KEYBOARD_LL = 13
    WH_MOUSE_LL = 14
    WM_QUIT = 0x0012
    WM_KEYDOWN = 0x0100
    WM_SYSKEYDOWN = 0x0104
    WM_MOUSEMOVE = 0x0200
    WM_LBUTTONDOWN = 0x0201
    WM_RBUTTONDOWN = 0x0204
    WM_MBUTTONDOWN = 0x0207
    WM_MOUSEWHEEL = 0x020A

    def __init__(
        self,
        killswitch: KillSwitch | None = None,
        on_kill: Callable[[], None] | None = None,
        on_user_input: Callable[[str, int | None, float], None] | None = None,
    ) -> None:
        self.killswitch = killswitch or KillSwitch(window_s=1.0)
        self.on_kill = on_kill
        self.on_user_input = on_user_input
        self._thread: threading.Thread | None = None
        self._hook_tid: int | None = None
        self._ready = threading.Event()
        self.error: str = ""
        self._last_esc_ts: float | None = None
        self._lock = threading.Lock()

    def handle_event(self, kind: str, keycode: int | None, tagged: bool, now: float | None = None) -> bool:
        """Process one input event; returns True if Esc x2 kill switch triggered."""
        if tagged:
            return False
        t = time.monotonic() if now is None else float(now)
        if kind == "key_down" and keycode == self.ESC_VK:
            triggered = False
            with self._lock:
                triggered = self.killswitch.on_escape(t)
            if triggered:
                if self.on_kill is not None:
                    try:
                        self.on_kill()
                    except Exception:
                        pass
                return True
        if self.on_user_input is not None:
            try:
                self.on_user_input(kind, keycode, t)
            except Exception:
                pass
        return False

    def start(self) -> "GlobalKillSwitchMonitor":
        if os.name != "nt" or self._thread is not None and self._thread.is_alive():
            return self
        self._ready.clear()
        self.error = ""
        self._thread = threading.Thread(target=self._run_hooks, name="nova-global-killswitch", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=1.5)
        return self

    def stop(self) -> None:
        tid = self._hook_tid
        if os.name == "nt" and tid:
            try:
                ctypes.windll.user32.PostThreadMessageW(int(tid), self.WM_QUIT, 0, 0)
            except Exception:
                pass
        th = self._thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=1.5)
        self._hook_tid = None
        self._thread = None

    def _run_hooks(self) -> None:
        if os.name != "nt":
            self._ready.set()
            return
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        u32.SetWindowsHookExW.restype = wintypes.HANDLE
        u32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
        u32.UnhookWindowsHookEx.restype = wintypes.BOOL
        u32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        u32.CallNextHookEx.restype = ctypes.c_ssize_t
        u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        u32.GetMessageW.restype = ctypes.c_int
        u32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        u32.PeekMessageW.restype = wintypes.BOOL
        u32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.PostThreadMessageW.restype = wintypes.BOOL
        k32.GetCurrentThreadId.argtypes = []
        k32.GetCurrentThreadId.restype = wintypes.DWORD
        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k32.GetModuleHandleW.restype = wintypes.HANDLE

        msg = wintypes.MSG()
        u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

        def _kb_proc(n_code, wparam, lparam):
            if n_code >= 0 and int(wparam) in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN):
                try:
                    info = _KBDLLHOOKSTRUCT.from_address(int(lparam))
                    self.handle_event("key_down", int(info.vkCode), int(info.dwExtraInfo) == NOVA_INPUT_TAG)
                except Exception:
                    pass
            return u32.CallNextHookEx(None, n_code, wparam, lparam)

        def _ms_proc(n_code, wparam, lparam):
            wp = int(wparam)
            if n_code >= 0 and wp in (self.WM_MOUSEMOVE, self.WM_LBUTTONDOWN, self.WM_RBUTTONDOWN, self.WM_MBUTTONDOWN, self.WM_MOUSEWHEEL):
                kind = "mouse_move" if wp == self.WM_MOUSEMOVE else ("scroll" if wp == self.WM_MOUSEWHEEL else "mouse_down")
                try:
                    info = _MSLLHOOKSTRUCT.from_address(int(lparam))
                    self.handle_event(kind, None, int(info.dwExtraInfo) == NOVA_INPUT_TAG)
                except Exception:
                    pass
            return u32.CallNextHookEx(None, n_code, wparam, lparam)

        kb_ref = HOOKPROC(_kb_proc)
        ms_ref = HOOKPROC(_ms_proc)
        hmod = k32.GetModuleHandleW(None)
        h_kb = u32.SetWindowsHookExW(self.WH_KEYBOARD_LL, kb_ref, hmod, 0)
        h_ms = u32.SetWindowsHookExW(self.WH_MOUSE_LL, ms_ref, hmod, 0) if h_kb else None
        if not h_kb or not h_ms:
            if h_kb:
                u32.UnhookWindowsHookEx(h_kb)
            self.error = f"Global hook setup failed (err={ctypes.get_last_error()})"
            self._ready.set()
            return
        self._hook_tid = int(k32.GetCurrentThreadId())
        self._ready.set()
        try:
            while True:
                rc = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if rc <= 0:
                    break
        finally:
            u32.UnhookWindowsHookEx(h_kb)
            u32.UnhookWindowsHookEx(h_ms)
            self._hook_tid = None

