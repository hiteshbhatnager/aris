"""
nova_voice_stream.py — Modular Voice Transport Abstraction & Bounded Autonomous Execution Loop
================================================================================================
Zero extra pip dependencies.

Honest engineering:
- Clearly distinguishes free REST fallback from paid real-time streaming APIs
  (Gemini Live / OpenAI Realtime) — never fabricates streaming support.
- Provides AutonomousLoopRunner implementing:
  Understand -> Observe -> Plan -> Validate (ActionSafetyEvaluator) ->
  Check UserTakeover -> Execute -> Re-observe -> Verify -> Continue/Finish
  with zero duplicate replays on failure!
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Callable

import nova_providers as nprov
import nova_safety as nsafety
import nova_screen as nscreen


@dataclass(frozen=True)
class VoiceTransportInfo:
    mode: str             # rest_fallback | gemini_live | openai_realtime | local
    streaming: bool
    barge_in_supported: bool
    reason: str


def select_voice_transport(provider_id: str, model_id: str = "", streaming_approved: bool = False) -> VoiceTransportInfo:
    """Honest capability-based voice transport selection (free REST fallback by default)."""
    pid = (provider_id or "").strip().lower()
    if streaming_approved and pid == "gemini":
        return VoiceTransportInfo(
            "gemini_live", True, True,
            "Gemini Live API requires explicit paid streaming billing approval; adapter stub ready.",
        )
    if streaming_approved and pid == "openai":
        return VoiceTransportInfo(
            "openai_realtime", True, True,
            "OpenAI Realtime API requires explicit paid streaming billing approval; adapter stub ready.",
        )
    return VoiceTransportInfo(
        "rest_fallback", False, False,
        "Using free-tier REST transcription + Windows TTS echo-guard fallback.",
    )


@dataclass
class LoopStepRecord:
    tool: str
    args: dict[str, Any]
    status: str       # executed | blocked | approval_required | paused_takeover | failed | skipped_completed
    result: str = ""
    timestamp: float = field(default_factory=time.monotonic)


@dataclass
class LoopRunResult:
    status: str       # completed | paused_takeover | awaiting_approval | blocked | failed | cancelled
    records: list[LoopStepRecord] = field(default_factory=list)
    message: str = ""
    pending_step: dict[str, Any] | None = None


class AutonomousLoopRunner:
    """Bounded, verified autonomous step executor with safety & physical user-takeover checks."""

    def __init__(
        self,
        observer: nscreen.AdaptiveScreenObserver,
        safety: nsafety.ActionSafetyEvaluator,
        takeover: nsafety.UserTakeoverGuard,
        executor: Callable[[str, dict[str, Any]], tuple[bool, str]],
        max_steps: int = 8,
    ) -> None:
        self.observer = observer
        self.safety = safety
        self.takeover = takeover
        self.executor = executor
        self.max_steps = int(max_steps)

    def run_steps(
        self,
        steps: list[dict[str, Any]],
        completed_keys: set[str] | None = None,
        skip_approval: bool = False,
        cancel_check: Callable[[], bool] | None = None,
    ) -> LoopRunResult:
        done = set(completed_keys or set())
        records: list[LoopStepRecord] = []
        self.takeover.begin_session()

        for step in steps[: self.max_steps]:
            if cancel_check and cancel_check():
                return LoopRunResult("cancelled", records, "Cancelled before next step.")
            if self.takeover.check_user_takeover():
                return LoopRunResult("paused_takeover", records, f"Paused for user takeover: {self.takeover.reason}")

            tool = str(step.get("tool") or "").strip()
            args = step.get("args") if isinstance(step.get("args"), dict) else {}
            target_lbl = str(step.get("target_label") or "")
            step_key = f"{tool}:{sorted(args.items())}"
            if step_key in done:
                records.append(LoopStepRecord(tool, args, "skipped_completed", "Already completed — skipped."))
                continue

            # Fresh observation before safety check & execution
            snap = self.observer.observe(force=True, include_ui=False)
            decision = self.safety.evaluate(tool, args, active_window=snap.active_title, target_label=target_lbl)
            if decision.risk == "blocked":
                records.append(LoopStepRecord(tool, args, "blocked", decision.reason))
                return LoopRunResult("blocked", records, decision.reason)
            if decision.requires_confirmation and not skip_approval:
                records.append(LoopStepRecord(tool, args, "approval_required", decision.reason))
                return LoopRunResult("awaiting_approval", records, decision.reason, pending_step=step)

            # Mark automation input right before firing executor
            self.takeover.mark_automation_input()
            try:
                ok, msg = self.executor(tool, args)
            except Exception as exc:
                safe_err = nprov.scrub_text(str(exc))
                records.append(LoopStepRecord(tool, args, "failed", safe_err))
                # Never automatically replay completed earlier steps after a failure!
                return LoopRunResult("failed", records, f"Step '{tool}' failed: {safe_err}")

            # Re-observe after state-changing action to verify fresh state
            self.observer.invalidate()
            self.observer.observe(force=True, include_ui=False)
            if not ok:
                records.append(LoopStepRecord(tool, args, "failed", msg))
                return LoopRunResult("failed", records, f"Step '{tool}' did not verify: {msg}")

            done.add(step_key)
            records.append(LoopStepRecord(tool, args, "executed", msg))
            skip_approval = False

        return LoopRunResult("completed", records, f"Completed {sum(1 for r in records if r.status == 'executed')} step(s).")
