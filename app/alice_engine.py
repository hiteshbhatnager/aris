"""Alice/Ares Core Engine — Deterministic State Machine, Structured Logger,
Conversation Memory, Tool Validation & Native Windows TTS (0 extra deps).
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable


class VoiceState(str, Enum):
    IDLE = "IDLE"
    WAKE_WORD_DETECTED = "WAKE_WORD_DETECTED"
    LISTENING = "LISTENING"
    TRANSCRIBING = "TRANSCRIBING"
    THINKING = "THINKING"
    EXECUTING = "EXECUTING"
    SPEAKING = "SPEAKING"
    WAITING_FOR_FOLLOW_UP = "WAITING_FOR_FOLLOW_UP"
    ERROR = "ERROR"
    RECOVERING = "RECOVERING"


# Strict valid state transition table
VALID_TRANSITIONS: dict[VoiceState, set[VoiceState]] = {
    VoiceState.IDLE: {
        VoiceState.LISTENING,
        VoiceState.WAKE_WORD_DETECTED,
        VoiceState.THINKING,
        VoiceState.EXECUTING,
        VoiceState.SPEAKING,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.WAKE_WORD_DETECTED: {
        VoiceState.LISTENING,
        VoiceState.SPEAKING,
        VoiceState.THINKING,
        VoiceState.EXECUTING,
        VoiceState.IDLE,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.LISTENING: {
        VoiceState.TRANSCRIBING,
        VoiceState.WAKE_WORD_DETECTED,
        VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.IDLE,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.TRANSCRIBING: {
        VoiceState.WAKE_WORD_DETECTED,
        VoiceState.THINKING,
        VoiceState.EXECUTING,
        VoiceState.SPEAKING,
        VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.LISTENING,
        VoiceState.IDLE,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.THINKING: {
        VoiceState.EXECUTING,
        VoiceState.SPEAKING,
        VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.IDLE,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.EXECUTING: {
        VoiceState.SPEAKING,
        VoiceState.THINKING,
        VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.IDLE,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.SPEAKING: {
        VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.LISTENING,
        VoiceState.IDLE,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.WAITING_FOR_FOLLOW_UP: {
        VoiceState.LISTENING,
        VoiceState.TRANSCRIBING,
        VoiceState.THINKING,
        VoiceState.EXECUTING,
        VoiceState.WAKE_WORD_DETECTED,
        VoiceState.IDLE,
        VoiceState.ERROR,
        VoiceState.RECOVERING,
    },
    VoiceState.ERROR: {
        VoiceState.RECOVERING,
        VoiceState.IDLE,
        VoiceState.LISTENING,
    },
    VoiceState.RECOVERING: {
        VoiceState.IDLE,
        VoiceState.LISTENING,
        VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.ERROR,
    },
}


# Per-state max timeout in seconds (prevents permanent hangs)
STATE_TIMEOUTS_S: dict[VoiceState, float] = {
    VoiceState.WAKE_WORD_DETECTED: 4.0,
    VoiceState.TRANSCRIBING: 16.0,
    VoiceState.THINKING: 22.0,
    VoiceState.EXECUTING: 45.0,
    VoiceState.SPEAKING: 14.0,
    VoiceState.RECOVERING: 5.0,
    VoiceState.ERROR: 3.0,
}


class VoiceStateMachine:
    """Thread-safe deterministic voice interaction state machine with timeout recovery."""

    def __init__(
        self,
        on_transition: Callable[[VoiceState, VoiceState, str, str], None] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._state = VoiceState.IDLE
        self._entered_at = time.monotonic()
        self._request_id = ""
        self._on_transition = on_transition
        self.transition_history: deque[dict] = deque(maxlen=80)

    @property
    def state(self) -> VoiceState:
        with self._lock:
            return self._state

    @property
    def request_id(self) -> str:
        with self._lock:
            return self._request_id

    @property
    def elapsed_s(self) -> float:
        with self._lock:
            return time.monotonic() - self._entered_at

    def new_request(self) -> str:
        rid = uuid.uuid4().hex[:8]
        with self._lock:
            self._request_id = rid
        return rid

    def transition(self, target: VoiceState, reason: str = "", force: bool = False) -> bool:
        cb = None
        prev = None
        rid = ""
        with self._lock:
            if target == self._state:
                return True
            allowed = VALID_TRANSITIONS.get(self._state, set())
            if not force and target not in allowed:
                return False
            prev = self._state
            dur_ms = round((time.monotonic() - self._entered_at) * 1000, 1)
            self._state = target
            self._entered_at = time.monotonic()
            rid = self._request_id or "-"
            self.transition_history.append({
                "t": time.strftime("%H:%M:%S"),
                "req_id": rid,
                "from": prev.value,
                "to": target.value,
                "ms": dur_ms,
                "reason": reason,
            })
            cb = self._on_transition
        if cb is not None and prev is not None:
            try:
                cb(prev, target, reason, rid)
            except Exception:
                pass
        return True

    def is_timed_out(self) -> bool:
        with self._lock:
            limit = STATE_TIMEOUTS_S.get(self._state)
            if limit is None:
                return False
            return (time.monotonic() - self._entered_at) > limit


class StructuredLogger:
    """Thread-safe structured JSONL + human-readable logger (never logs secrets)."""

    _SECRET_KEYS = ("api_key", "apikey", "password", "token", "secret", "gemini_api_key")

    def __init__(self, runs_dir: Path) -> None:
        self.runs_dir = runs_dir
        self.text_log = runs_dir / "voice_activity.log"
        self.json_log = runs_dir / "diagnostics.jsonl"
        self._lock = threading.Lock()
        self.recent: deque[str] = deque(maxlen=120)

    def _scrub(self, text: str) -> str:
        out = text
        if "AQ." in out or "AIza" in out or "sk-" in out:
            out = "[REDACTED_KEY_MATERIAL]"
        return out

    def log(
        self,
        stage: str,
        message: str = "",
        req_id: str = "-",
        duration_ms: float | None = None,
        extra: dict | None = None,
    ) -> str:
        ts = time.strftime("%H:%M:%S")
        safe_msg = self._scrub(str(message))
        dur_part = f" ({round(duration_ms)}ms)" if duration_ms is not None else ""
        line = f"[{ts}] [{req_id}] [{stage}] {safe_msg}{dur_part}\n"
        record = {
            "ts": ts,
            "req_id": req_id,
            "stage": stage,
            "message": safe_msg,
        }
        if duration_ms is not None:
            record["duration_ms"] = round(duration_ms, 1)
        if extra:
            record["extra"] = {
                k: ("[REDACTED]" if k.lower() in self._SECRET_KEYS else v)
                for k, v in extra.items()
            }
        with self._lock:
            self.recent.append(line.strip())
            try:
                self.runs_dir.mkdir(parents=True, exist_ok=True)
                with self.text_log.open("a", encoding="utf-8") as f:
                    f.write(line)
                with self.json_log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except Exception:
                pass
        return line


@dataclass
class ConversationTurn:
    role: str
    text: str
    commands: list[str] = field(default_factory=list)
    ts: float = field(default_factory=time.time)


class ConversationMemory:
    """Maintains short-term multi-turn session context for follow-up commands."""

    def __init__(self, max_turns: int = 12) -> None:
        self._turns: deque[ConversationTurn] = deque(maxlen=max_turns)

    def add(self, role: str, text: str, commands: list[str] | None = None) -> None:
        self._turns.append(ConversationTurn(role=role, text=text, commands=list(commands or [])))

    def clear(self) -> None:
        self._turns.clear()

    def recent_context_text(self, limit: int = 6) -> str:
        items = list(self._turns)[-limit:]
        if not items:
            return "(no prior turns)"
        lines = []
        for t in items:
            cmd_info = f" [actions: {', '.join(t.commands)}]" if t.commands else ""
            lines.append(f"{t.role}: {t.text}{cmd_info}")
        return "\n".join(lines)


class WindowsTTS:
    """Zero-dependency Windows Text-to-Speech using System.Speech.Synthesis.

    Supports immediate interruption (cancel) and echo-guard window tracking.
    """

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._speaking = False
        self._last_finished_at = 0.0

    @property
    def is_speaking(self) -> bool:
        with self._lock:
            return self._speaking

    def in_echo_guard(self, guard_s: float = 0.65) -> bool:
        """True while speaking or briefly after finishing, to avoid self-triggering."""
        with self._lock:
            if self._speaking:
                return True
            return (time.monotonic() - self._last_finished_at) < guard_s

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
            was_speaking = self._speaking
            self._speaking = False
            if was_speaking:
                self._last_finished_at = time.monotonic()
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def speak_async(
        self,
        text: str,
        on_start: Callable[[], None] | None = None,
        on_done: Callable[[], None] | None = None,
    ) -> None:
        clean = (text or "").strip()
        if not clean or os.name != "nt":
            if on_done:
                on_done()
            return
        self.stop()
        # Keep spoken confirmations concise and safe to pass to PowerShell
        short = clean[:200].replace("'", " ").replace('"', " ").replace("\n", " ").replace("\r", " ")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            f"$s.Speak('{short}'); "
            "$s.Dispose()"
        )

        def worker() -> None:
            with self._lock:
                self._speaking = True
            if on_start:
                try:
                    on_start()
                except Exception:
                    pass
            try:
                proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                with self._lock:
                    self._proc = proc
                proc.wait(timeout=12)
            except Exception:
                pass
            finally:
                with self._lock:
                    self._proc = None
                    self._speaking = False
                    self._last_finished_at = time.monotonic()
                if on_done:
                    try:
                        on_done()
                    except Exception:
                        pass

        threading.Thread(target=worker, daemon=True).start()


# Allowed structured tool definitions for validation
ALLOWED_TOOL_NAMES = {
    "scroll",
    "open_app",
    "close_app",
    "open_url",
    "search_youtube",
    "search_google",
    "window_action",
    "tab_action",
    "type_text",
    "media_action",
    "speak_only",
    "vision_task",
}


def validate_tool_call(tool: str, args: dict | None = None) -> tuple[bool, str]:
    """Validate tool name and arguments before execution."""
    if not isinstance(tool, str) or tool not in ALLOWED_TOOL_NAMES:
        return False, f"Unknown tool: {tool!r}"
    if args is not None and not isinstance(args, dict):
        return False, "Tool arguments must be a dictionary."
    a = args or {}
    if tool in ("open_app", "close_app", "search_youtube", "search_google", "type_text", "vision_task"):
        val = a.get("target") or a.get("query") or a.get("text") or ""
        if not isinstance(val, str) or not val.strip():
            return False, f"Tool {tool!r} requires a non-empty string argument."
    return True, "ok"
