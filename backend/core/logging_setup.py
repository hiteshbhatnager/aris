"""
logging_setup.py — Centralized Rotating Logging & Secret Scrubbing for NOVA
============================================================================
Separates logs by component with automatic size rotation and redaction of API keys/tokens.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re

from backend.core.paths import ensure_runtime_dirs

_SECRET_RE = re.compile(
    r"(?:AQ\.[A-Za-z0-9._-]{10,}|AIza[A-Za-z0-9_-]{15,}|sk-[A-Za-z0-9_-]{15,}|Bearer\s+[A-Za-z0-9._-]{10,})",
    re.IGNORECASE,
)

LOG_CATEGORIES = (
    "startup",
    "app",
    "voice",
    "providers",
    "automation",
    "browser",
    "recovery",
    "security",
)


def scrub_secrets(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED_KEY]", str(text or ""))


class SecretScrubFilter(logging.Filter):
    """Ensures API keys, bearer tokens, and secrets are never written to log files."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = scrub_secrets(record.getMessage())
            record.args = ()
        except Exception:
            pass
        return True


def configure_logging(runtime_root: Path | None = None, level: int = logging.INFO) -> dict[str, logging.Logger]:
    """Configure rotating component loggers under runtime/logs/ (2 MB × 5 backups)."""
    dirs = ensure_runtime_dirs(runtime_root)
    log_dir = dirs["logs"]
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] [%(name)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    scrub_filter = SecretScrubFilter()

    loggers: dict[str, logging.Logger] = {}
    for cat in LOG_CATEGORIES:
        lg = logging.getLogger(f"nova.{cat}")
        lg.setLevel(level)
        lg.propagate = False
        if not lg.handlers:
            fh = RotatingFileHandler(
                log_dir / f"{cat}.log",
                maxBytes=2 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            fh.setFormatter(fmt)
            fh.addFilter(scrub_filter)
            lg.addHandler(fh)
        loggers[cat] = lg
    return loggers
