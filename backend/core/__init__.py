"""backend.core — Paths, logging, state machine, lifecycle & supervision."""

import backend  # noqa: F401
from backend.core import logging_setup, paths
from nova_engine import (
    APP_DISPLAY_NAME,
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    StructuredLogger,
    TaskState,
    VoiceState,
    VoiceStateMachine,
)

__all__ = [
    "APP_NAME", "APP_DISPLAY_NAME", "APP_TAGLINE", "APP_VERSION",
    "VoiceState", "VoiceStateMachine", "TaskState", "StructuredLogger",
    "paths", "logging_setup",
]
