"""
main.py — Centralized NOVA Application Entry Point
===================================================
Initializes paths, rotating logging, crash reporting (faulthandler), and launches
the selected frontend:
  python main.py             # Launch Midnight Aurora Qt/QML UI (default)
  python main.py --ui tk     # Launch legacy Tkinter rollback UI
  python main.py --check     # Verify imports, paths, config & packages (no UI/mic)
"""

from __future__ import annotations

import argparse
import faulthandler
import json
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
_APP_DIR = _ROOT / "app"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from backend.core.logging_setup import configure_logging
from backend.core.paths import DEFAULTS_CONFIG_PATH, ensure_runtime_dirs


def run_startup_check() -> int:
    """Verify all modular packages, paths, and default config cleanly with zero side effects."""
    import backend.automation  # noqa: F401
    import backend.core  # noqa: F401
    import backend.intelligence  # noqa: F401
    import backend.memory  # noqa: F401
    import backend.providers  # noqa: F401
    import backend.security  # noqa: F401
    import backend.system  # noqa: F401
    import backend.vision  # noqa: F401
    import backend.voice  # noqa: F401
    import integrations.browser  # noqa: F401

    cfg = json.loads(DEFAULTS_CONFIG_PATH.read_text(encoding="utf-8"))
    print(f"NOVA_CHECK=PASS version={backend.core.APP_VERSION} schema={cfg.get('schema_version')} providers={len(backend.providers.PROVIDER_SPECS)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NOVA — Intelligence in motion.")
    parser.add_argument("--ui", choices=("qt", "tk"), default="qt", help="Select frontend UI (default: qt)")
    parser.add_argument("--check", action="store_true", help="Verify imports/config without launching UI or mic")
    args = parser.parse_args(argv)

    if args.check:
        return run_startup_check()

    dirs = ensure_runtime_dirs()
    loggers = configure_logging(dirs["runtime"])
    crash_file = dirs["crashes"] / "crash.log"
    crash_fh = crash_file.open("a", encoding="utf-8")
    try:
        faulthandler.enable(file=crash_fh, all_threads=True)
        loggers["startup"].info("Launching NOVA frontend=%s python=%s", args.ui, sys.version.split()[0])
        if args.ui == "tk":
            from frontend import launch_tk
            launch_tk()
            return 0
        from frontend import launch_qt
        return launch_qt()
    finally:
        try:
            faulthandler.disable()
        except Exception:
            pass
        crash_fh.close()


if __name__ == "__main__":
    raise SystemExit(main())
