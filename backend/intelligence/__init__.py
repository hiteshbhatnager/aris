"""backend.intelligence — Reasoning, planning, tool registry & verified loop."""

import backend  # noqa: F401
from nova_backend import (
    call_gemini_function_calling,
    collapse_youtube_play_commands,
    enforce_action_semantics,
    plan_with_gemini,
    resolve_contextual_command,
    translate_typed_hindi_if_needed,
)
from nova_engine import (
    ALLOWED_TOOL_NAMES,
    TOOL_REGISTRY,
    classify_command_to_tool,
    validate_action_consistency,
    validate_plan_steps,
    validate_tool_call,
)
from nova_voice_stream import AutonomousLoopRunner, LoopRunResult, LoopStepRecord

__all__ = [
    "TOOL_REGISTRY", "ALLOWED_TOOL_NAMES",
    "classify_command_to_tool", "validate_tool_call", "validate_action_consistency",
    "validate_plan_steps", "plan_with_gemini", "call_gemini_function_calling",
    "enforce_action_semantics", "collapse_youtube_play_commands",
    "resolve_contextual_command", "translate_typed_hindi_if_needed",
    "AutonomousLoopRunner", "LoopRunResult", "LoopStepRecord",
]
