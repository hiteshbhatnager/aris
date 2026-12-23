"""NOVA Backend Packages (strictly UI-independent; zero Qt/Tkinter imports)."""

from pathlib import Path
import sys

_APP_DIR = str(Path(__file__).resolve().parent.parent / "app")
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)
