"""
paths.py — Centralized Path Management for NOVA
================================================
Uses pathlib exclusively; never depends on current working directory.
Supports spaces/Unicode paths, development mode, and future installed mode (%LOCALAPPDATA%\\NOVA).
"""

from __future__ import annotations

import os
from pathlib import Path
import sys

IS_FROZEN = bool(getattr(sys, "frozen", False))
PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) if IS_FROZEN else Path(__file__).resolve().parents[2]
APP_DIR = PROJECT_ROOT / "app"
FRONTEND_DIR = PROJECT_ROOT / "frontend"
BACKEND_DIR = PROJECT_ROOT / "backend"
INTEGRATIONS_DIR = PROJECT_ROOT / "integrations"
CONFIG_DIR = PROJECT_ROOT / "config"
ASSETS_DIR = PROJECT_ROOT / "logo"
UI_DIR = APP_DIR / "ui"
QML_DIR = UI_DIR / "qml"
ICONS_DIR = UI_DIR / "icons"
BROWSER_EXT_DIR = PROJECT_ROOT / "browser_ext"
AGENT_DIR = PROJECT_ROOT / "agent"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
TESTS_DIR = PROJECT_ROOT / "tests"

DEFAULTS_CONFIG_PATH = CONFIG_DIR / "defaults.json"
LEGACY_RUNS_DIR = PROJECT_ROOT / "runs"
FREEFALL_PYTHON = Path(r"C:\Program Files\Freefall\brain\python\python.exe")


def get_runtime_dir(installed_mode: bool = False) -> Path:
    """Resolve runtime directory (project-local runtime/ in dev, %LOCALAPPDATA%\\NOVA when frozen/installed)."""
    env_override = (os.environ.get("NOVA_RUNTIME_DIR") or "").strip()
    if env_override:
        return Path(env_override)
    if (installed_mode or IS_FROZEN) and os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            return Path(local_app) / "NOVA"
        return Path.home() / "AppData" / "Local" / "NOVA"
    if IS_FROZEN:
        return Path.home() / ".nova"
    return PROJECT_ROOT / "runtime"


IS_ISOLATED_RUNTIME = IS_FROZEN or bool((os.environ.get("NOVA_RUNTIME_DIR") or "").strip())
RUNTIME_DIR = get_runtime_dir()
LOGS_DIR = RUNTIME_DIR / "logs"
CRASH_DIR = RUNTIME_DIR / "crashes"
MEMORY_DIR = RUNTIME_DIR / "memory"
SETTINGS_DIR = RUNTIME_DIR / "settings"
CACHE_DIR = RUNTIME_DIR / "cache"
SESSIONS_DIR = RUNTIME_DIR / "sessions"
TEMP_DIR = RUNTIME_DIR / "temp"

# Existing live dev paths preserved for source-mode backwards compatibility;
# frozen/installed mode always isolates user data inside %LOCALAPPDATA%\NOVA.
if IS_ISOLATED_RUNTIME:
    PREFS_PATH = SETTINGS_DIR / "nova_prefs.json"
    PROFILES_PATH = SETTINGS_DIR / "nova_profiles.json"
    MEMORY_DB_PATH = RUNTIME_DIR / "runs" / "nova_memory.sqlite"
else:
    PREFS_PATH = APP_DIR / "nova_prefs.json"
    PROFILES_PATH = APP_DIR / "nova_profiles.json"
    MEMORY_DB_PATH = LEGACY_RUNS_DIR / "nova_memory.sqlite"


def ensure_runtime_dirs(base: Path | None = None) -> dict[str, Path]:
    """Create organized runtime subdirectories safely without touching existing user data."""
    root = base or get_runtime_dir()
    dirs = {
        "runtime": root,
        "runs": root / "runs",
        "logs": root / "logs",
        "crashes": root / "crashes",
        "memory": root / "memory",
        "settings": root / "settings",
        "cache": root / "cache",
        "sessions": root / "sessions",
        "temp": root / "temp",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs
