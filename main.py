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
import ctypes
import faulthandler
import json
import multiprocessing
import os
from pathlib import Path
import sys
import threading
import time
import traceback

_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
_APP_DIR = _ROOT / "app"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from backend.core.logging_setup import configure_logging, scrub_secrets
from backend.core.paths import DEFAULTS_CONFIG_PATH, ensure_runtime_dirs


def _show_fatal_error_dialog(title: str, body: str) -> None:
    """Display a visible native error dialog on Windows unless suppressed by headless tests."""
    if os.name == "nt" and os.environ.get("NOVA_NO_ERROR_DIALOG") != "1":
        try:
            ctypes.windll.user32.MessageBoxW(0, scrub_secrets(body), title, 0x00000010)
        except Exception:
            pass


def _report_fatal_error(
    summary: str,
    exc: BaseException | None,
    loggers: dict | None,
    dirs: dict[str, Path],
    *,
    show_dialog: bool = True,
) -> None:
    """Write a sanitized crash report to logs/startup.log + crashes/crash.log and alert the user."""
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    tb_text = ""
    if exc is not None:
        tb_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    safe_summary = scrub_secrets(summary)
    safe_tb = scrub_secrets(tb_text)
    diag_block = (
        f"\n=== NOVA FATAL STARTUP REPORT [{ts}] ===\n"
        f"Summary : {safe_summary}\n"
        f"Frozen  : {bool(getattr(sys, 'frozen', False))}\n"
        f"Python  : {sys.version.split()[0]}\n"
        f"Exe     : {sys.executable}\n"
        f"MEIPASS : {getattr(sys, '_MEIPASS', '-')}\n"
        f"Runtime : {dirs.get('runtime', '-')}\n"
        f"CWD     : {os.getcwd()}\n"
        f"{safe_tb}"
    )
    if loggers and "startup" in loggers:
        try:
            loggers["startup"].critical("%s\n%s", safe_summary, safe_tb.strip())
        except Exception:
            pass
    crash_log = dirs["crashes"] / "crash.log"
    try:
        with crash_log.open("a", encoding="utf-8") as f:
            f.write(diag_block)
    except Exception:
        pass
    startup_log = dirs["logs"] / "startup.log"
    if show_dialog:
        _show_fatal_error_dialog(
            "NOVA — Startup Error",
            f"NOVA failed to start:\n\n{safe_summary}\n\nSanitized logs:\n{startup_log}\n{crash_log}",
        )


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
    shown_fatal = [False]

    def _sys_hook(exc_type, exc_val, exc_tb) -> None:
        tb = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        shown_fatal[0] = True
        _report_fatal_error(f"{exc_type.__name__}: {exc_val}", exc_val, loggers, dirs, show_dialog=True)
        if loggers.get("startup"):
            loggers["startup"].critical("Unhandled exception: %s", scrub_secrets(tb))

    def _thread_hook(th_args: threading.ExceptHookArgs) -> None:
        tname = getattr(getattr(th_args, "thread", None), "name", "?")
        _report_fatal_error(
            f"Background thread {tname} crashed: {th_args.exc_type.__name__}: {th_args.exc_value}",
            th_args.exc_value,
            loggers,
            dirs,
            show_dialog=False,
        )

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook

    try:
        faulthandler.enable(file=crash_fh, all_threads=True)
        loggers["startup"].info(
            "Launching NOVA frontend=%s python=%s frozen=%s runtime=%s exe=%s",
            args.ui,
            sys.version.split()[0],
            bool(getattr(sys, "frozen", False)),
            dirs["runtime"],
            sys.executable,
        )
        if args.ui == "tk":
            from frontend import launch_tk
            launch_tk()
            return 0
        from frontend import launch_qt
        rc = int(launch_qt() or 0)
        if rc != 0:
            _report_fatal_error(f"NOVA exited unexpectedly with code {rc}.", None, loggers, dirs, show_dialog=True)
        return rc
    except Exception as exc:
        if not shown_fatal[0]:
            _report_fatal_error(f"{type(exc).__name__}: {exc}", exc, loggers, dirs, show_dialog=True)
        return 1
    finally:
        try:
            faulthandler.disable()
        except Exception:
            pass
        crash_fh.close()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
