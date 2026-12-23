"""integrations.freefall — External Freefall v0.3.0 CLI visual agent integration."""

from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[2]
_APP_DIR = str(_ROOT / "app")
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from backend.core.paths import FREEFALL_PYTHON


def is_available() -> bool:
    """Return True if the external Freefall Python runtime is installed locally."""
    return FREEFALL_PYTHON.is_file()


__all__ = ["FREEFALL_PYTHON", "is_available"]
