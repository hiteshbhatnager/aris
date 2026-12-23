"""backend.automation — Mouse, keyboard, app/window/tab/media controls & loop guard."""

import backend  # noqa: F401
from nova_backend import (
    activate_window_hwnd,
    close_any_windows_app,
    control_windows_media,
    find_window_by_reference,
    focus_existing_tab_or_window,
    open_any_windows_app,
    open_youtube_and_play,
    smooth_move_mouse,
    try_fast_local_command,
    win32_hotkey,
    win32_scroll,
    win32_type_unicode,
)
from nova_engine import ExecutionLoopGuard

__all__ = [
    "try_fast_local_command", "control_windows_media", "open_youtube_and_play",
    "focus_existing_tab_or_window", "open_any_windows_app", "close_any_windows_app",
    "activate_window_hwnd", "find_window_by_reference", "smooth_move_mouse",
    "win32_scroll", "win32_hotkey", "win32_type_unicode", "ExecutionLoopGuard",
]
