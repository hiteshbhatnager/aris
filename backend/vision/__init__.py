"""backend.vision — Adaptive desktop observation, UI Automation & change detection."""

import backend  # noqa: F401
from nova_backend import (
    build_unified_context,
    format_observation_for_ai,
    format_unified_context_for_ai,
    observe_desktop_state,
    observe_ui_elements,
    reset_uia_cache,
    shutdown_uia_worker,
)
from nova_screen import AdaptiveScreenObserver, DesktopSnapshot

__all__ = [
    "AdaptiveScreenObserver", "DesktopSnapshot",
    "observe_desktop_state", "observe_ui_elements", "reset_uia_cache",
    "shutdown_uia_worker", "build_unified_context",
    "format_observation_for_ai", "format_unified_context_for_ai",
]
