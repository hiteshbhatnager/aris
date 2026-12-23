"""
nova_qt.py — NOVA Midnight Aurora Desktop Shell (PySide6 / Qt Quick / QML)
=========================================================================
Run directly without disturbing the existing Tkinter rollback path (app/nova_app.py).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ui.controller import NovaController


def _build_tray(app: QApplication, main_win, ctrl: NovaController) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    ico_path = _APP_DIR.parent / "logo" / "nova.ico"
    icon = QIcon(str(ico_path)) if ico_path.is_file() else app.windowIcon()
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip("NOVA — Ready")

    menu = QMenu()
    act_show = menu.addAction("Show NOVA")
    act_show.triggered.connect(lambda: (main_win.show(), main_win.raise_(), main_win.requestActivate()))
    act_mic = menu.addAction("Toggle Listening")
    act_mic.triggered.connect(ctrl.toggleVoice)
    act_stop = menu.addAction("Stop Current Task")
    act_stop.triggered.connect(ctrl.stopAll)
    menu.addSeparator()
    act_exit = menu.addAction("Exit NOVA")
    act_exit.triggered.connect(ctrl.exitApp)

    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: (main_win.show(), main_win.raise_(), main_win.requestActivate())
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
        else None
    )
    tray.show()
    return tray


def main() -> int:
    # Single-instance mutex (same name as Tkinter app so duplicate launches never fight)
    if os.name == "nt" and os.environ.get("NOVA_ALLOW_MULTI") != "1":
        ctypes.windll.kernel32.CreateMutexW.restype = wintypes.HANDLE
        _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\NOVA_Qt_MidnightAurora_SingleInstance")
        if ctypes.windll.kernel32.GetLastError() == 183:
            return 0

    QQuickStyle.setStyle("Basic")
    app = QApplication(sys.argv)
    app.setApplicationName("NOVA")
    app.setQuitOnLastWindowClosed(False)
    ico_path = _APP_DIR.parent / "logo" / "nova.ico"
    if ico_path.is_file():
        app.setWindowIcon(QIcon(str(ico_path)))

    ctrl = NovaController()
    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda ws: [print("QML_WARN:", w.toString(), flush=True) for w in ws])
    engine.addImportPath(str(_APP_DIR / "ui" / "qml"))
    qml_url = QUrl.fromLocalFile(str(_APP_DIR / "ui" / "qml" / "Main.qml"))
    engine.setInitialProperties({"ctrl": ctrl})
    engine.load(qml_url)
    if not engine.rootObjects():
        return 1

    main_win = engine.rootObjects()[0]
    ctrl.showMainRequested.connect(lambda: (main_win.show(), main_win.raise_(), main_win.requestActivate()))
    ctrl.hideMainRequested.connect(main_win.hide)
    ctrl.exitRequested.connect(app.quit)

    tray = None
    if os.environ.get("NOVA_NO_TRAY") != "1":
        tray = _build_tray(app, main_win, ctrl)
        if tray is not None:
            ctrl.stateChanged.connect(lambda: tray.setToolTip(f"NOVA — {ctrl.statusTitle}"))

    # Optional screenshot capture mode for automated visual QA
    shot_dir = os.environ.get("NOVA_CAPTURE_SCREENSHOTS", "").strip()
    if shot_dir:
        out_dir = Path(shot_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        # Hide floating window during main page shots without mutating saved prefs
        ctrl._floating_visible = False
        ctrl.stateChanged.emit()
        main_win.show()
        main_win.raise_()
        main_win.requestActivate()
        pages = ["home", "activity", "memory", "models", "settings", "diagnostics"]
        idx = [0]

        def _snap_next() -> None:
            if idx[0] >= len(pages):
                ctrl.exitApp()
                return
            p = pages[idx[0]]
            main_win.setProperty("currentPage", p)
            QTimer.singleShot(320, lambda pg=p: _do_grab(pg))

        def _do_grab(pg: str) -> None:
            try:
                screen = main_win.screen() or app.primaryScreen()
                if screen is not None:
                    # Capture exact main window rect using Win32 top-level coordinates
                    pm = screen.grabWindow(
                        0,
                        int(main_win.x()),
                        int(main_win.y()),
                        int(main_win.width()),
                        int(main_win.height()),
                    )
                    if not pm.isNull():
                        pm.save(str(out_dir / f"nova_{pg}.png"))
            except Exception as exc:
                print(f"SCREENSHOT_ERR({pg}): {exc}", flush=True)
            idx[0] += 1
            QTimer.singleShot(140, _snap_next)

        QTimer.singleShot(600, _snap_next)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
