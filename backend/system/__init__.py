"""backend.system — Windows system tray, startup shortcut, instance activation & shutdown."""

import backend  # noqa: F401
from nova_backend import is_startup_enabled, set_startup_enabled, shutdown_uia_worker
from nova_tray import NovaSystemTray, signal_existing_instance

__all__ = [
    "NovaSystemTray", "signal_existing_instance",
    "is_startup_enabled", "set_startup_enabled", "shutdown_uia_worker",
]
