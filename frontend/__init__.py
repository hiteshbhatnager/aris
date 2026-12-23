"""NOVA Frontend Layer — Midnight Aurora PySide6/QML (default) + Tkinter rollback."""

from pathlib import Path
import sys

_APP_DIR = str(Path(__file__).resolve().parent.parent / "app")
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


def launch_qt() -> int:
    import nova_qt
    return int(nova_qt.main() or 0)


def launch_tk() -> None:
    import nova_app
    nova_app.main()
