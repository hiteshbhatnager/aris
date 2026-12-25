"""
nova_qt.py — NOVA Midnight Aurora Desktop Shell (PySide6 / Qt Quick / QML)
=========================================================================
Primary Qt Quick / QML frontend entry module with Win32 single-instance activation.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import os
from pathlib import Path
import re
import sys
import threading

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
_IS_FROZEN = bool(getattr(sys, "frozen", False))
_FROZEN_ROOT = Path(getattr(sys, "_MEIPASS", "")) if _IS_FROZEN else None
_UI_DIR = (_FROZEN_ROOT / "app" / "ui") if (_FROZEN_ROOT and (_FROZEN_ROOT / "app" / "ui").is_dir()) else (_APP_DIR / "ui")
_LOGO_DIR = (_FROZEN_ROOT / "logo") if (_FROZEN_ROOT and (_FROZEN_ROOT / "logo").is_dir()) else (_APP_DIR.parent / "logo")

_MUTEX_NAME = "Local\\NOVA_Qt_MidnightAurora_SingleInstance"
_ACTIVATE_EVENT_NAME = "Local\\NOVA_Qt_ActivateWindowEvent"
_SECRET_RE = re.compile(r"(?:AQ\.[A-Za-z0-9._-]{10,}|AIza[A-Za-z0-9_-]{15,}|sk-[A-Za-z0-9_-]{15,})", re.IGNORECASE)


def _scrub(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED_KEY]", str(text or ""))


def _verify_runtime_assets(log: logging.Logger) -> Path:
    """Validate critical QML & Qt platform plugin files before initializing Qt GUI."""
    main_qml = _UI_DIR / "qml" / "Main.qml"
    if not main_qml.is_file():
        raise FileNotFoundError(f"Missing NOVA UI entry file: {main_qml}")
    if _IS_FROZEN and _FROZEN_ROOT is not None:
        plugins_dir = _FROZEN_ROOT / "PySide6" / "plugins"
        qwindows = plugins_dir / "platforms" / "qwindows.dll"
        if not qwindows.is_file():
            raise FileNotFoundError(f"Missing Qt Windows platform plugin: {qwindows}")
        if plugins_dir.is_dir():
            from PySide6.QtCore import QCoreApplication
            p_str = str(plugins_dir)
            if p_str not in QCoreApplication.libraryPaths():
                QCoreApplication.addLibraryPath(p_str)
    log.info("Qt asset preflight OK ui_dir=%s logo_dir=%s", _UI_DIR, _LOGO_DIR)
    return main_qml


def _setup_win32_ipc_prototypes(k32: ctypes.WinDLL) -> None:
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateEventW.restype = wintypes.HANDLE
    k32.SetEvent.argtypes = [wintypes.HANDLE]
    k32.SetEvent.restype = wintypes.BOOL
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    k32.GetLastError.argtypes = []
    k32.GetLastError.restype = wintypes.DWORD


def _bring_window_to_front(main_win) -> None:
    if main_win is None:
        return
    try:
        from PySide6.QtGui import QWindow
        if main_win.visibility() == QWindow.Visibility.Minimized:
            main_win.showNormal()
        else:
            main_win.show()
        main_win.raise_()
        main_win.requestActivate()
    except Exception:
        main_win.show()
        main_win.raise_()
        main_win.requestActivate()


def _build_tray(app, main_win, ctrl):
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QMenu, QSystemTrayIcon

    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    ico_path = _LOGO_DIR / "nova.ico"
    icon = QIcon(str(ico_path)) if ico_path.is_file() else app.windowIcon()
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip("NOVA — Ready")

    menu = QMenu()
    act_show = menu.addAction("Show NOVA")
    act_show.triggered.connect(lambda: _bring_window_to_front(main_win))
    act_mic = menu.addAction("Toggle Listening")
    act_mic.triggered.connect(ctrl.toggleVoice)
    act_stop = menu.addAction("Stop Current Task")
    act_stop.triggered.connect(ctrl.stopAll)
    menu.addSeparator()
    act_exit = menu.addAction("Exit NOVA")
    act_exit.triggered.connect(ctrl.exitApp)

    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: _bring_window_to_front(main_win)
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
        else None
    )
    tray.show()
    return tray


def main() -> int:
    startup_log = logging.getLogger("nova.startup")
    k32 = ctypes.windll.kernel32 if os.name == "nt" else None
    _mutex = None
    _activate_evt = None

    # Fast single-instance mutex + wake-up signal BEFORE loading PySide6 DLLs (~0.01s wake-up)
    if k32 is not None and os.environ.get("NOVA_ALLOW_MULTI") != "1":
        _setup_win32_ipc_prototypes(k32)
        _mutex = k32.CreateMutexW(None, False, _MUTEX_NAME)
        if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            evt = k32.CreateEventW(None, False, False, _ACTIVATE_EVENT_NAME)
            if evt:
                k32.SetEvent(evt)
                k32.CloseHandle(evt)
            if _mutex:
                k32.CloseHandle(_mutex)
            startup_log.info("Single-instance active; signaled existing NOVA window to foreground")
            return 0
        _activate_evt = k32.CreateEventW(None, False, False, _ACTIVATE_EVENT_NAME)

    _stop_wake_listener = threading.Event()
    try:
        main_qml = _verify_runtime_assets(startup_log)
        from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Qt, QTimer, QUrl, Slot
        from PySide6.QtGui import QIcon
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtWidgets import QApplication
        from ui.controller import NovaController

        class _GlobalHotkeyFilter(QAbstractNativeEventFilter):
            HOTKEY_ID = 0x4E56
            WM_HOTKEY = 0x0312

            def __init__(self, cb) -> None:
                super().__init__()
                self._cb = cb
                self._registered = False

            def register(self) -> None:
                if os.name == "nt":
                    try:
                        self._registered = bool(ctypes.windll.user32.RegisterHotKey(None, self.HOTKEY_ID, 0x4006, 0x20))
                    except Exception:
                        self._registered = False

            def unregister(self) -> None:
                if os.name == "nt" and self._registered:
                    try:
                        ctypes.windll.user32.UnregisterHotKey(None, self.HOTKEY_ID)
                    except Exception:
                        pass
                    self._registered = False

            def nativeEventFilter(self, eventType, message):
                if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                    try:
                        msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
                        if msg.message == self.WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                            self._cb()
                            return True, 0
                    except Exception:
                        pass
                return False, 0

        QQuickStyle.setStyle("Basic")
        app = QApplication(sys.argv)
        app.setApplicationName("NOVA")
        app.setQuitOnLastWindowClosed(False)
        ico_path = _LOGO_DIR / "nova.ico"
        if ico_path.is_file():
            app.setWindowIcon(QIcon(str(ico_path)))

        ctrl = NovaController()
        hotkey_filter = _GlobalHotkeyFilter(ctrl.toggleVoice)
        hotkey_filter.register()
        app.installNativeEventFilter(hotkey_filter)
        engine = QQmlApplicationEngine()
        qml_warnings: list[str] = []

        def _on_qml_warnings(ws) -> None:
            for w in ws:
                msg = _scrub(w.toString())
                qml_warnings.append(msg)
                startup_log.warning("QML_WARN: %s", msg)
                if not _IS_FROZEN:
                    print("QML_WARN:", msg, flush=True)

        engine.warnings.connect(_on_qml_warnings)
        engine.addImportPath(str(_UI_DIR / "qml"))
        qml_url = QUrl.fromLocalFile(str(main_qml))
        engine.setInitialProperties({"ctrl": ctrl})
        engine.load(qml_url)
        if not engine.rootObjects():
            detail = "; ".join(qml_warnings) or f"QQmlApplicationEngine created 0 root objects for {main_qml}"
            raise RuntimeError(detail)

        main_win = engine.rootObjects()[0]

        # Load overlay/floating windows independently (NO transientParent to main_win) so
        # minimizing or hiding NOVA's main window on Windows NEVER hides the compact widget.
        for aux_name in (
            "FloatingWindow.qml",
            "SubtitleWindow.qml",
            "NovaCursorWindow.qml",
            "ConfirmPillWindow.qml",
            "AnnotationOverlayWindow.qml",
        ):
            aux_path = _UI_DIR / "qml" / aux_name
            if aux_path.is_file():
                engine.setInitialProperties({"ctrl": ctrl})
                engine.load(QUrl.fromLocalFile(str(aux_path)))
        for _w in app.topLevelWindows():
            if _w is not main_win and _w.transientParent() is not None:
                _w.setTransientParent(None)

        class _UiThreadBridge(QObject):
            """Ensure cross-thread signal wakes run strictly on the Qt GUI thread (prevents 0x8001010d)."""

            def __init__(self, win) -> None:
                super().__init__()
                self._win = win
                self._tray = None

            @Slot()
            def show_main(self) -> None:
                _bring_window_to_front(self._win)

            @Slot()
            def hide_main(self) -> None:
                self._win.hide()

            @Slot()
            def update_tray_tooltip(self) -> None:
                if self._tray is not None:
                    self._tray.setToolTip(f"NOVA — {ctrl.statusTitle}")

        ui_bridge = _UiThreadBridge(main_win)
        ctrl.showMainRequested.connect(ui_bridge.show_main, Qt.ConnectionType.QueuedConnection)
        ctrl.hideMainRequested.connect(ui_bridge.hide_main, Qt.ConnectionType.QueuedConnection)
        ctrl.exitRequested.connect(app.quit, Qt.ConnectionType.QueuedConnection)

        if k32 is not None and _activate_evt:
            def _wake_listener() -> None:
                while not _stop_wake_listener.is_set():
                    res = k32.WaitForSingleObject(_activate_evt, 0xFFFFFFFF)
                    if _stop_wake_listener.is_set():
                        break
                    if res == 0:
                        ctrl.showMainRequested.emit()

            threading.Thread(target=_wake_listener, daemon=True, name="nova-qt-wake").start()

        tray = None
        if os.environ.get("NOVA_NO_TRAY") != "1":
            tray = _build_tray(app, main_win, ctrl)
            if tray is not None:
                ui_bridge._tray = tray
                ctrl.stateChanged.connect(ui_bridge.update_tray_tooltip, Qt.ConnectionType.QueuedConnection)

        shot_dir = os.environ.get("NOVA_CAPTURE_SCREENSHOTS", "").strip()
        if shot_dir:
            out_dir = Path(shot_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            ctrl._floating_visible = False
            ctrl.stateChanged.emit()
            _bring_window_to_front(main_win)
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
        else:
            start_min = bool(ctrl.prefs.get("start_minimized", False))
            if start_min and tray is not None:
                main_win.hide()
            else:
                _bring_window_to_front(main_win)
            ctrl.enableGlobalKillSwitch()

        startup_log.info(
            "NOVA main window ready visible=%s tray=%s frozen=%s lib_paths=%s",
            bool(main_win.isVisible()),
            tray is not None,
            _IS_FROZEN,
            list(QCoreApplication.libraryPaths()),
        )

        def _cleanup() -> None:
            _stop_wake_listener.set()
            hotkey_filter.unregister()
            if k32 is not None and _activate_evt:
                k32.SetEvent(_activate_evt)
            if tray is not None:
                tray.hide()
            try:
                ctrl._kill_monitor.stop()
                ctrl._acting_lock.release()
                import nova_backend as _nb
                _nb.win32_release_all_modifiers()
            except Exception:
                pass
            ctrl.tts.stop()

        app.aboutToQuit.connect(_cleanup)
        return app.exec()
    finally:
        _stop_wake_listener.set()
        if k32 is not None:
            if _activate_evt:
                k32.SetEvent(_activate_evt)
                k32.CloseHandle(_activate_evt)
            if _mutex:
                k32.CloseHandle(_mutex)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as _exc:
        if os.name == "nt" and os.environ.get("NOVA_NO_ERROR_DIALOG") != "1":
            try:
                ctypes.windll.user32.MessageBoxW(0, _scrub(f"{type(_exc).__name__}: {_exc}"), "NOVA — Startup Error", 0x10)
            except Exception:
                pass
        raise SystemExit(1)
