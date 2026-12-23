"""integrations.browser — Chrome/Edge MV3 Native Messaging & localhost CDP bridge."""

from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[2]
_APP_DIR = str(_ROOT / "app")
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

BROWSER_EXT_DIR = _ROOT / "browser_ext"
import nova_browser as bridge

__all__ = ["BROWSER_EXT_DIR", "bridge"]
