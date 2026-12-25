"""backend.system — Windows startup shortcut & persistent UIA worker shutdown."""

import backend  # noqa: F401
from nova_backend import is_startup_enabled, set_startup_enabled, shutdown_uia_worker

__all__ = [
    "is_startup_enabled", "set_startup_enabled", "shutdown_uia_worker",
]
