"""
nova_tray.py — Native Windows System Tray (Shell_NotifyIconW) & Instance Activation
===================================================================================
Zero external dependencies (Python stdlib + ctypes Win32 APIs only).

Features:
- Proper 64-bit ctypes prototypes (no pointer truncation on x64 Windows).
- Pinned WNDPROC lifetime (prevents GC use-after-free).
- Top-level hidden window so Windows broadcasts `TaskbarCreated` on Explorer restart.
- Automatic tray icon re-registration on Explorer restart (zero duplicates).
- Secure local single-instance activation (`signal_existing_instance()` via PostMessageW).
- Thread-safe callback handoff (caller should enqueue onto Tkinter's event queue).
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import threading
import time
from typing import Callable

TRAY_CLASS_NAME = "NOVA_Tray_MessageWindow"
TRAY_ICON_ID = 1001

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_USER = 0x0400
WM_APP = 0x8000
WM_TRAY_CALLBACK = WM_APP + 1
WM_NOVA_ACTIVATE = WM_APP + 2
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
IDI_APPLICATION = 32512

MF_STRING = 0x0000
MF_CHECKED = 0x0008
MF_GRAYED = 0x0001
MF_SEPARATOR = 0x0800
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080

# Menu command IDs
CMD_SHOW = 101
CMD_HIDE = 102
CMD_LISTEN_START = 103
CMD_LISTEN_STOP = 104
CMD_TOGGLE_WAKE = 105
CMD_SWITCH_MODE = 106
CMD_STOP_TASK = 107
CMD_SETTINGS = 108
CMD_DIAGNOSTICS = 109
CMD_EXIT = 110

STATUS_LABELS: dict[str, str] = {
    "ready": "Idle",
    "idle": "Idle",
    "standby": "Standby",
    "listening": "Listening",
    "transcribing": "Processing",
    "thinking": "Processing",
    "executing": "Executing",
    "speaking": "Speaking",
    "paused": "Paused",
    "approval": "Waiting for approval",
    "offline": "Offline",
    "error": "Error",
}


def signal_existing_instance(timeout_noop: bool = True) -> bool:
    """Ask an already-running NOVA instance to restore & activate its window."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        user32.PostMessageW.restype = wintypes.BOOL
        hwnd = user32.FindWindowW(TRAY_CLASS_NAME, None)
        if hwnd:
            user32.AllowSetForegroundWindow(0xFFFFFFFF)
            return bool(user32.PostMessageW(hwnd, WM_NOVA_ACTIVATE, 0, 0))
    except Exception:
        pass
    return False


if os.name == "nt":
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)

    class _WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", _GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    def _configure_apis() -> tuple[ctypes.WinDLL, ctypes.WinDLL, ctypes.WinDLL]:
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32

        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
        user32.RegisterClassW.restype = wintypes.ATOM
        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        user32.UnregisterClassW.restype = wintypes.BOOL

        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        user32.DefWindowProcW.restype = LRESULT
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.PostQuitMessage.restype = None

        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.TranslateMessage.restype = wintypes.BOOL
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = LRESULT

        user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        user32.RegisterWindowMessageW.restype = wintypes.UINT

        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
        user32.LoadIconW.restype = wintypes.HICON
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.DestroyIcon.restype = wintypes.BOOL

        user32.CreatePopupMenu.argtypes = []
        user32.CreatePopupMenu.restype = wintypes.HMENU
        user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user32.AppendMenuW.restype = wintypes.BOOL
        user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID]
        user32.TrackPopupMenu.restype = wintypes.BOOL
        user32.DestroyMenu.argtypes = [wintypes.HMENU]
        user32.DestroyMenu.restype = wintypes.BOOL
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetCursorPos.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL
        return user32, shell32, kernel32


class NovaSystemTray:
    """Native Windows notification-area icon with menu, status tooltip & Explorer recovery."""

    def __init__(
        self,
        icon_path: Path | None,
        on_action: Callable[[str], None],
        state_provider: Callable[[], dict[str, object]] | None = None,
    ) -> None:
        self.icon_path = icon_path
        self.on_action = on_action
        self.state_provider = state_provider
        self._thread: threading.Thread | None = None
        self._hwnd: int | None = None
        self._hicon: int | None = None
        self._owns_icon = False
        self._wndproc_ref = None
        self._taskbar_created_msg = 0
        self._icon_added = False
        self._tooltip = "NOVA — Idle"
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._stopping = False
        self._restart_recoveries = 0

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and self._hwnd)

    def start(self, wait_s: float = 2.0) -> bool:
        if os.name != "nt":
            return False
        if self.is_running():
            return True
        self._stopping = False
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="nova-tray")
        self._thread.start()
        self._ready.wait(timeout=wait_s)
        return bool(self._hwnd)

    def set_status(self, state_key: str, detail: str = "") -> None:
        label = STATUS_LABELS.get((state_key or "idle").lower(), state_key.title() if state_key else "Idle")
        tip = f"NOVA — {label}"
        if detail:
            short = " ".join(str(detail).split())
            if len(short) > 64:
                short = short[:61] + "..."
            tip = f"NOVA — {label}: {short}"
        tip = tip[:127]
        with self._lock:
            if tip == self._tooltip:
                return
            self._tooltip = tip
        self._modify_icon()

    def stop(self) -> None:
        if os.name != "nt":
            return
        self._stopping = True
        hwnd = self._hwnd
        if hwnd:
            try:
                ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1.5)
        self._hwnd = None

    def _emit(self, action: str) -> None:
        try:
            self.on_action(action)
        except Exception:
            pass

    def _make_nid(self, hwnd: int, include_icon: bool = True) -> "_NOTIFYICONDATAW":
        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = TRAY_ICON_ID
        nid.uFlags = NIF_MESSAGE | NIF_TIP | (NIF_ICON if include_icon else 0)
        nid.uCallbackMessage = WM_TRAY_CALLBACK
        if include_icon and self._hicon:
            nid.hIcon = self._hicon
        with self._lock:
            nid.szTip = self._tooltip[:127]
        return nid

    def _add_icon(self) -> bool:
        if not self._hwnd:
            return False
        try:
            nid = self._make_nid(self._hwnd, include_icon=True)
            ok = bool(ctypes.windll.shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
            self._icon_added = ok
            return ok
        except Exception:
            return False

    def _modify_icon(self) -> bool:
        if not self._hwnd or not self._icon_added:
            return False
        try:
            nid = self._make_nid(self._hwnd, include_icon=False)
            return bool(ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))
        except Exception:
            return False

    def _remove_icon(self) -> None:
        if not self._hwnd:
            return
        try:
            nid = self._make_nid(self._hwnd, include_icon=False)
            ctypes.windll.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        except Exception:
            pass
        self._icon_added = False

    def _show_context_menu(self, hwnd: int) -> None:
        user32 = ctypes.windll.user32
        state = self.state_provider() if self.state_provider else {}
        visible = bool(state.get("visible", True))
        mic_active = bool(state.get("mic_active", False))
        wake_enabled = bool(state.get("require_wake", True))
        mode = str(state.get("interaction_mode", "subtitle"))
        busy = bool(state.get("busy", False))

        menu = user32.CreatePopupMenu()
        if not menu:
            return
        try:
            user32.AppendMenuW(menu, MF_STRING, CMD_SHOW if not visible else CMD_HIDE, "Show NOVA" if not visible else "Hide to Tray")
            if not visible:
                user32.AppendMenuW(menu, MF_STRING, CMD_HIDE, "Keep Hidden")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            if mic_active:
                user32.AppendMenuW(menu, MF_STRING, CMD_LISTEN_STOP, "Stop Listening")
            else:
                user32.AppendMenuW(menu, MF_STRING, CMD_LISTEN_START, "Start Listening")
            wake_flags = MF_STRING | (MF_CHECKED if wake_enabled else 0)
            user32.AppendMenuW(menu, wake_flags, CMD_TOGGLE_WAKE, "Wake Word Detection")
            mode_label = "Switch to Voice Agent Mode" if mode == "subtitle" else "Switch to Subtitle Mode"
            user32.AppendMenuW(menu, MF_STRING, CMD_SWITCH_MODE, mode_label)
            user32.AppendMenuW(menu, MF_STRING | (0 if busy else MF_GRAYED), CMD_STOP_TASK, "Stop Current Task")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_SETTINGS, "Settings")
            user32.AppendMenuW(menu, MF_STRING, CMD_DIAGNOSTICS, "Diagnostics")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_EXIT, "Exit NOVA")

            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = int(user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, hwnd, None))
            user32.PostMessageW(hwnd, 0, 0, 0)
        finally:
            user32.DestroyMenu(menu)

        action_map = {
            CMD_SHOW: "show",
            CMD_HIDE: "hide",
            CMD_LISTEN_START: "listen_start",
            CMD_LISTEN_STOP: "listen_stop",
            CMD_TOGGLE_WAKE: "toggle_wake",
            CMD_SWITCH_MODE: "switch_mode",
            CMD_STOP_TASK: "stop_task",
            CMD_SETTINGS: "settings",
            CMD_DIAGNOSTICS: "diagnostics",
            CMD_EXIT: "exit",
        }
        if cmd in action_map:
            self._emit(action_map[cmd])

    def _run_loop(self) -> None:
        user32, _shell32, kernel32 = _configure_apis()
        hinst = kernel32.GetModuleHandleW(None)
        self._taskbar_created_msg = int(user32.RegisterWindowMessageW("TaskbarCreated"))

        # Load NOVA icon cleanly (fallback to default app icon if missing)
        if self.icon_path and self.icon_path.is_file():
            try:
                hicon = user32.LoadImageW(None, str(self.icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
                if hicon:
                    self._hicon = hicon
                    self._owns_icon = True
            except Exception:
                pass
        if not self._hicon:
            self._hicon = user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wintypes.LPVOID))
            self._owns_icon = False

        def _wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            try:
                if msg == WM_TRAY_CALLBACK:
                    evt = lparam & 0xFFFF
                    if evt in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                        self._emit("show")
                    elif evt in (WM_RBUTTONUP, WM_CONTEXTMENU):
                        self._show_context_menu(hwnd)
                    return 0
                if msg == WM_NOVA_ACTIVATE:
                    self._emit("activate")
                    return 0
                if self._taskbar_created_msg and msg == self._taskbar_created_msg:
                    # Windows Explorer restarted — re-register icon without duplicates
                    self._remove_icon()
                    self._add_icon()
                    self._restart_recoveries += 1
                    return 0
                if msg == WM_CLOSE:
                    self._remove_icon()
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    self._remove_icon()
                    user32.PostQuitMessage(0)
                    return 0
            except Exception:
                pass
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        self._wndproc_ref = WNDPROC(_wndproc)
        wc = _WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = TRAY_CLASS_NAME
        user32.RegisterClassW(ctypes.byref(wc))

        # Top-level hidden window (NOT HWND_MESSAGE) so it receives TaskbarCreated broadcasts
        hwnd = user32.CreateWindowExW(
            0, TRAY_CLASS_NAME, "NOVA Tray", 0,
            0, 0, 0, 0, None, None, hinst, None,
        )
        self._hwnd = hwnd
        if hwnd:
            self._add_icon()
        self._ready.set()

        if hwnd:
            msg = wintypes.MSG()
            while not self._stopping:
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

        self._remove_icon()
        if self._owns_icon and self._hicon:
            try:
                user32.DestroyIcon(self._hicon)
            except Exception:
                pass
        self._hicon = None
        try:
            user32.UnregisterClassW(TRAY_CLASS_NAME, hinst)
        except Exception:
            pass
        self._hwnd = None
