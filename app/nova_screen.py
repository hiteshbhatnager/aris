"""
nova_screen.py — Adaptive Continuous Screen Awareness & Change Detection
=========================================================================
Zero extra pip dependencies (Python 3.14 stdlib + existing nova_backend/nova_browser/nova_safety).

Addresses Phase J of the Skydive-inspired upgrade:
- Combines active window, browser tabs/DOM, and UI Automation elements into one timestamped snapshot.
- Computes a lightweight local change fingerprint so unchanged frames are NOT resent to cloud models.
- Immediately refreshes observation after state-changing actions (invalidating stale context).
- Strictly excludes credential/password windows from observation & AI prompts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import threading
import time
from typing import Any

import nova_backend as nb
import nova_safety as nsafety


@dataclass
class DesktopSnapshot:
    timestamp: float
    active_title: str = ""
    active_hwnd: int = 0
    browser_summary: str = ""
    ui_elements: list[dict[str, Any]] = field(default_factory=list)
    fingerprint: str = ""
    changed: bool = True
    excluded_sensitive: bool = False
    injection_warning: bool = False

    def compact_summary(self) -> str:
        if self.excluded_sensitive:
            return f"Active window: [REDACTED_CREDENTIAL_WINDOW]"
        parts = [f"Active: {self.active_title[:70] or '(none)'}"]
        if self.browser_summary:
            parts.append(self.browser_summary[:180])
        if self.ui_elements:
            names = [str(e.get("name") or e.get("type") or "") for e in self.ui_elements[:8] if e.get("name") or e.get("type")]
            if names:
                parts.append("UI: " + ", ".join(names))
        if self.injection_warning:
            parts.append("[WARNING: Untrusted prompt-like text detected on screen]")
        return " | ".join(parts)


class AdaptiveScreenObserver:
    """Timestamped desktop context with local change detection & credential exclusion."""

    def __init__(
        self,
        min_interval_s: float = 0.8,
        observe_fn=None,
        ui_fn=None,
    ) -> None:
        self.min_interval_s = float(min_interval_s)
        self._observe_fn = observe_fn or (lambda: nb.observe_desktop_state(max_windows=6))
        self._ui_fn = ui_fn or (lambda hwnd: nb.observe_ui_elements(hwnd=hwnd, max_elements=15, use_cache=True))
        self._lock = threading.Lock()
        self._paused = False
        self._last_snapshot: DesktopSnapshot | None = None
        self._last_fingerprint = ""
        self._last_observed_at = 0.0

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    def invalidate(self) -> None:
        """Force the next observe() call to bypass local cache after a state-changing action."""
        with self._lock:
            self._last_observed_at = 0.0
            self._last_fingerprint = ""
        nb.reset_uia_cache()

    def observe(self, force: bool = False, include_ui: bool = True) -> DesktopSnapshot:
        now = time.monotonic()
        with self._lock:
            if self._paused and not force:
                cached = self._last_snapshot
                if cached is None:
                    return DesktopSnapshot(timestamp=now, changed=False)
                return DesktopSnapshot(
                    timestamp=cached.timestamp,
                    active_title=cached.active_title,
                    active_hwnd=cached.active_hwnd,
                    browser_summary=cached.browser_summary,
                    ui_elements=list(cached.ui_elements),
                    fingerprint=cached.fingerprint,
                    changed=False,
                    excluded_sensitive=cached.excluded_sensitive,
                    injection_warning=cached.injection_warning,
                )
            if not force and self._last_snapshot is not None and (now - self._last_observed_at) < self.min_interval_s:
                cached = self._last_snapshot
                return DesktopSnapshot(
                    timestamp=cached.timestamp,
                    active_title=cached.active_title,
                    active_hwnd=cached.active_hwnd,
                    browser_summary=cached.browser_summary,
                    ui_elements=list(cached.ui_elements),
                    fingerprint=cached.fingerprint,
                    changed=False,
                    excluded_sensitive=cached.excluded_sensitive,
                    injection_warning=cached.injection_warning,
                )

        obs = self._observe_fn() or {}
        active = obs.get("active_window") if isinstance(obs.get("active_window"), dict) else {}
        title = str(active.get("title") or obs.get("active_title") or "")
        hwnd = int(active.get("hwnd") or obs.get("active_hwnd") or 0)

        # Strict credential-window exclusion: NEVER read UI tree or summarize sensitive windows!
        if nsafety.is_credential_window(title):
            snap = DesktopSnapshot(
                timestamp=now,
                active_title="[REDACTED_CREDENTIAL_WINDOW]",
                active_hwnd=hwnd,
                fingerprint="redacted",
                changed=(self._last_fingerprint != "redacted"),
                excluded_sensitive=True,
            )
            with self._lock:
                self._last_snapshot = snap
                self._last_fingerprint = "redacted"
                self._last_observed_at = now
            return snap

        browser_sum = str(obs.get("browser_summary") or "")
        ui_elems: list[dict[str, Any]] = []
        if include_ui and hwnd:
            try:
                ui_elems = list(self._ui_fn(hwnd) or [])
            except Exception:
                ui_elems = []

        fp_payload = json.dumps({
            "t": title,
            "h": hwnd,
            "b": browser_sum[:200],
            "u": [(e.get("type"), e.get("name"), e.get("rect")) for e in ui_elems[:12]],
        }, sort_keys=True)
        fp = hashlib.sha256(fp_payload.encode("utf-8", errors="ignore")).hexdigest()[:16]
        inj = nsafety.is_prompt_injection_suspect(f"{title} {browser_sum}")

        with self._lock:
            changed = (fp != self._last_fingerprint)
            snap = DesktopSnapshot(
                timestamp=now,
                active_title=title,
                active_hwnd=hwnd,
                browser_summary=browser_sum,
                ui_elements=ui_elems,
                fingerprint=fp,
                changed=changed,
                excluded_sensitive=False,
                injection_warning=inj,
            )
            self._last_snapshot = snap
            self._last_fingerprint = fp
            self._last_observed_at = now
        return snap
