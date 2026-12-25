"""NOVA Core Engine — Identity, Centralized Wake Word, State Machine,
Structured Logger, Conversation Memory, Tool Registry & Native Windows TTS.

Zero external pip dependencies.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

# ── Centralized Application Identity ──
APP_NAME = "NOVA"
APP_DISPLAY_NAME = "Nova"
APP_TAGLINE = "Intelligence in motion."
APP_VERSION = "2.1.0"

# ── Centralized Wake-Word Configuration ──
WAKE_WORD_PRIMARY = "Nova"
WAKE_WORD_DISPLAY_LIST = ("Nova", "Hey Nova", "Hello Nova", "OK Nova", "नोवा", "हे नोवा")

# Strict activation prefix matcher (never accepts unrelated words, never strips mid-command 'Nova')
_WAKE_PREFIX_RE = re.compile(
    r"^\s*(?:hey|hi|ok|okay|hello|yo|arey|sun|suno|हे|है|सुनो)?[\s,.:!?-]*"
    r"(?:nova|noova|nowa|नोवा)(?:[\s,.:!?-]+ji)?"
    r"(?:[\s,.:!?-]+(.*)|$)",
    re.IGNORECASE,
)

TRIGGER_KEYWORD_RE = re.compile(
    r"[\s,;:.!?]*(?:stop|go|execute|run it|do it|send it|over|now please)[\s.!?,]*$",
    re.IGNORECASE,
)


_WAKE_BOUNDARY_RE = re.compile(
    r"(?:^|\b(?:hey|hi|ok|okay|hello|हे|है)\s+)(?:nova|noova|nowa|नोवा)(?:[\s,.:!?-]+ji)?(?:[\s,.:!?-]+(.*)|$)",
    re.IGNORECASE,
)


def extract_after_wake_word(text: str) -> tuple[bool, str]:
    """Return (matched, command_after_prefix). Matches strict prefix or explicit 'hey Nova' greeting after filler."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False, ""
    m = _WAKE_PREFIX_RE.match(cleaned)
    if not m:
        m = _WAKE_BOUNDARY_RE.search(cleaned)
    if not m:
        return False, ""
    rest = (m.group(1) or "").strip(" ,;:.!?")
    return True, rest


def strip_wake_prefix(text: str) -> str:
    """Strip ONLY a leading wake-word prefix, preserving legitimate 'Nova' later in text."""
    woke, rest = extract_after_wake_word(text)
    if woke:
        return rest
    return (text or "").strip(" ,;:.!?")


def strip_trigger_keyword(text: str) -> str:
    cleaned = (text or "").strip()
    stripped = TRIGGER_KEYWORD_RE.sub("", cleaned).strip(" ,;:.!?")
    return stripped if stripped else cleaned.strip(" ,;:.!?")


# ── Deterministic 15-State Voice State Machine ──

class VoiceState(str, Enum):
    IDLE = "IDLE"
    STANDBY = "STANDBY"
    WAKE_WORD_DETECTED = "WAKE_WORD_DETECTED"
    LISTENING = "LISTENING"
    TRANSCRIBING = "TRANSCRIBING"
    THINKING = "THINKING"
    EXECUTING = "EXECUTING"
    SPEAKING = "SPEAKING"
    WAITING_FOR_FOLLOW_UP = "WAITING_FOR_FOLLOW_UP"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"
    RECOVERING = "RECOVERING"
    DISCONNECTED = "DISCONNECTED"


VALID_TRANSITIONS: dict[VoiceState, set[VoiceState]] = {
    VoiceState.IDLE: {
        VoiceState.STANDBY, VoiceState.LISTENING, VoiceState.WAKE_WORD_DETECTED,
        VoiceState.THINKING, VoiceState.EXECUTING, VoiceState.SPEAKING,
        VoiceState.WAITING_FOR_APPROVAL, VoiceState.PAUSED, VoiceState.ERROR,
        VoiceState.RECOVERING, VoiceState.DISCONNECTED,
    },
    VoiceState.STANDBY: {
        VoiceState.LISTENING, VoiceState.WAKE_WORD_DETECTED, VoiceState.IDLE,
        VoiceState.PAUSED, VoiceState.CANCELLED, VoiceState.ERROR,
        VoiceState.RECOVERING, VoiceState.DISCONNECTED,
    },
    VoiceState.WAKE_WORD_DETECTED: {
        VoiceState.LISTENING, VoiceState.SPEAKING, VoiceState.THINKING,
        VoiceState.EXECUTING, VoiceState.CANCELLED, VoiceState.IDLE,
        VoiceState.STANDBY, VoiceState.ERROR, VoiceState.RECOVERING,
    },
    VoiceState.LISTENING: {
        VoiceState.TRANSCRIBING, VoiceState.WAKE_WORD_DETECTED,
        VoiceState.WAITING_FOR_FOLLOW_UP, VoiceState.STANDBY, VoiceState.PAUSED,
        VoiceState.CANCELLED, VoiceState.IDLE, VoiceState.ERROR,
        VoiceState.RECOVERING, VoiceState.DISCONNECTED,
    },
    VoiceState.TRANSCRIBING: {
        VoiceState.WAKE_WORD_DETECTED, VoiceState.THINKING, VoiceState.EXECUTING,
        VoiceState.SPEAKING, VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.WAITING_FOR_APPROVAL, VoiceState.LISTENING, VoiceState.STANDBY,
        VoiceState.CANCELLED, VoiceState.IDLE, VoiceState.ERROR,
        VoiceState.RECOVERING, VoiceState.DISCONNECTED,
    },
    VoiceState.THINKING: {
        VoiceState.EXECUTING, VoiceState.SPEAKING, VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.WAITING_FOR_APPROVAL, VoiceState.CANCELLED, VoiceState.IDLE,
        VoiceState.STANDBY, VoiceState.ERROR, VoiceState.RECOVERING,
        VoiceState.DISCONNECTED,
    },
    VoiceState.EXECUTING: {
        VoiceState.SPEAKING, VoiceState.THINKING, VoiceState.WAITING_FOR_FOLLOW_UP,
        VoiceState.WAITING_FOR_APPROVAL, VoiceState.CANCELLED, VoiceState.IDLE,
        VoiceState.STANDBY, VoiceState.ERROR, VoiceState.RECOVERING,
    },
    VoiceState.SPEAKING: {
        VoiceState.WAITING_FOR_FOLLOW_UP, VoiceState.LISTENING, VoiceState.STANDBY,
        VoiceState.CANCELLED, VoiceState.IDLE, VoiceState.ERROR, VoiceState.RECOVERING,
    },
    VoiceState.WAITING_FOR_FOLLOW_UP: {
        VoiceState.LISTENING, VoiceState.TRANSCRIBING, VoiceState.THINKING,
        VoiceState.EXECUTING, VoiceState.WAKE_WORD_DETECTED, VoiceState.STANDBY,
        VoiceState.PAUSED, VoiceState.CANCELLED, VoiceState.IDLE,
        VoiceState.ERROR, VoiceState.RECOVERING,
    },
    VoiceState.WAITING_FOR_APPROVAL: {
        VoiceState.EXECUTING, VoiceState.CANCELLED, VoiceState.IDLE,
        VoiceState.STANDBY, VoiceState.LISTENING, VoiceState.ERROR,
    },
    VoiceState.PAUSED: {
        VoiceState.IDLE, VoiceState.STANDBY, VoiceState.LISTENING,
        VoiceState.RECOVERING, VoiceState.CANCELLED,
    },
    VoiceState.CANCELLED: {
        VoiceState.IDLE, VoiceState.STANDBY, VoiceState.LISTENING, VoiceState.RECOVERING,
    },
    VoiceState.ERROR: {
        VoiceState.RECOVERING, VoiceState.IDLE, VoiceState.STANDBY,
        VoiceState.LISTENING, VoiceState.DISCONNECTED,
    },
    VoiceState.RECOVERING: {
        VoiceState.IDLE, VoiceState.STANDBY, VoiceState.LISTENING,
        VoiceState.WAITING_FOR_FOLLOW_UP, VoiceState.ERROR, VoiceState.DISCONNECTED,
    },
    VoiceState.DISCONNECTED: {
        VoiceState.RECOVERING, VoiceState.IDLE, VoiceState.STANDBY, VoiceState.LISTENING,
    },
}

STATE_TIMEOUTS_S: dict[VoiceState, float] = {
    VoiceState.WAKE_WORD_DETECTED: 4.0,
    VoiceState.TRANSCRIBING: 18.0,
    VoiceState.THINKING: 24.0,
    VoiceState.EXECUTING: 60.0,
    VoiceState.SPEAKING: 16.0,
    VoiceState.RECOVERING: 5.0,
    VoiceState.ERROR: 3.0,
    VoiceState.CANCELLED: 1.5,
}


class VoiceStateMachine:
    """Thread-safe deterministic state machine with generation guards & monotonic timeouts."""

    def __init__(
        self,
        on_transition: Callable[[VoiceState, VoiceState, str, str], None] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._state = VoiceState.IDLE
        self._entered_at = time.monotonic()
        self._request_id = ""
        self._session_gen = 0
        self._on_transition = on_transition
        self.transition_history: deque[dict[str, Any]] = deque(maxlen=150)

    @property
    def session_gen(self) -> int:
        with self._lock:
            return self._session_gen

    def bump_session(self) -> int:
        with self._lock:
            self._session_gen += 1
            return self._session_gen

    def is_current_session(self, gen: int) -> bool:
        with self._lock:
            return int(gen) == self._session_gen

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

    def make_event(self, event_type: str, gen: int | None = None, rid: str | None = None, **extra: Any) -> dict[str, Any]:
        """Create a structured, generation-stamped queue event payload."""
        with self._lock:
            g = self._session_gen if gen is None else int(gen)
            r = (self._request_id or "-") if rid is None else str(rid)
        evt: dict[str, Any] = {
            "type": event_type,
            "gen": g,
            "rid": r,
            "ts": time.monotonic(),
        }
        evt.update(extra)
        return evt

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


# ── Structured Logger (never crashes, scrubs credentials) ──

class StructuredLogger:
    _SECRET_KEYS = ("api_key", "apikey", "password", "token", "secret", "gemini_api_key", "x-goog-api-key")
    _SECRET_RE = re.compile(r"(?:AQ\.[A-Za-z0-9._-]{10,}|AIza[A-Za-z0-9_-]{15,}|sk-[A-Za-z0-9_-]{15,})")

    def __init__(self, runs_dir: Path) -> None:
        self.runs_dir = runs_dir
        self.text_log = runs_dir / "voice_activity.log"
        self.json_log = runs_dir / "diagnostics.jsonl"
        self._lock = threading.Lock()
        self.recent: deque[str] = deque(maxlen=160)

    def scrub(self, text: str) -> str:
        masked = self._SECRET_RE.sub("[REDACTED_KEY]", str(text))
        try:
            import nova_safety as nsafety
            masked = str(nsafety.scrub_typed_secrets(masked))
        except Exception:
            pass
        return masked

    def log(
        self,
        stage: str,
        message: str = "",
        req_id: str = "-",
        duration_ms: float | None = None,
        extra: dict[str, Any] | None = None,
    ) -> str:
        try:
            ts = time.strftime("%H:%M:%S")
            safe_msg = self.scrub(message)
            dur_part = f" ({round(duration_ms)}ms)" if duration_ms is not None else ""
            line = f"[{ts}] [{req_id}] [{stage}] {safe_msg}{dur_part}\n"
            record: dict[str, Any] = {
                "ts": ts,
                "req_id": req_id,
                "stage": stage,
                "message": safe_msg,
            }
            if duration_ms is not None:
                record["duration_ms"] = round(duration_ms, 1)
            if extra:
                record["extra"] = {
                    k: ("[REDACTED]" if k.lower() in self._SECRET_KEYS else self.scrub(str(v)) if isinstance(v, str) else v)
                    for k, v in extra.items()
                }
            with self._lock:
                self.recent.append(line.strip())
                self.runs_dir.mkdir(parents=True, exist_ok=True)
                with self.text_log.open("a", encoding="utf-8") as f:
                    f.write(line)
                with self.json_log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            return line
        except Exception:
            return ""


# ── Shared Conversation Memory (voice + text) ──

@dataclass
class ConversationTurn:
    role: str
    text: str
    commands: list[str] = field(default_factory=list)
    source: str = "voice"
    ts: float = field(default_factory=time.time)


class SQLiteMemoryStore:
    """Zero-dependency local SQLite store for structured task context & preferences."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        try:
            db_path.parent.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(str(db_path))
            try:
                con.execute(
                    "CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL, updated_at REAL NOT NULL)"
                )
                con.commit()
            finally:
                con.close()
        except Exception:
            pass

    def save_context(self, ctx: dict[str, str]) -> None:
        with self._lock:
            try:
                now = time.time()
                con = sqlite3.connect(str(self.db_path))
                try:
                    con.execute(
                        "INSERT OR REPLACE INTO kv (k, v, updated_at) VALUES (?, ?, ?)",
                        ("task_context", json.dumps(ctx, ensure_ascii=False), now),
                    )
                    con.commit()
                finally:
                    con.close()
            except Exception:
                pass

    def load_context(self, max_age_s: float = 1800.0) -> dict[str, str]:
        with self._lock:
            try:
                con = sqlite3.connect(str(self.db_path))
                try:
                    row = con.execute("SELECT v, updated_at FROM kv WHERE k='task_context'").fetchone()
                finally:
                    con.close()
                if row and (time.time() - float(row[1])) <= max_age_s:
                    data = json.loads(row[0])
                    if isinstance(data, dict):
                        return {str(k): str(v) for k, v in data.items()}
            except Exception:
                pass
        return {}

    def clear(self) -> None:
        with self._lock:
            try:
                con = sqlite3.connect(str(self.db_path))
                try:
                    con.execute("DELETE FROM kv")
                    con.commit()
                finally:
                    con.close()
            except Exception:
                pass


class ConversationMemory:
    """Short-term turns + structured task/app/browser context (independent 30-min TTL)."""

    def __init__(self, max_turns: int = 20, context_lifetime_s: float = 1800.0, store: SQLiteMemoryStore | None = None) -> None:
        self._turns: deque[ConversationTurn] = deque(maxlen=max_turns)
        self._lock = threading.Lock()
        self.context_lifetime_s = float(context_lifetime_s)
        self._store = store
        self._ctx: dict[str, str] = {
            "active_app": "",
            "active_site": "",
            "last_opened_app": "",
            "last_command": "",
            "last_search_query": "",
            "last_search_site": "",
            "last_action": "",
            "last_verified_result": "",
        }
        self._ctx_updated_at = 0.0
        self.last_plan: list[dict[str, Any]] = []
        if store is not None:
            saved = store.load_context(max_age_s=self.context_lifetime_s)
            if saved:
                for k, v in saved.items():
                    if k in self._ctx:
                        self._ctx[k] = v
                self._ctx_updated_at = time.monotonic()

    def add(self, role: str, text: str, commands: list[str] | None = None, source: str = "voice") -> None:
        clean = (text or "").strip()
        if not clean:
            return
        with self._lock:
            self._turns.append(ConversationTurn(role=role, text=clean, commands=list(commands or []), source=source))

    def update_context(self, **kwargs: str) -> None:
        snap = None
        with self._lock:
            for k, v in kwargs.items():
                if k in self._ctx and v is not None:
                    self._ctx[k] = str(v).strip().lower() if k in ("active_app", "active_site", "last_opened_app", "last_search_site") else str(v).strip()
            self._ctx_updated_at = time.monotonic()
            if self._store is not None:
                snap = dict(self._ctx)
        if snap is not None and self._store is not None:
            self._store.save_context(snap)

    def is_context_fresh(self) -> bool:
        with self._lock:
            if self._ctx_updated_at <= 0:
                return False
            return (time.monotonic() - self._ctx_updated_at) <= self.context_lifetime_s

    def get_context(self) -> dict[str, str]:
        with self._lock:
            if self._ctx_updated_at <= 0 or (time.monotonic() - self._ctx_updated_at) > self.context_lifetime_s:
                return {k: "" for k in self._ctx}
            return dict(self._ctx)

    def clear(self) -> None:
        with self._lock:
            self._turns.clear()
            for k in self._ctx:
                self._ctx[k] = ""
            self._ctx_updated_at = 0.0
            self.last_plan.clear()
        if self._store is not None:
            self._store.clear()

    def snapshot(self) -> list[ConversationTurn]:
        with self._lock:
            return list(self._turns)

    def recent_context_text(self, limit: int = 6) -> str:
        with self._lock:
            items = list(self._turns)[-limit:]
            fresh = self._ctx_updated_at > 0 and (time.monotonic() - self._ctx_updated_at) <= self.context_lifetime_s
            ctx_parts = [f"{k}={v}" for k, v in self._ctx.items() if v] if fresh else []
        lines = []
        if ctx_parts:
            lines.append("Active task context: " + ", ".join(ctx_parts))
        if not items and not lines:
            return "(no prior turns)"
        for t in items:
            cmd_info = f" [actions: {', '.join(t.commands)}]" if t.commands else ""
            lines.append(f"{t.role}: {t.text}{cmd_info}")
        return "\n".join(lines)


# ── Native Windows TTS (generation-safe, interruptible) ──

class WindowsTTS:
    """Windows System.Speech.Synthesis wrapper with session generation tracking."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._speaking = False
        self._last_finished_at = 0.0
        self._speech_gen = 0
        self._rate = 1

    @property
    def is_speaking(self) -> bool:
        with self._lock:
            return self._speaking

    def set_rate(self, rate: int) -> None:
        with self._lock:
            self._rate = max(-4, min(6, int(rate)))

    def in_echo_guard(self, guard_s: float = 0.45) -> bool:
        with self._lock:
            if self._speaking:
                return True
            return (time.monotonic() - self._last_finished_at) < guard_s

    def clear_echo_guard(self) -> None:
        """Called when user explicitly interrupts TTS by clicking Speak."""
        with self._lock:
            self._last_finished_at = 0.0

    def stop(self) -> None:
        with self._lock:
            self._speech_gen += 1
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
        session_gen: int = 0,
        on_start: Callable[[int], None] | None = None,
        on_done: Callable[[int, bool], None] | None = None,
    ) -> None:
        clean = (text or "").strip()
        if not clean or os.name != "nt":
            if on_done:
                on_done(session_gen, False)
            return
        self.stop()
        with self._lock:
            my_speech_gen = self._speech_gen
            rate = self._rate
        short = clean[:220].replace("'", " ").replace('"', " ").replace("\n", " ").replace("\r", " ")
        # Pass text via env var so spoken/AI text is NEVER interpolated as PowerShell code
        env = os.environ.copy()
        env["NOVA_TTS_TEXT"] = short
        env["NOVA_TTS_RATE"] = str(rate)
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = [int]$env:NOVA_TTS_RATE; "
            "$s.Speak($env:NOVA_TTS_TEXT); "
            "$s.Dispose()"
        )

        def worker() -> None:
            cancelled = False
            with self._lock:
                if my_speech_gen != self._speech_gen:
                    cancelled = True
                else:
                    self._speaking = True
            if cancelled:
                if on_done:
                    on_done(session_gen, True)
                return
            if on_start:
                try:
                    on_start(session_gen)
                except Exception:
                    pass
            try:
                proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                with self._lock:
                    if my_speech_gen != self._speech_gen:
                        proc.terminate()
                        cancelled = True
                    else:
                        self._proc = proc
                if not cancelled:
                    proc.wait(timeout=14)
            except Exception:
                cancelled = True
            finally:
                with self._lock:
                    if my_speech_gen != self._speech_gen:
                        cancelled = True
                    if my_speech_gen == self._speech_gen:
                        self._proc = None
                        self._speaking = False
                        self._last_finished_at = time.monotonic()
                if on_done:
                    try:
                        on_done(session_gen, cancelled)
                    except Exception:
                        pass

        threading.Thread(target=worker, daemon=True, name="nova-tts").start()


# ── Centralized Tool Registry & Validator (BUG-A9) ──

@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    risk: str           # low | medium | high
    required_arg: str = ""
    timeout_s: float = 10.0


EXECUTION_MODES: tuple[str, ...] = ("dry_run", "background", "drive", "guide")


def normalize_execution_mode(mode: str | None, *, drive_allowed: bool = True) -> str:
    m = (mode or "drive").strip().lower().replace("-", "_")
    if m not in EXECUTION_MODES:
        m = "drive"
    if m == "drive" and not drive_allowed:
        return "background"
    return m


# ── Per-App Notes (isolated instructions sent ONLY when that app is active) ──

class AppNotesStore:
    """Owner-only locked JSON store for per-app instructions (never weakens safety checks)."""

    MAX_APPS = 10
    MAX_LINES = 5
    MAX_CHARS = 200

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    @staticmethod
    def app_key(name: str) -> str:
        k = (name or "").strip().lower()
        for suf in (".app", ".exe"):
            if k.endswith(suf):
                k = k[: -len(suf)]
        return re.sub(r"\s+", " ", k).strip()

    def _read_raw(self) -> dict[str, list[str]]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        apps = data.get("apps") if isinstance(data, dict) else None
        if not isinstance(apps, dict):
            return {}
        out: dict[str, list[str]] = {}
        for k, v in apps.items():
            if len(out) >= self.MAX_APPS or not isinstance(k, str) or not isinstance(v, list):
                continue
            app_name = k.strip()[:80]
            if not self.app_key(app_name):
                continue
            lines = [" ".join(str(x).split())[:self.MAX_CHARS] for x in v if str(x or "").strip()]
            if lines:
                out[app_name] = lines[:self.MAX_LINES]
        return out

    def _write_raw(self, notes: dict[str, list[str]]) -> None:
        if not notes:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "apps": notes}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def all(self) -> dict[str, list[str]]:
        with self._lock:
            return self._read_raw()

    def add(self, app_name: str, line: str) -> tuple[bool, str]:
        app_clean = " ".join(str(app_name or "").split())[:80]
        line_clean = " ".join(str(line or "").split())[:self.MAX_CHARS]
        if not self.app_key(app_clean):
            return False, "Choose an application name first."
        if not line_clean:
            return False, "Note text cannot be empty."
        with self._lock:
            notes = self._read_raw()
            stored = next((a for a in notes if self.app_key(a) == self.app_key(app_clean)), None)
            if stored is None:
                if len(notes) >= self.MAX_APPS:
                    return False, f"Per-app notes support at most {self.MAX_APPS} apps; remove one first."
                stored = app_clean
                notes[stored] = []
            if line_clean in notes[stored]:
                return False, f"{stored} already has that note."
            if len(notes[stored]) >= self.MAX_LINES:
                return False, f"{stored} already has {self.MAX_LINES} notes."
            notes[stored].append(line_clean)
            self._write_raw(notes)
        return True, f"Added note for {stored}."

    def remove(self, app_name: str) -> bool:
        target_k = self.app_key(app_name)
        if not target_k:
            return False
        with self._lock:
            notes = self._read_raw()
            stored = next((a for a in notes if self.app_key(a) == target_k), None)
            if stored is None:
                return False
            del notes[stored]
            self._write_raw(notes)
        return True

    def clear_all(self) -> None:
        with self._lock:
            self._write_raw({})

    def for_context(self, active_title: str = "", active_exe: str = "") -> tuple[str, list[str]] | None:
        title_k = self.app_key(active_title)
        exe_k = self.app_key(active_exe)
        if not title_k and not exe_k:
            return None
        with self._lock:
            notes = self._read_raw()
        for app_name, lines in notes.items():
            ak = self.app_key(app_name)
            if not ak:
                continue
            if ak == exe_k or ak == title_k or (len(ak) >= 3 and re.search(rf"\b{re.escape(ak)}\b", title_k)):
                return app_name, list(lines)
        return None


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "scroll": ToolSpec("scroll", "Scroll active window up/down/top/bottom", "low"),
    "open_app": ToolSpec("open_app", "Launch an installed Windows application", "low", "target"),
    "activate_window": ToolSpec("activate_window", "Switch to an already open window or browser tab (never spawns duplicate)", "low", "target"),
    "focus_tab": ToolSpec("focus_tab", "Find and activate an existing browser tab or window by title", "low", "target"),
    "close_app": ToolSpec("close_app", "Close an open Windows app or browser tab", "medium", "target"),
    "open_url": ToolSpec("open_url", "Open a website URL in default browser", "low", "target"),
    "search_youtube": ToolSpec("search_youtube", "Search YouTube", "low", "query"),
    "play_youtube": ToolSpec("play_youtube", "Search YouTube and start playing a video", "low", "query", 25.0),
    "search_spotify": ToolSpec("search_spotify", "Search Spotify", "low", "query"),
    "search_google": ToolSpec("search_google", "Search Google", "low", "query"),
    "window_action": ToolSpec("window_action", "Minimize, maximize, switch, or close window", "low"),
    "tab_action": ToolSpec("tab_action", "Open, close, switch, refresh, or reopen tab", "low"),
    "type_text": ToolSpec("type_text", "Type Unicode text into active control", "medium", "text"),
    "press_key": ToolSpec("press_key", "Press a keyboard key or shortcut combination (e.g. 'win', 'win+s', 'ctrl+c', 'alt+tab', 'enter', 'escape', 'up')", "low", "keys"),
    "click_element": ToolSpec("click_element", "Find and click a button, icon, tab, link, or menu item inside the currently active application window (uses UI controls or screen vision)", "low", "target"),
    "inspect_screen": ToolSpec("inspect_screen", "Inspect the active window's visible controls and screenshot to understand what buttons, icons, tabs, or text are on screen", "low", "question"),
    "annotate_screen": ToolSpec("annotate_screen", "Draw visual guide overlays on screen (box, circle, arrow, step badge, label, card, or clear) without clicking", "low", "kind"),
    "media_action": ToolSpec("media_action", "Play/pause, mute, volume up/down", "low"),
    "system_info": ToolSpec("system_info", "Read battery, RAM, CPU, or network status", "low"),
    "shell_command": ToolSpec("shell_command", "Arbitrary shell execution (blocked)", "high", "command"),
    "speak_only": ToolSpec("speak_only", "Conversational reply without OS action", "low"),
    "vision_task": ToolSpec("vision_task", "Screen-first visual desktop task", "medium", "target", 45.0),
}

ALLOWED_TOOL_NAMES = set(TOOL_REGISTRY.keys()) - {"shell_command"}

_UNSAFE_ARG_RE = re.compile(r"[;&|`$<>]|powershell\s+-enc|cmd\s+/c|rm\s+-rf|del\s+/s|format\s+[a-z]:", re.IGNORECASE)


def classify_command_to_tool(command: str) -> tuple[str, dict[str, str]]:
    """Map a canonical command string into a structured (tool_name, args) pair."""
    raw = (command or "").strip()
    t = raw.lower().strip(" .!?")
    if re.match(r"^(?:please\s+)?(?:type|write)\s+", raw, re.IGNORECASE):
        return "type_text", {"text": re.sub(r"^(?:please\s+)?(?:type|write)\s+", "", raw, flags=re.IGNORECASE).strip()}
    if re.match(r"^(?:please\s+)?play\s+youtube\s+", raw, re.IGNORECASE):
        return "play_youtube", {"query": raw}
    if re.match(r"^(?:please\s+)?search\s+(?:on\s+)?spotify\s+", raw, re.IGNORECASE):
        return "search_spotify", {"query": raw}
    if re.match(r"^(?:please\s+)?(?:search|play|find)(?:\s+on)?\s+youtube\s+", raw, re.IGNORECASE):
        return "search_youtube", {"query": raw}
    if re.match(r"^(?:please\s+)?search(?:\s+(?:on\s+)?google)?\s+", raw, re.IGNORECASE):
        return "search_google", {"query": raw}
    if re.match(r"^(?:please\s+)?(?:focus\s+tab|switch\s+to\s+tab|go\s+to\s+open\s+tab|activate)\s+", t):
        tgt = re.sub(r"^(?:please\s+)?(?:focus\s+tab|switch\s+to\s+tab|go\s+to\s+open\s+tab|activate)\s+", "", t).strip()
        return "focus_tab", {"target": tgt}
    if re.fullmatch(r"(?:please\s+)?(?:open|show|press|hit|toggle|khole|kholo)\s+(?:the\s+)?(?:start\s+menu|windows\s+(?:key|menu)|win\s+key)|start\s+menu\s+(?:kholo|khol\s+do)", t):
        return "press_key", {"keys": "win"}
    m_pk = re.match(r"^(?:please\s+)?(?:press|hit|tap|push)\s+(?:the\s+)?(.+?)(?:\s+key|\s+button|\s+shortcut)?$", t)
    if m_pk:
        return "press_key", {"keys": m_pk.group(1).strip()}
    m_clk = re.match(r"^(?:please\s+)?(?:click|tap\s+on|select)\s+(?:on\s+)?(?:the\s+)?(.+)$", t)
    if m_clk:
        return "click_element", {"target": m_clk.group(1).strip()}
    if re.search(r"\b(?:what(?:'s| is)\s+on\s+(?:my\s+)?screen|read\s+(?:this|the)\s+screen|describe\s+(?:the\s+)?screen|inspect\s+screen)\b", t):
        return "inspect_screen", {"question": raw}
    m_open = re.match(r"^(?:please\s+)?(?:open|launch|start|go\s+to)\s+(.+)$", t)
    if m_open:
        return "open_app", {"target": m_open.group(1).strip()}
    m_close = re.match(r"^(?:please\s+)?(?:close|quit|exit|kill|shut\s+down)\s+(.+)$", t)
    if m_close:
        return "close_app", {"target": m_close.group(1).strip()}
    if re.search(r"\b(scroll|top|bottom)\b", t):
        return "scroll", {"direction": t}
    if re.search(r"\b(tab|refresh|reload|zoom)\b", t):
        return "tab_action", {"action": t}
    if re.search(r"\b(minimize|minimise|maximize|maximise|desktop|window)\b", t):
        return "window_action", {"action": t}
    if re.search(r"\b(play|pause|resume|mute|unmute|volume)\b", t):
        return "media_action", {"action": t}
    if re.search(r"\b(battery|ram|memory|cpu|network|ip\s+address|system\s+info|wifi|wi-fi)\b", t):
        return "system_info", {"action": t}
    if re.match(r"^(?:cmd|powershell|bash|sh|rm|del|format|reg\s+delete)\b", t):
        return "shell_command", {"command": raw}
    return "vision_task", {"target": raw}


def validate_tool_call(tool: str, args: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Validate tool name, arguments, and safety before execution."""
    if not isinstance(tool, str) or tool not in ALLOWED_TOOL_NAMES:
        return False, f"Blocked or unknown tool: {tool!r}"
    spec = TOOL_REGISTRY[tool]
    if args is not None and not isinstance(args, dict):
        return False, "Tool arguments must be a dictionary."
    a = args or {}
    if spec.required_arg:
        val = a.get(spec.required_arg)
        if not isinstance(val, str) or not val.strip():
            return False, f"Tool {tool!r} requires a non-empty {spec.required_arg!r} argument."
        if len(val) > 500:
            return False, f"Argument for {tool!r} exceeds maximum length (500 chars)."
    if tool == "open_app":
        tgt = str(a.get("target") or "")
        if _UNSAFE_ARG_RE.search(tgt):
            return False, f"Unsafe characters rejected in app target: {tgt!r}"
    if tool == "open_url":
        url = str(a.get("target") or "").lower()
        if not (url.startswith("https://") or url.startswith("http://")):
            return False, f"Blocked non-HTTP URL scheme: {url!r}"
    return True, "ok"


# General action-consistency matrix (prevents contradictory tool execution)
_CONTRADICTORY_TOOLS: dict[str, set[str]] = {
    "pause": {"play_youtube", "search_youtube", "search_google", "search_spotify", "open_app", "open_url"},
    "resume": {"search_youtube", "search_google", "search_spotify", "close_app"},
    "switch": {"open_app", "open_url", "close_app"},
    "activate": {"open_app", "open_url", "close_app"},
    "select": {"search_youtube", "search_google", "search_spotify"},
    "close": {"open_app", "open_url"},
    "minimize": {"close_app"},
}


def validate_action_consistency(action_verb: str, tool_name: str) -> tuple[bool, str]:
    verb = (action_verb or "").strip().lower()
    blocked = _CONTRADICTORY_TOOLS.get(verb, set())
    if tool_name in blocked:
        return False, f"Action '{verb}' contradicts selected tool '{tool_name}'."
    return True, "ok"


@dataclass
class TaskState:
    """Bounded per-task execution state (separate from long-term conversation memory)."""
    task_id: str
    original_instruction: str
    current_objective: str = ""
    current_target: str = ""
    completed_steps: list[str] = field(default_factory=list)
    retry_count: int = 0
    cancelled: bool = False
    started_at: float = field(default_factory=time.monotonic)


class ExecutionLoopGuard:
    """Prevents accidental rapid duplicate command loops & tracks no-progress retries."""

    _REPEATABLE_PREFIXES = ("scroll", "volume", "zoom", "next track", "previous track", "backspace", "enter")

    def __init__(self, dedupe_window_s: float = 4.0, max_no_progress: int = 2) -> None:
        self.dedupe_window_s = float(dedupe_window_s)
        self.max_no_progress = int(max_no_progress)
        self._recent: deque[tuple[str, float, str]] = deque(maxlen=16)
        self._no_progress_count = 0
        self._lock = threading.Lock()

    def is_duplicate_echo(self, cmd: str) -> bool:
        norm = re.sub(r"\s+", " ", (cmd or "").strip().lower())
        if not norm or norm.startswith(self._REPEATABLE_PREFIXES):
            return False
        now = time.monotonic()
        with self._lock:
            for prev_cmd, prev_ts, _ in reversed(self._recent):
                if (now - prev_ts) > self.dedupe_window_s:
                    break
                if prev_cmd == norm:
                    return True
        return False

    def record(self, cmd: str, result: str, made_progress: bool = True) -> None:
        norm = re.sub(r"\s+", " ", (cmd or "").strip().lower())
        with self._lock:
            self._recent.append((norm, time.monotonic(), (result or "")[:120]))
            self._no_progress_count = 0 if made_progress else (self._no_progress_count + 1)

    def exceeded_retries(self) -> bool:
        with self._lock:
            return self._no_progress_count >= self.max_no_progress

    def reset_retries(self) -> None:
        with self._lock:
            self._no_progress_count = 0


def validate_plan_steps(steps: list[dict[str, Any]], max_steps: int = 6) -> tuple[bool, list[dict[str, Any]], str]:
    """Validate a bounded multi-step dynamic AI plan before execution."""
    if not isinstance(steps, list) or not steps:
        return False, [], "Plan contains no executable steps."
    cleaned: list[dict[str, Any]] = []
    for raw in steps[:max_steps]:
        if not isinstance(raw, dict):
            return False, [], "Plan step must be a dictionary."
        tool = str(raw.get("tool") or "").strip()
        args = raw.get("args") if isinstance(raw.get("args"), dict) else {}
        ok, msg = validate_tool_call(tool, args)
        if not ok:
            return False, [], msg
        cleaned.append({
            "tool": tool,
            "args": args,
            "expected": str(raw.get("expected") or ""),
            "status": "pending",
        })
    return True, cleaned, "ok"
