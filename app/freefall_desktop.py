"""Freefall Desktop — Windows AI Screen Assistant with Wispr-style Bubble Widget.

Features:
- Always-on-top draggable Floating Bubble widget (use Freefall over ANY app).
- Hands-free voice input: direct WinMM waveIn (auto-skips muted mics) + live
  Voice Activity Detection (auto-stops after 1.4s of silence) + trailing trigger
  keywords ("scroll down, stop" -> "scroll down") + Gemini transcription.
- Global hotkey: Ctrl + Shift + Space to speak from inside any app.
- Auto-runs spoken tasks immediately (toggleable in Settings).
- Click-through on-screen pointer overlay (target rings, ripples, scroll arrows).
- Plain-English Activity Feed, safe Preview mode default, confirmed Live mode,
  and Esc x2 emergency stop.

Never reads, logs, or writes API key values to disk.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import queue
import re
import struct
import subprocess
import tempfile
import threading
import time
import tomllib
import tkinter as tk
import urllib.parse
import urllib.request
import wave
import webbrowser
from ctypes import wintypes
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

if os.name == "nt":
    import winreg
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

APP_DIR = Path(__file__).resolve().parent
APP_TITLE = "Aris"
LOGO_ICO_PATH = APP_DIR / "freefall.ico"
LOGO_PNG_PATH = APP_DIR / "freefall_logo.png"
LOGO_48_PATH = APP_DIR / "freefall_logo_48.png"
LOGO_28_PATH = APP_DIR / "freefall_logo_28.png"
FREEFALL_PYTHON = Path(r"C:\Program Files\Freefall\brain\python\python.exe")
CONFIG_PATH = Path.home() / ".config" / "freefall" / "config.toml"
WORKSPACE_DIR = APP_DIR.parent
RUNS_DIR = WORKSPACE_DIR / "runs"

DEFAULT_PROVIDER = "gemini:gemini-3.1-flash-lite"
PROVIDER_OPTIONS = [
    "gemini:gemini-3.1-flash-lite",
    "gemini:gemini-2.5-flash",
    "fake:demo",
    "openrouter:anthropic/claude-haiku-5.5",
    "openai:gpt-5-mini",
    "ollama:llava",
]

# Audio settings (tuned for snappy, Wispr-like responsiveness)
SAMPLE_RATE = 16000
CHANNELS = 1
BITS_PER_SAMPLE = 16
MAX_RECORD_SECONDS = 15
VAD_SILENCE_STOP_S = 0.80   # snappy auto-stop after 0.8s of silence once speech started
VAD_NO_SPEECH_TIMEOUT_S = 8.0
VAD_SPEECH_PEAK = 200       # threshold to detect voice activity

# Win32 instant-action constants (for <50ms local scroll/media/navigation commands)
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_HOME = 0x24
VK_END = 0x23
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_ESCAPE = 0x1B
VK_TAB = 0x09
VK_LWIN = 0x5B
VK_UP = 0x26
VK_DOWN = 0x28
VK_RETURN = 0x0D
VK_BACK = 0x08
VK_SPACE_KEY = 0x20
VK_F4 = 0x73
VK_F5 = 0x74
VK_PLUS = 0xBB
VK_MINUS = 0xBD
KEYEVENTF_UNICODE = 0x0004


def _vk(char: str) -> int:
    return ord(char.upper())


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def win32_get_cursor() -> tuple[int, int]:
    if os.name != "nt":
        return 0, 0
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def get_screen_center() -> tuple[int, int]:
    if os.name != "nt":
        return 960, 540
    u32 = ctypes.windll.user32
    return int(u32.GetSystemMetrics(0) // 2), int(u32.GetSystemMetrics(1) // 2)


def smooth_move_mouse(tx: int, ty: int, duration_s: float = 0.28) -> None:
    """Smoothly glide the real Windows mouse cursor using cubic ease-out."""
    if os.name != "nt":
        return
    sx, sy = win32_get_cursor()
    if abs(tx - sx) < 4 and abs(ty - sy) < 4:
        return
    steps = max(10, int(duration_s / 0.015))
    u32 = ctypes.windll.user32
    for i in range(1, steps + 1):
        t = i / steps
        eased = 1.0 - (1.0 - t) ** 3
        cx = int(round(sx + (tx - sx) * eased))
        cy = int(round(sy + (ty - sy) * eased))
        u32.SetCursorPos(cx, cy)
        time.sleep(duration_s / steps)


def win32_scroll(delta_notches: int) -> None:
    """Smoothly glide cursor into active area if needed and scroll incrementally."""
    if os.name != "nt":
        return
    cx, cy = win32_get_cursor()
    u32 = ctypes.windll.user32
    sw, sh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
    if cy > int(sh * 0.82) or cy < int(sh * 0.08) or cx < int(sw * 0.08) or cx > int(sw * 0.92):
        smooth_move_mouse(sw // 2, sh // 2, duration_s=0.24)
    direction = 1 if delta_notches > 0 else -1
    total = abs(int(delta_notches))
    for _ in range(total):
        u32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, direction * WHEEL_DELTA, 0)
        time.sleep(0.032)


def win32_tap_vk(vk: int) -> None:
    if os.name != "nt":
        return
    u = ctypes.windll.user32
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def win32_hotkey(*vks: int) -> None:
    if os.name != "nt":
        return
    u = ctypes.windll.user32
    for vk in vks:
        u.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        u.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def win32_type_unicode(text: str) -> None:
    """Type arbitrary Unicode text into the focused field via Win32 SendInput."""
    if os.name != "nt" or not text:
        return
    u32 = ctypes.windll.user32
    events = []
    for ch in text:
        code = ord(ch)
        if code == 10:
            down = _INPUT(type=1)
            down.u.ki = _KEYBDINPUT(VK_RETURN, 0, 0, 0, 0)
            up = _INPUT(type=1)
            up.u.ki = _KEYBDINPUT(VK_RETURN, 0, KEYEVENTF_KEYUP, 0, 0)
            events.extend([down, up])
            continue
        down = _INPUT(type=1)
        down.u.ki = _KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0)
        up = _INPUT(type=1)
        up.u.ki = _KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
        events.extend([down, up])
    arr = (_INPUT * len(events))(*events)
    u32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))


def open_url(url: str) -> None:
    webbrowser.open(url)


def open_windows_app(target: str) -> None:
    os.startfile(target)


# Cached index of installed Start Menu (.lnk) and UWP/Store apps
_APP_INDEX_LOCK = threading.Lock()
_START_MENU_APPS: dict[str, str] = {}   # name_lower -> full .lnk path
_UWP_APPS: dict[str, str] = {}          # name_lower -> AppID
_APP_INDEX_LOADED = False

PROTECTED_PROCESSES = {
    "explorer", "dwm", "csrss", "winlogon", "services", "lsass", "smss",
    "system", "idle", "svchost", "registry", "fontdrvhost", "wininit",
}

APP_PROCESS_ALIASES: dict[str, list[str]] = {
    "chrome": ["chrome"],
    "google chrome": ["chrome"],
    "edge": ["msedge"],
    "microsoft edge": ["msedge"],
    "firefox": ["firefox"],
    "brave": ["brave"],
    "vs code": ["code"],
    "vscode": ["code"],
    "code": ["code"],
    "notepad": ["notepad"],
    "calculator": ["calculatorapp", "calc"],
    "calc": ["calculatorapp", "calc"],
    "settings": ["systemsettings"],
    "paint": ["mspaint"],
    "word": ["winword"],
    "excel": ["excel"],
    "powerpoint": ["powerpnt"],
    "spotify": ["spotify"],
    "discord": ["discord"],
    "telegram": ["telegram"],
    "whatsapp": ["whatsapp"],
    "instagram": ["instagram"],
    "vlc": ["vlc"],
    "steam": ["steam"],
    "zoom": ["zoom"],
    "teams": ["ms-teams", "teams"],
    "slack": ["slack"],
    "obs": ["obs64"],
    "terminal": ["windowsterminal"],
    "cmd": ["cmd"],
    "command prompt": ["cmd"],
    "powershell": ["powershell", "pwsh"],
    "task manager": ["taskmgr"],
    "photos": ["microsoft.photos", "photos"],
    "camera": ["windowscamera"],
    "store": ["winstore.app"],
    "microsoft store": ["winstore.app"],
    "clock": ["time"],
}


def load_installed_apps_index() -> None:
    """Index all Windows Start Menu shortcuts and UWP/Microsoft Store apps."""
    global _APP_INDEX_LOADED
    if _APP_INDEX_LOADED:
        return
    sm: dict[str, str] = {}
    uwp: dict[str, str] = {}
    if os.name == "nt":
        roots = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        ]
        for root in roots:
            if root.is_dir():
                for lnk in root.rglob("*.lnk"):
                    key = lnk.stem.strip().lower()
                    if key and "uninstall" not in key:
                        sm.setdefault(key, str(lnk))
        try:
            res = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "Get-StartApps | ConvertTo-Json -Compress",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if res.stdout and res.stdout.strip():
                items = json.loads(res.stdout)
                if isinstance(items, dict):
                    items = [items]
                for item in items:
                    name = str(item.get("Name") or "").strip().lower()
                    appid = str(item.get("AppID") or "").strip()
                    if name and appid and "uninstall" not in name:
                        uwp.setdefault(name, appid)
        except Exception:
            pass
    with _APP_INDEX_LOCK:
        _START_MENU_APPS.clear()
        _START_MENU_APPS.update(sm)
        _UWP_APPS.clear()
        _UWP_APPS.update(uwp)
        _APP_INDEX_LOADED = True


def open_any_windows_app(name: str) -> str | None:
    """Open any installed Windows desktop app, Start Menu shortcut, or Store/UWP app."""
    q = name.strip().lower()
    if not q:
        return None
    if not _APP_INDEX_LOADED:
        load_installed_apps_index()

    with _APP_INDEX_LOCK:
        # 1. Exact match in Start Menu
        if q in _START_MENU_APPS:
            open_windows_app(_START_MENU_APPS[q])
            return f"Opened {name.strip().title()}."
        # 2. Exact match in UWP / Store apps
        if q in _UWP_APPS:
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{_UWP_APPS[q]}"])
            return f"Opened {name.strip().title()}."
        # 3. Partial / prefix match in Start Menu (prefer shortest matching name)
        sm_matches = sorted((k for k in _START_MENU_APPS if q in k), key=len)
        if sm_matches:
            best = sm_matches[0]
            open_windows_app(_START_MENU_APPS[best])
            return f"Opened {best.title()}."
        # 4. Partial match in UWP / Store apps
        uwp_matches = sorted((k for k in _UWP_APPS if q in k), key=len)
        if uwp_matches:
            best = uwp_matches[0]
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{_UWP_APPS[best]}"])
            return f"Opened {best.title()}."
    return None


def close_any_windows_app(name: str) -> str | None:
    """Gracefully close a Windows app by process name or window title."""
    q = name.strip().lower()
    if not q or os.name != "nt":
        return None
    candidates = APP_PROCESS_ALIASES.get(q, [re.sub(r"[^a-z0-9._-]", "", q)])
    candidates = [c for c in candidates if c and c not in PROTECTED_PROCESSES]
    if not candidates:
        return f"Skipped closing protected system app: {name}."

    my_pid = os.getpid()
    ps_cand = ",".join(f"'{c}'" for c in candidates)
    q_safe = q.replace("'", "''")
    script = (
        f"$cands = @({ps_cand}); $q = '{q_safe}'; $closed = @(); "
        f"$procs = Get-Process | Where-Object {{ "
        f"$_.Id -ne {my_pid} -and $_.ProcessName.ToLower() -notin @('explorer','dwm','csrss','winlogon','services','lsass','smss','svchost') -and ("
        f"($cands -contains $_.ProcessName.ToLower()) -or "
        f"($_.MainWindowHandle -ne 0 -and $_.MainWindowTitle.ToLower().Contains($q))"
        f") }}; "
        f"foreach ($p in $procs) {{ "
        f"if ($p.MainWindowHandle -ne 0) {{ if ($p.CloseMainWindow()) {{ $closed += $p.ProcessName }} }} "
        f"}}; "
        f"if ($closed.Count -eq 0 -and $procs.Count -gt 0) {{ "
        f"foreach ($p in $procs) {{ if ($cands -contains $p.ProcessName.ToLower()) {{ Stop-Process -Id $p.Id -ErrorAction SilentlyContinue; $closed += $p.ProcessName }} }} "
        f"}}; "
        f"($closed | Select-Object -Unique) -join ','"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = (res.stdout or "").strip()
        if out:
            return f"Closed {name.strip().title()}."
        return f"{name.strip().title()} doesn't look open."
    except Exception:
        return None


KNOWN_SITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "instagram": "https://www.instagram.com",
    "whatsapp": "https://web.whatsapp.com",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
    "reddit": "https://www.reddit.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "linkedin": "https://www.linkedin.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "discord": "https://discord.com/app",
    "amazon": "https://www.amazon.com",
    "wikipedia": "https://www.wikipedia.org",
}

KNOWN_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "files": "explorer.exe",
    "settings": "ms-settings:",
    "sound settings": "ms-settings:sound",
    "task manager": "taskmgr.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "terminal": "wt.exe",
    "powershell": "powershell.exe",
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "snipping tool": "ms-screenclip:",
    "vs code": "code",
    "vscode": "code",
    "code": "code",
}


def try_fast_local_command(task: str) -> str | None:
    """Execute common Windows/browser/typing commands in <50ms without a 3s vision round-trip."""
    raw = task.strip()
    t = raw.lower().strip(" .!?")

    # ── Typing / writing ──
    m_type = re.match(r"^(?:please\s+)?(?:type|write)\s+(.+)$", raw, re.IGNORECASE)
    if m_type:
        content = m_type.group(1).strip()
        # Strip wrapping quotes if spoken/typed like: type "hello world"
        if len(content) >= 2 and content[0] == content[-1] and content[0] in ('"', "'"):
            content = content[1:-1]
        if content:
            win32_type_unicode(content)
            preview = content if len(content) <= 45 else content[:42] + "…"
            return f'Typed: "{preview}"'

    # ── Search YouTube / Google ──
    m_yt = re.match(r"^(?:please\s+)?(?:search|play|find)(?:\s+on)?\s+youtube\s+(?:for\s+)?(.+)$", raw, re.IGNORECASE)
    if m_yt:
        q = m_yt.group(1).strip()
        open_url(f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}")
        return f'Searched YouTube for "{q}".'
    m_g = re.match(r"^(?:please\s+)?search(?:\s+(?:on\s+)?google)?\s+(?:for\s+)?(.+)$", raw, re.IGNORECASE)
    if m_g:
        q = m_g.group(1).strip()
        open_url(f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}")
        return f'Searched Google for "{q}".'

    # ── Open websites & ANY installed Windows app ──
    m_open = re.match(r"^(?:please\s+)?(?:open|launch|start|go\s+to)\s+(.+)$", t)
    if m_open:
        target = m_open.group(1).strip()
        target = re.sub(r"^(?:the|my)\s+", "", target)
        target = re.sub(r"\s+(?:app|application|program|website|site|page)$", "", target)
        if target in KNOWN_APPS:
            open_windows_app(KNOWN_APPS[target])
            return f"Opened {target.title()}."
        if target in KNOWN_SITES:
            open_url(KNOWN_SITES[target])
            return f"Opened {target.title()}."
        any_app_res = open_any_windows_app(target)
        if any_app_res is not None:
            return any_app_res
        if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?", target):
            open_url(f"https://{target}")
            return f"Opened {target}."

    # ── Close ANY Windows app by name ──
    m_close_app = re.match(r"^(?:please\s+)?(?:close|quit|exit|kill|shut\s+down)\s+(.+)$", t)
    if m_close_app:
        target = m_close_app.group(1).strip()
        target = re.sub(r"^(?:the|my|this|current)\s+", "", target)
        target = re.sub(r"\s+(?:app|application|program)$", "", target)
        if target not in ("tab", "window", "app", "screen", "browser"):
            res = close_any_windows_app(target)
            if res is not None:
                return res

    # ── Window & tab management (with visible smooth mouse glide cue) ──
    if re.fullmatch(r"(?:please\s+)?(?:minimize|minimise)(?:\s+(?:my|this|the|current))?(?:\s+(?:tab|window|app|screen|browser))?", t):
        sw, _sh = get_screen_center()
        smooth_move_mouse(int(sw * 1.72), 20, duration_s=0.26)
        win32_hotkey(VK_LWIN, VK_DOWN)
        return "Minimized active window."
    if re.fullmatch(r"(?:please\s+)?(?:minimize|minimise)\s+all|show\s+(?:the\s+)?desktop", t):
        sw, sh = get_screen_center()
        smooth_move_mouse(sw * 2 - 6, sh * 2 - 6, duration_s=0.26)
        win32_hotkey(VK_LWIN, _vk("D"))
        return "Toggled desktop view."
    if re.fullmatch(r"(?:please\s+)?(?:maximize|maximise|full\s*screen)(?:\s+(?:my|this|the|current))?(?:\s+(?:tab|window|app|browser))?", t):
        sw, _sh = get_screen_center()
        smooth_move_mouse(int(sw * 1.82), 20, duration_s=0.26)
        win32_hotkey(VK_LWIN, VK_UP)
        return "Maximized active window."
    if re.fullmatch(r"(?:please\s+)?close(?:\s+(?:my|this|the|current))?\s+tab", t):
        win32_hotkey(VK_CONTROL, _vk("W"))
        return "Closed current tab."
    if re.fullmatch(r"(?:please\s+)?(?:reopen|restore|undo\s+close)(?:\s+(?:the|last|closed))?\s+tab", t):
        win32_hotkey(VK_CONTROL, VK_SHIFT, _vk("T"))
        return "Reopened last closed tab."
    if re.fullmatch(r"(?:please\s+)?(?:open\s+)?(?:a\s+)?new\s+tab", t):
        win32_hotkey(VK_CONTROL, _vk("T"))
        return "Opened a new tab."
    if re.fullmatch(r"(?:please\s+)?close(?:\s+(?:my|this|the|current))?\s+(?:window|app)", t):
        # Never accidentally close Freefall itself! Minimize to bubble instead.
        if os.name == "nt":
            try:
                fg = ctypes.windll.user32.GetForegroundWindow()
                fg_pid = wintypes.DWORD(0)
                ctypes.windll.user32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid))
                if int(fg_pid.value) == os.getpid():
                    return "Kept Aris running (use Stop or X to exit)."
            except Exception:
                pass
        sw, _sh = get_screen_center()
        smooth_move_mouse(int(sw * 1.94), 20, duration_s=0.26)
        win32_hotkey(VK_MENU, VK_F4)
        return "Closed active window."
    if re.fullmatch(r"(?:please\s+)?(?:switch|next)\s+tab", t):
        win32_hotkey(VK_CONTROL, VK_TAB)
        return "Switched to next tab."
    if re.fullmatch(r"(?:please\s+)?(?:previous|prev|last)\s+tab", t):
        win32_hotkey(VK_CONTROL, VK_SHIFT, VK_TAB)
        return "Switched to previous tab."
    m_tab_num = re.fullmatch(r"(?:please\s+)?(?:switch|go)\s+to\s+tab\s+([1-9])", t)
    if m_tab_num:
        win32_hotkey(VK_CONTROL, ord(m_tab_num.group(1)))
        return f"Switched to tab {m_tab_num.group(1)}."
    if re.fullmatch(r"(?:please\s+)?(?:switch|next)\s+(?:window|app)", t):
        win32_hotkey(VK_MENU, VK_TAB)
        return "Switched window."
    if re.fullmatch(r"(?:please\s+)?(?:refresh|reload)(?:\s+(?:the\s+)?(?:page|tab))?", t):
        win32_hotkey(VK_CONTROL, _vk("R"))
        return "Refreshed page."
    if re.fullmatch(r"(?:please\s+)?zoom\s+in", t):
        win32_hotkey(VK_CONTROL, VK_PLUS)
        return "Zoomed in."
    if re.fullmatch(r"(?:please\s+)?zoom\s+out", t):
        win32_hotkey(VK_CONTROL, VK_MINUS)
        return "Zoomed out."
    if re.fullmatch(r"(?:please\s+)?reset\s+zoom", t):
        win32_hotkey(VK_CONTROL, ord("0"))
        return "Reset zoom."

    # ── Scrolling & navigation ──
    if re.fullmatch(r"(?:please\s+)?scroll\s+(?:way\s+|a\s+lot\s+)?down(?:\s+(?:the\s+)?page|\s+slightly|\s+a\s+bit|\s+more)?", t):
        notches = -10 if ("way" in t or "lot" in t) else (-3 if ("slightly" in t or "bit" in t) else -6)
        win32_scroll(notches)
        return "Scrolled down immediately."
    if re.fullmatch(r"(?:please\s+)?scroll\s+(?:way\s+|a\s+lot\s+)?up(?:\s+(?:the\s+)?page|\s+slightly|\s+a\s+bit|\s+more)?", t):
        notches = 10 if ("way" in t or "lot" in t) else (3 if ("slightly" in t or "bit" in t) else 6)
        win32_scroll(notches)
        return "Scrolled up immediately."
    if re.fullmatch(r"(?:scroll|go)\s+(?:to\s+)?(?:the\s+)?top", t):
        win32_hotkey(VK_CONTROL, VK_HOME)
        return "Jumped to the top."
    if re.fullmatch(r"(?:scroll|go)\s+(?:to\s+)?(?:the\s+)?bottom", t):
        win32_hotkey(VK_CONTROL, VK_END)
        return "Jumped to the bottom."
    if re.fullmatch(r"(?:go\s+)?back", t):
        win32_hotkey(VK_MENU, VK_LEFT)
        return "Navigated back."
    if re.fullmatch(r"(?:go\s+)?forward", t):
        win32_hotkey(VK_MENU, VK_RIGHT)
        return "Navigated forward."

    # ── Editing shortcuts ──
    if re.fullmatch(r"(?:please\s+)?copy(?:\s+that|\s+this)?", t):
        win32_hotkey(VK_CONTROL, _vk("C"))
        return "Copied."
    if re.fullmatch(r"(?:please\s+)?paste(?:\s+it|\s+that)?", t):
        win32_hotkey(VK_CONTROL, _vk("V"))
        return "Pasted."
    if re.fullmatch(r"(?:please\s+)?cut(?:\s+that|\s+this)?", t):
        win32_hotkey(VK_CONTROL, _vk("X"))
        return "Cut."
    if re.fullmatch(r"(?:please\s+)?undo", t):
        win32_hotkey(VK_CONTROL, _vk("Z"))
        return "Undid last action."
    if re.fullmatch(r"(?:please\s+)?redo", t):
        win32_hotkey(VK_CONTROL, _vk("Y"))
        return "Redid last action."
    if re.fullmatch(r"(?:please\s+)?select\s+all", t):
        win32_hotkey(VK_CONTROL, _vk("A"))
        return "Selected all."
    if re.fullmatch(r"(?:please\s+)?save(?:\s+(?:this|the\s+file))?", t):
        win32_hotkey(VK_CONTROL, _vk("S"))
        return "Saved."
    if re.fullmatch(r"(?:press\s+)?enter", t):
        win32_tap_vk(VK_RETURN)
        return "Pressed Enter."
    if re.fullmatch(r"(?:press\s+)?backspace", t):
        win32_tap_vk(VK_BACK)
        return "Pressed Backspace."
    if re.fullmatch(r"(?:press\s+)?escape", t):
        win32_tap_vk(VK_ESCAPE)
        return "Pressed Escape."

    # ── Media & volume ──
    if re.fullmatch(r"(?:play|pause|resume)(?:\s+music|\s+video)?", t):
        win32_tap_vk(VK_MEDIA_PLAY_PAUSE)
        return "Toggled play/pause."
    if re.fullmatch(r"(?:mute|unmute)(?:\s+audio|\s+sound|\s+volume)?", t):
        win32_tap_vk(VK_VOLUME_MUTE)
        return "Toggled mute."
    if re.fullmatch(r"(?:turn\s+)?volume\s+up", t):
        for _ in range(3):
            win32_tap_vk(VK_VOLUME_UP)
        return "Turned volume up."
    if re.fullmatch(r"(?:turn\s+)?volume\s+down", t):
        for _ in range(3):
            win32_tap_vk(VK_VOLUME_DOWN)
        return "Turned volume down."

    return None

WAKE_WORD_RE = re.compile(
    r"^\s*(?:hey|hi|ok|okay|hello|yo|arey|sun|suno)?[\s,.:!?-]*"
    r"(?:aris|aries|aeris|arris|iris|एरिस|अरिस|आर्यस|ऐरिस)"
    r"[\s,.:!?-]*(.*)$",
    re.IGNORECASE,
)


def extract_after_wake_word(text: str) -> tuple[bool, str]:
    """Return (wake_heard, remaining_command) if 'Aris' was spoken."""
    m = WAKE_WORD_RE.match(text.strip())
    if m:
        return True, m.group(1).strip(" ,;:.!?")
    low = text.lower()
    for token in ("aris", "aries", "aeris", "arris", "एरिस", "अरिस", "ऐरिस"):
        if token in low:
            cleaned = re.sub(re.escape(token), "", text, flags=re.IGNORECASE).strip(" ,;:.!?")
            return True, cleaned
    return False, ""


# Trigger keywords stripped from the end of spoken commands
TRIGGER_KEYWORD_RE = re.compile(
    r"[\s,;:.!?]*(?:stop|go|execute|run it|do it|send it|over|now please)[\s.!?,]*$",
    re.IGNORECASE,
)

# Minimal classic dark slate palette
BG = "#121418"
SURFACE = "#181b21"
SURFACE_2 = "#1f232b"
BORDER = "#2b303a"
TEXT = "#eceff4"
MUTED = "#8b93a3"
BLUE = "#4f8cff"
BLUE_DARK = "#3a76eb"
TEAL = "#2ea89b"
TEAL_DARK = "#248f84"
GREEN = "#34c77b"
GREEN_BG = "#17251e"
AMBER = "#e5a445"
AMBER_BG = "#262016"
RED = "#e05a5a"
LOG_BG = "#0e1014"
TRANSPARENT_KEY = "#010203"

# Win32 constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
HOTKEY_ID = 0xF1E1

# Output regexes
RE_DISPLAY_RES = re.compile(r"display\s+\d+\s+(\d+)x(\d+)\s+px")
RE_FRAME_RES = re.compile(r"frame\s+#\d+.*?(\d+)x(\d+),\s+\d+\s+KB")
RE_CMD = re.compile(r"cmd\s+\d+\.\d+\s+(\w+)\s*(.*)")
RE_SAY = re.compile(r'^"(.*)"$')
RE_XY = re.compile(r"^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
RE_SCROLL = re.compile(r"^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
RE_RESULT = re.compile(r"result:\s+(.+)")
RE_INTERRUPTED = re.compile(r"interrupted:\s+(.+)")

PS_MIC_STATUS = r"""
$code = @'
using System;
using System.Runtime.InteropServices;
public class FFMicInfo {
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] private class MMDeviceEnumerator {}
    [Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceEnumerator {
        int EnumAudioEndpoints(int dataFlow, int dwStateMask, out IMMDeviceCollection ppDevices);
        int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppEndpoint);
    }
    [Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceCollection { int GetCount(out uint pcDevices); int Item(uint nDevice, out IMMDevice ppDevice); }
    [Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDevice {
        int Activate(ref Guid iid, int dwClsCtx, IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
        int OpenPropertyStore(int stgmAccess, out IPropertyStore ppProperties);
        int GetId([MarshalAs(UnmanagedType.LPWStr)] out string ppstrId);
    }
    [Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IPropertyStore { int GetCount(out uint cProps); int GetAt(uint iProp, out PROPERTYKEY pkey); int GetValue(ref PROPERTYKEY key, out PROPVARIANT pv); }
    [StructLayout(LayoutKind.Sequential)] private struct PROPERTYKEY { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Explicit)] private struct PROPVARIANT { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr pwszVal; }
    [Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioEndpointVolume {
        int A(IntPtr p); int B(IntPtr p); int C(out uint c);
        int D(float f, ref Guid g); int E(float f, ref Guid g); int F(out float f); int G(out float f);
        int H(uint n, float f, ref Guid g); int I(uint n, float f, ref Guid g); int J(uint n, out float f); int K(uint n, out float f);
        int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, ref Guid g);
        int GetMute([MarshalAs(UnmanagedType.Bool)] out bool pbMute);
    }
    public static void Print() {
        var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        IMMDeviceCollection col;
        en.EnumAudioEndpoints(1, 1, out col);
        uint count; col.GetCount(out count);
        Guid IID_VOL = typeof(IAudioEndpointVolume).GUID;
        var PKEY = new PROPERTYKEY { fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), pid = 14 };
        for (uint i = 0; i < count; i++) {
            IMMDevice dev; col.Item(i, out dev);
            IPropertyStore ps; dev.OpenPropertyStore(0, out ps);
            PROPVARIANT pv; ps.GetValue(ref PKEY, out pv);
            string name = pv.pwszVal != IntPtr.Zero ? Marshal.PtrToStringUni(pv.pwszVal) : "";
            object o; dev.Activate(ref IID_VOL, 23, IntPtr.Zero, out o);
            bool muted; ((IAudioEndpointVolume)o).GetMute(out muted);
            Console.WriteLine((muted ? "MUTED|" : "LIVE|") + name);
        }
    }
}
'@
Add-Type -TypeDefinition $code
[FFMicInfo]::Print()
"""


class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.DWORD),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
    ]


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


def strip_trigger_keyword(text: str) -> str:
    """Turn 'scroll down, stop.' -> 'scroll down' (keeps non-empty text)."""
    cleaned = text.strip()
    stripped = TRIGGER_KEYWORD_RE.sub("", cleaned).strip(" ,;:.!?")
    return stripped if stripped else cleaned.strip(" ,;:.!?")


def list_wavein_devices() -> list[tuple[int, str]]:
    if os.name != "nt":
        return []
    winmm = ctypes.windll.winmm
    out: list[tuple[int, str]] = []
    for i in range(int(winmm.waveInGetNumDevs())):
        caps = WAVEINCAPSW()
        if winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            out.append((i, caps.szPname.strip()))
    return out


def get_muted_mic_prefixes() -> set[str]:
    muted: set[str] = set()
    if os.name != "nt":
        return muted
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", PS_MIC_STATUS],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        for line in (res.stdout or "").splitlines():
            if line.startswith("MUTED|"):
                muted.add(line.split("|", 1)[1].strip().lower()[:18])
    except Exception:
        pass
    return muted


def choose_best_mic(devices: list[tuple[int, str]], muted_prefixes: set[str]) -> int:
    if not devices:
        return 0
    unmuted = [
        (i, n) for i, n in devices if not any(n.lower().startswith(p) for p in muted_prefixes if p)
    ]
    pool = unmuted or devices
    for i, n in pool:
        if "microphone array" in n.lower() or "intel" in n.lower():
            return i
    return pool[0][0]


class WaveInRecorder:
    """Streaming WinMM waveIn PCM16 recorder with live chunk peak inspection."""

    def __init__(self, device_id: int, max_seconds: int = MAX_RECORD_SECONDS) -> None:
        self.device_id = device_id
        self.max_seconds = max_seconds
        self.hwi = wintypes.HANDLE()
        self.buf: ctypes.Array[ctypes.c_char] | None = None
        self.hdr: WAVEHDR | None = None
        self.active = False
        self._last_read_byte = 0

    def start(self) -> int:
        winmm = ctypes.windll.winmm
        block_align = CHANNELS * (BITS_PER_SAMPLE // 8)
        fmt = WAVEFORMATEX(
            1, CHANNELS, SAMPLE_RATE, SAMPLE_RATE * block_align, block_align, BITS_PER_SAMPLE, 0
        )
        rc = int(winmm.waveInOpen(ctypes.byref(self.hwi), self.device_id, ctypes.byref(fmt), 0, 0, 0))
        if rc != 0:
            return rc
        buf_len = SAMPLE_RATE * block_align * self.max_seconds
        self.buf = ctypes.create_string_buffer(buf_len)
        self.hdr = WAVEHDR()
        self.hdr.lpData = ctypes.addressof(self.buf)
        self.hdr.dwBufferLength = buf_len
        self._last_read_byte = 0
        winmm.waveInPrepareHeader(self.hwi, ctypes.byref(self.hdr), ctypes.sizeof(self.hdr))
        winmm.waveInAddBuffer(self.hwi, ctypes.byref(self.hdr), ctypes.sizeof(self.hdr))
        rc = int(winmm.waveInStart(self.hwi))
        if rc != 0:
            self.abort()
            return rc
        self.active = True
        return 0

    def poll_recent_peak(self) -> int:
        """Read newly captured PCM16 bytes since last poll without stopping."""
        if not self.active or self.buf is None or self.hdr is None:
            return 0
        recorded = int(self.hdr.dwBytesRecorded)
        start = self._last_read_byte
        if recorded - start < 2:
            return 0
        end = start + ((recorded - start) // 2) * 2
        self._last_read_byte = end
        raw = self.buf.raw[start:end]
        samples = struct.unpack(f"<{len(raw) // 2}h", raw)
        return max((abs(s) for s in samples), default=0)

    def stop_and_save(self, wav_path: Path) -> int:
        if not self.active or self.buf is None or self.hdr is None:
            return 0
        winmm = ctypes.windll.winmm
        winmm.waveInStop(self.hwi)
        winmm.waveInReset(self.hwi)
        recorded = int(self.hdr.dwBytesRecorded)
        raw = self.buf.raw[:recorded]
        winmm.waveInUnprepareHeader(self.hwi, ctypes.byref(self.hdr), ctypes.sizeof(self.hdr))
        winmm.waveInClose(self.hwi)
        self.active = False
        if recorded >= 2:
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(CHANNELS)
                wf.setsampwidth(BITS_PER_SAMPLE // 8)
                wf.setframerate(SAMPLE_RATE)
                wf.writeframes(raw[: (recorded // 2) * 2])
        return recorded

    def abort(self) -> None:
        if not self.active:
            return
        winmm = ctypes.windll.winmm
        try:
            winmm.waveInStop(self.hwi)
            winmm.waveInReset(self.hwi)
            if self.hdr is not None:
                winmm.waveInUnprepareHeader(self.hwi, ctypes.byref(self.hdr), ctypes.sizeof(self.hdr))
            winmm.waveInClose(self.hwi)
        except Exception:
            pass
        self.active = False


def measure_wav_peak(wav_path: Path) -> tuple[int, float]:
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    if len(raw) < 2:
        return 0, 0.0
    samples = struct.unpack(f"<{len(raw) // 2}h", raw[: (len(raw) // 2) * 2])
    if not samples:
        return 0, 0.0
    max_amp = max(abs(s) for s in samples)
    rms = (sum(s * s for s in samples) / len(samples)) ** 0.5
    return max_amp, round(rms, 1)


def transcribe_wav_with_gemini(wav_path: Path, api_key: str) -> tuple[str, list[str]]:
    """Single fast Gemini call: understands English, Hindi & Hinglish audio.

    Returns (heard_text, list_of_canonical_commands).
    """
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    # Simple 2x decimation (16kHz -> 8kHz) cuts upload size in half for faster STT
    if len(raw) >= 4:
        samples = struct.unpack(f"<{len(raw) // 2}h", raw[: (len(raw) // 2) * 2])
        down = samples[::2]
        buf_path = wav_path.with_suffix(".8k.wav")
        with wave.open(str(buf_path), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(SAMPLE_RATE // 2)
            out.writeframes(struct.pack(f"<{len(down)}h", *down))
        audio_bytes = buf_path.read_bytes()
        buf_path.unlink(missing_ok=True)
    else:
        audio_bytes = wav_path.read_bytes()

    audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
    prompt = (
        "Listen to the user's voice (may be English, Hindi, or Hinglish/mixed). "
        "IMPORTANT: Always keep the wake word 'Aris' verbatim in 'heard' if the user says it (even if slightly accented or preceded by hey/ok). "
        "Return ONLY valid JSON with keys: "
        '{"heard": "<exact words heard>", "commands": ["<english command>", ...]}. '
        "If no intelligible speech, return {\"heard\":\"\",\"commands\":[]}. "
        "Strip trailing trigger words like stop/go/run it/do it/over/ruko/chalao. "
        "Map Hindi/Hinglish/casual intents into 1 or more crisp canonical commands using these exact forms whenever applicable: "
        "scroll down | scroll up | scroll to top | scroll to bottom | "
        "minimize window | maximize window | show desktop | "
        "close tab | new tab | reopen tab | switch tab | previous tab | go to tab <1-9> | "
        "close window | switch window | refresh | zoom in | zoom out | reset zoom | "
        "go back | go forward | copy | paste | cut | undo | redo | select all | save | "
        "enter | backspace | escape | play | pause | mute | volume up | volume down | "
        "open <app or site> (e.g. open chrome, open youtube, open notepad, open settings, open instagram, open whatsapp, open gmail, open github, open chatgpt, open spotify, open vs code, open calculator, open explorer) | "
        "search youtube for <query> | search google for <query> | "
        "type <exact text to write>. "
        "Examples: "
        "'minimize kar do app ko aur doosra app kholo' -> {\"heard\":\"minimize kar do app ko aur doosra app kholo\",\"commands\":[\"minimize window\",\"switch window\"]}. "
        "'Chrome kholo' -> {\"heard\":\"Chrome kholo\",\"commands\":[\"open chrome\"]}. "
        "'Chrome ko band karo' -> {\"heard\":\"Chrome ko band karo\",\"commands\":[\"close window\"]}. "
        "'neeche scroll karo' -> {\"heard\":\"neeche scroll karo\",\"commands\":[\"scroll down\"]}. "
        "'YouTube kholo aur lo-fi search karo' -> {\"heard\":\"YouTube kholo aur lo-fi search karo\",\"commands\":[\"search youtube for lo-fi\"]}. "
        "'hello dosto likho' -> {\"heard\":\"hello dosto likho\",\"commands\":[\"type hello dosto\"]}. "
        "For screen questions or complex visual tasks (like 'meri screen pe kya hai' or clicking a specific button), put a clear English instruction in commands."
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "audio/wav", "data": audio_b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 120,
            "responseMimeType": "application/json",
        },
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    raw_text = " ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    return parse_voice_intent_json(raw_text)


def parse_voice_intent_json(raw_text: str) -> tuple[str, list[str]]:
    """Parse Gemini's JSON response safely with plain-text fallback."""
    s = raw_text.strip()
    if not s or s == "__EMPTY__":
        return "", []
    # Strip optional markdown code fences
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.IGNORECASE).strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            heard = str(obj.get("heard") or "").strip()
            cmds_raw = obj.get("commands") or []
            if isinstance(cmds_raw, str):
                cmds_raw = [cmds_raw]
            cmds = [strip_trigger_keyword(str(c)) for c in cmds_raw if str(c).strip()]
            return heard, cmds
    except Exception:
        pass
    clean = strip_trigger_keyword(s)
    return s, ([clean] if clean else [])


def translate_typed_hindi_if_needed(task: str, api_key: str) -> list[str]:
    """Quick helper for typed Hindi/Hinglish text that didn't match an English fast-path."""
    prompt = (
        "Convert this user command (English, Hindi, or Hinglish) into 1 or more canonical English commands. "
        "IMPORTANT: If the user asks for multiple actions joined by 'aur', 'and', 'phir', or commas, return EVERY action as a separate item in the commands array in order. "
        'Return ONLY JSON: {"commands": ["..."]}. '
        "Example: 'minimize kar do app ko aur doosra app kholo' -> {\"commands\":[\"minimize window\",\"switch window\"]}. "
        "Use forms like: scroll down, scroll up, minimize window, maximize window, show desktop, "
        "close tab, new tab, reopen tab, switch tab, previous tab, go to tab <1-9>, "
        "close window, switch window, refresh, open <app/site>, search youtube for <q>, search google for <q>, type <text>. "
        "If it's already a complex visual question, return it as one clear English sentence.\n"
        f"Command: {task}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 90,
            "responseMimeType": "application/json",
        },
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    raw_text = " ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    _, cmds = parse_voice_intent_json(raw_text)
    return cmds or [task]


def read_user_env_var(name: str) -> str | None:
    val = os.environ.get(name)
    if val:
        return val
    if os.name == "nt":
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                val, _ = winreg.QueryValueEx(key, name)
                if isinstance(val, str) and val.strip():
                    return val
        except OSError:
            pass
    return None


def load_configured_provider() -> str:
    try:
        if CONFIG_PATH.is_file():
            with CONFIG_PATH.open("rb") as f:
                data = tomllib.load(f)
            provider = data.get("provider")
            if isinstance(provider, str) and provider.strip():
                return provider.strip()
    except Exception:
        pass
    return DEFAULT_PROVIDER


def required_key_for_provider(provider: str) -> str | None:
    prefix = provider.split(":", 1)[0].strip().lower()
    return {
        "gemini": "GEMINI_API_KEY",
        "gemini-live": "GEMINI_API_KEY",
        "gemini-computer-use": "GEMINI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "openai": "OPENAI_API_KEY",
        "openai-realtime": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "deepseek": "DEEPSEEK_API_KEY",
    }.get(prefix)


def friendly_model_label(provider: str) -> str:
    if provider == "fake:demo":
        return "Offline Demo"
    if provider.startswith("gemini:"):
        return f"Gemini ({provider.split(':', 1)[1]})"
    if provider.startswith("openrouter:"):
        return f"OpenRouter ({provider.split(':', 1)[1]})"
    if provider.startswith("openai:"):
        return f"OpenAI ({provider.split(':', 1)[1]})"
    if provider.startswith("ollama:"):
        return f"Ollama ({provider.split(':', 1)[1]})"
    return provider


class ScreenOverlay:
    """Transparent click-through HUD for target rings, ripples & top captions."""

    def __init__(self, master: tk.Tk) -> None:
        self.master = master
        self.enabled = True
        self.screen_w = master.winfo_screenwidth()
        self.screen_h = master.winfo_screenheight()
        self.frame_w = 1280
        self.frame_h = 720
        self._clear_job: str | None = None
        self._pulse_job: str | None = None

        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=TRANSPARENT_KEY)
        self.win.geometry(f"{self.screen_w}x{self.screen_h}+0+0")
        try:
            self.win.attributes("-transparentcolor", TRANSPARENT_KEY)
        except tk.TclError:
            pass

        self.canvas = tk.Canvas(
            self.win, width=self.screen_w, height=self.screen_h, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.win.update_idletasks()
        self._make_click_through()
        self.win.withdraw()

    def _make_click_through(self) -> None:
        if os.name != "nt":
            return
        try:
            hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            ex = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            )
        except Exception:
            pass

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            self.hide()

    def set_screen_size(self, w: int, h: int) -> None:
        if w > 0 and h > 0:
            self.screen_w, self.screen_h = w, h
            self.win.geometry(f"{w}x{h}+0+0")
            self.canvas.configure(width=w, height=h)

    def set_frame_size(self, w: int, h: int) -> None:
        if w > 0 and h > 0:
            self.frame_w, self.frame_h = w, h

    def _map_xy(self, x: float, y: float) -> tuple[int, int]:
        return (
            int(round(x * (self.screen_w / max(self.frame_w, 1)))),
            int(round(y * (self.screen_h / max(self.frame_h, 1)))),
        )

    def _ensure_shown(self) -> None:
        if self.enabled and self.win.state() == "withdrawn":
            self.win.deiconify()
            self.win.attributes("-topmost", True)
            self._make_click_through()

    def _schedule_clear(self, delay_ms: int = 4500) -> None:
        if self._clear_job:
            self.master.after_cancel(self._clear_job)
        self._clear_job = self.master.after(delay_ms, self.hide)

    def _draw_outlined_text(
        self, x: int, y: int, text: str, font: tuple, fill: str = "#ffffff", outline: str = "#000000", thickness: int = 2, tags: str = "subtitle", width: int = 1100
    ) -> None:
        """Render crisp YouTube/cinema-style white text with a solid black outline."""
        offsets = [
            (-thickness, 0), (thickness, 0), (0, -thickness), (0, thickness),
            (-thickness, -thickness), (thickness, -thickness), (-thickness, thickness), (thickness, thickness),
        ]
        for dx, dy in offsets:
            self.canvas.create_text(
                x + dx, y + dy, text=text, font=font, fill=outline, justify=tk.CENTER, width=width, anchor="s", tags=tags
            )
        self.canvas.create_text(
            x, y, text=text, font=font, fill=fill, justify=tk.CENTER, width=width, anchor="s", tags=tags
        )

    def show_subtitle(
        self,
        ai_text: str = "",
        user_text: str = "",
        auto_hide_ms: int | None = 5500,
    ) -> None:
        """Display white text with crisp black outline right above the floating pill."""
        if not self.enabled:
            return
        self._ensure_shown()
        self.canvas.delete("subtitle")
        cx = self.screen_w // 2
        base_y = self.screen_h - 128
        max_w = max(500, int(self.screen_w * 0.78))

        if ai_text:
            clean_ai = ai_text if len(ai_text) <= 220 else ai_text[:217] + "…"
            self._draw_outlined_text(
                cx, base_y, clean_ai,
                font=("Segoe UI", 17, "bold"), fill="#ffffff", outline="#000000",
                thickness=2, tags="subtitle", width=max_w,
            )
            if user_text:
                clean_u = user_text if len(user_text) <= 120 else user_text[:117] + "…"
                self._draw_outlined_text(
                    cx, base_y - 42, f"You: {clean_u}",
                    font=("Segoe UI", 12, "bold"), fill="#d8e4ff", outline="#000000",
                    thickness=2, tags="subtitle", width=max_w,
                )
        elif user_text:
            clean_u = user_text if len(user_text) <= 180 else user_text[:177] + "…"
            self._draw_outlined_text(
                cx, base_y, f"You: {clean_u}",
                font=("Segoe UI", 16, "bold"), fill="#ffffff", outline="#000000",
                thickness=2, tags="subtitle", width=max_w,
            )
        if auto_hide_ms is not None:
            self._schedule_clear(auto_hide_ms)

    def show_banner(self, text: str, color: str = BLUE, auto_hide_ms: int | None = 4500) -> None:
        """Route status banners straight to the clean outlined subtitle band."""
        self.show_subtitle(ai_text=text, auto_hide_ms=auto_hide_ms)

    def show_target(
        self, action: str, fx: float, fy: float, color: str = "#38bdf8", label: str = "", dy: float = 0
    ) -> None:
        if not self.enabled:
            return
        self._ensure_shown()
        sx, sy = self._map_xy(fx, fy)
        self.canvas.delete("target")
        r = 26
        self.canvas.create_oval(sx - r, sy - r, sx + r, sy + r, outline=color, width=3, tags="target")
        self.canvas.create_line(sx - 38, sy, sx - 12, sy, fill=color, width=2, tags="target")
        self.canvas.create_line(sx + 12, sy, sx + 38, sy, fill=color, width=2, tags="target")
        self.canvas.create_line(sx, sy - 38, sx, sy - 12, fill=color, width=2, tags="target")
        self.canvas.create_line(sx, sy + 12, sx, sy + 38, fill=color, width=2, tags="target")
        self.canvas.create_oval(sx - 6, sy - 6, sx + 6, sy + 6, fill=color, outline="#fff", width=1, tags="target")
        if action == "scroll" and dy != 0:
            d = 1 if dy > 0 else -1
            self.canvas.create_line(sx, sy + 30 * d, sx, sy + 66 * d, fill=AMBER, width=4, arrow=tk.LAST, tags="target")
        badge = label or action.title()
        tx = min(max(sx + 36, 90), self.screen_w - 200)
        ty = min(max(sy - 30, 80), self.screen_h - 40)
        self.canvas.create_rectangle(tx - 8, ty - 14, tx + len(badge) * 8 + 14, ty + 14, fill="#0f141d", outline=color, width=2, tags="target")
        self.canvas.create_text(tx, ty, text=badge, font=("Segoe UI", 10, "bold"), fill="#f8fafc", anchor="w", tags="target")
        if action in ("click", "doubleclick", "rightclick"):
            self._animate_ripple(sx, sy, color, 0)
        self._schedule_clear(5000)

    def _animate_ripple(self, sx: int, sy: int, color: str, step: int) -> None:
        if self._pulse_job:
            self.master.after_cancel(self._pulse_job)
        self.canvas.delete("ripple")
        if step > 8 or not self.enabled or self.win.state() == "withdrawn":
            return
        r = 18 + step * 7
        self.canvas.create_oval(sx - r, sy - r, sx + r, sy + r, outline=color, width=max(1, 4 - step // 3), tags="ripple")
        self._pulse_job = self.master.after(45, lambda: self._animate_ripple(sx, sy, color, step + 1))

    def hide(self) -> None:
        if self._clear_job:
            self.master.after_cancel(self._clear_job)
            self._clear_job = None
        if self._pulse_job:
            self.master.after_cancel(self._pulse_job)
            self._pulse_job = None
        self.canvas.delete("all")
        self.win.withdraw()


def apply_win11_rounded_corners(win: tk.Misc) -> None:
    """Enable native Windows 11 rounded corners + dark titlebar via DWM."""
    if os.name != "nt":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.windll.dwmapi
        # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
        val = ctypes.c_int(2)
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(val), ctypes.sizeof(val))
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        dark = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
    except Exception:
        pass


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    r: int = 16,
    fill: str = "",
    outline: str = "",
    width: int = 1,
    tags: str = "",
) -> int:
    """Draw a smooth curvy rounded rectangle on a Tkinter Canvas."""
    pts = [
        x1 + r, y1, x2 - r, y1,
        x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r,
        x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(
        pts, smooth=True, fill=fill, outline=outline, width=width, tags=tags
    )


def draw_vector_icon(canvas: tk.Canvas, cx: float, cy: float, kind: str, color: str = "#ffffff", tag: str = "") -> None:
    """Draw crisp geometric mic / tick / cross / arrow / expand icons."""
    if kind == "mic":
        canvas.create_oval(cx - 4, cy - 8, cx + 4, cy - 1, fill=color, outline="", tags=tag)
        canvas.create_rectangle(cx - 4, cy - 5, cx + 4, cy + 1, fill=color, outline="", tags=tag)
        canvas.create_arc(cx - 7, cy - 4, cx + 7, cy + 6, start=180, extent=180, style=tk.ARC, outline=color, width=2, tags=tag)
        canvas.create_line(cx, cy + 6, cx, cy + 10, fill=color, width=2, tags=tag)
        canvas.create_line(cx - 4, cy + 10, cx + 4, cy + 10, fill=color, width=2, tags=tag)
    elif kind == "tick":
        canvas.create_line(cx - 6, cy + 1, cx - 2, cy + 5, cx + 7, cy - 5, fill=color, width=2.6, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tag)
    elif kind == "cross":
        canvas.create_line(cx - 5, cy - 5, cx + 5, cy + 5, fill=color, width=2.4, capstyle=tk.ROUND, tags=tag)
        canvas.create_line(cx + 5, cy - 5, cx - 5, cy + 5, fill=color, width=2.4, capstyle=tk.ROUND, tags=tag)
    elif kind == "arrow_right":
        canvas.create_line(cx - 6, cy, cx + 5, cy, fill=color, width=2.4, capstyle=tk.ROUND, tags=tag)
        canvas.create_line(cx + 1, cy - 5, cx + 6, cy, cx + 1, cy + 5, fill=color, width=2.4, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tag)
    elif kind == "expand":
        canvas.create_line(cx - 4, cy + 4, cx + 4, cy - 4, fill=color, width=2, capstyle=tk.ROUND, tags=tag)
        canvas.create_line(cx - 1, cy - 4, cx + 4, cy - 4, cx + 4, cy + 1, fill=color, width=2, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tag)


class FloatingBubble:
    """True curvy glassmorphism pill widget with logo + icon-only Mic/Tick/Cross button."""

    def __init__(self, master: tk.Tk, on_mic, on_stop, on_expand, on_toggle_mode) -> None:
        self.master = master
        self.on_mic = on_mic
        self.on_stop = on_stop
        self.on_expand = on_expand
        self._drag_x = 0
        self._drag_y = 0
        self._dragged = False
        self._logo_img: tk.PhotoImage | None = None
        self._state_color = GREEN
        self._mic_fill = "#242c3c"
        self._mic_icon = "mic"
        self._status_text = "Ready"
        self._wave_mode = "idle"      # idle | wake | hearing | thinking | done | error
        self._wave_level = 0.0        # smoothed 0..1 live mic energy
        self._wave_target = 0.0
        self._wave_phase = 0.0
        self._wave_bars = [0.08] * 9
        self._anim_job: str | None = None

        self.w = 246
        self.h = 56
        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=TRANSPARENT_KEY)
        try:
            self.win.attributes("-transparentcolor", TRANSPARENT_KEY)
            self.win.attributes("-alpha", 0.93)
        except tk.TclError:
            pass

        sw = master.winfo_screenwidth()
        sh = master.winfo_screenheight()
        self.win.geometry(f"{self.w}x{self.h}+{sw // 2 - self.w // 2}+{sh - 108}")

        if os.name == "nt":
            self.win.update_idletasks()
            try:
                hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
                ex = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_TOOLWINDOW)
            except Exception:
                pass

        self.canvas = tk.Canvas(self.win, width=self.w, height=self.h, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        if LOGO_28_PATH.is_file():
            try:
                self._logo_img = tk.PhotoImage(file=str(LOGO_28_PATH))
            except Exception:
                pass

        self._render()
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self._tick_wave()

    def _draw_waveform(self, c: tk.Canvas, start_x: float, cy: float) -> None:
        """Draw a smooth 9-bar Wispr-style animated audio waveform."""
        palette = {
            "idle": ["#39455c"] * 9,
            "wake": ["#2e5fa8", "#3b76d1", "#4f8cff", "#5fa3ff", "#6eb4ff", "#5fa3ff", "#4f8cff", "#3b76d1", "#2e5fa8"],
            "hearing": ["#22d3ee", "#2ec4f1", "#38bdf8", "#4f8cff", "#60a5fa", "#4f8cff", "#38bdf8", "#2ec4f1", "#22d3ee"],
            "thinking": ["#3b82f6", "#4f8cff", "#60a5fa", "#38bdf8", "#22d3ee", "#38bdf8", "#60a5fa", "#4f8cff", "#3b82f6"],
            "done": ["#34c77b"] * 9,
            "error": ["#e05a5a"] * 9,
        }
        colors = palette.get(self._wave_mode, palette["idle"])
        gap = 9
        for i, level in enumerate(self._wave_bars):
            x = start_x + i * gap
            half_h = max(2.2, min(16.0, 2.2 + level * 14.0))
            c.create_line(
                x, cy - half_h, x, cy + half_h,
                fill=colors[i], width=3.8, capstyle=tk.ROUND,
            )

    def _tick_wave(self) -> None:
        import math
        self._wave_phase += 0.28
        # Smooth attack/release for live audio energy
        if self._wave_target > self._wave_level:
            self._wave_level = self._wave_level * 0.35 + self._wave_target * 0.65
        else:
            self._wave_level = self._wave_level * 0.72 + self._wave_target * 0.28
        self._wave_target *= 0.80  # gentle decay if no new peak arrives

        env = [0.42, 0.65, 0.86, 1.0, 0.94, 1.0, 0.82, 0.62, 0.40]
        if self._wave_mode == "hearing":
            for i in range(9):
                ripple = 0.55 + 0.45 * math.sin(self._wave_phase * 1.9 + i * 0.85)
                target = max(0.14, min(1.0, self._wave_level * env[i] * ripple + 0.08 * ripple))
                self._wave_bars[i] = self._wave_bars[i] * 0.32 + target * 0.68
        elif self._wave_mode == "wake":
            for i in range(9):
                breath = 0.14 + 0.12 * math.sin(self._wave_phase * 0.85 + i * 0.55)
                self._wave_bars[i] = self._wave_bars[i] * 0.75 + breath * 0.25
        elif self._wave_mode == "thinking":
            for i in range(9):
                shimmer = 0.22 + 0.38 * (0.5 + 0.5 * math.sin(self._wave_phase * 1.8 - i * 0.65))
                self._wave_bars[i] = self._wave_bars[i] * 0.55 + shimmer * 0.45
        elif self._wave_mode == "done":
            for i in range(9):
                target = 0.18 * env[i]
                self._wave_bars[i] = self._wave_bars[i] * 0.7 + target * 0.3
        else:
            for i in range(9):
                self._wave_bars[i] = self._wave_bars[i] * 0.8 + (0.06 * env[i]) * 0.2

        if self.win.state() != "withdrawn":
            self._render()
        self._anim_job = self.master.after(55, self._tick_wave)

    def push_audio_level(self, level_0_to_1: float) -> None:
        """Feed live normalized microphone amplitude into the waveform."""
        lvl = max(0.0, min(1.0, level_0_to_1))
        if lvl > self._wave_target:
            self._wave_target = lvl
        if lvl > 0.10:
            self._wave_mode = "hearing"

    def _render(self) -> None:
        c = self.canvas
        c.delete("all")
        h = self.h
        w = self.w
        # Soft outer glass border + frosted dark capsule
        draw_rounded_rect(c, 2, 2, w - 2, h - 2, r=26, fill="#151a24", outline="#44526e", width=1.5)
        # Subtle top specular glass shine
        c.create_line(26, 4, w - 26, 4, fill="#607294", width=1)

        # Freefall logo on left
        if self._logo_img is not None:
            c.create_image(30, h // 2, image=self._logo_img)
        else:
            c.create_oval(16, 14, 44, 42, fill=BLUE, outline="")

        # Center area: ALWAYS show Wispr-style live waveform when active (no "Hearing" text!)
        if self._wave_mode in ("hearing", "wake", "thinking"):
            self._draw_waveform(c, 64, h // 2)
        else:
            c.create_oval(54, h // 2 - 4, 62, h // 2 + 4, fill=self._state_color, outline="")
            c.create_text(70, h // 2, text=self._status_text, font=("Segoe UI", 9, "bold"), fill=TEXT, anchor="w")

        # Circular icon-only action button (mic / cross / tick)
        mx, my, mr = w - 66, h // 2, 18
        c.create_oval(mx - mr, my - mr, mx + mr, my + mr, fill=self._mic_fill, outline="#556585", width=1)
        draw_vector_icon(c, mx, my, self._mic_icon, "#ffffff")

        # Circular expand button
        ex, ey, er = w - 26, h // 2, 15
        c.create_oval(ex - er, ey - er, ex + er, ey + er, fill="#202736", outline="#38445c", width=1)
        draw_vector_icon(c, ex, ey, "expand", MUTED)

    def _hit_circle(self, x: int, y: int, cx: int, cy: int, r: int) -> bool:
        return (x - cx) ** 2 + (y - cy) ** 2 <= (r + 3) ** 2

    def _on_press(self, event: tk.Event) -> None:
        self._drag_x = event.x_root - self.win.winfo_x()
        self._drag_y = event.y_root - self.win.winfo_y()
        self._dragged = False

    def _on_drag(self, event: tk.Event) -> None:
        self._dragged = True
        self.win.geometry(f"+{event.x_root - self._drag_x}+{event.y_root - self._drag_y}")

    def _on_release(self, event: tk.Event) -> None:
        if self._dragged:
            return
        mx, my, mr = self.w - 66, self.h // 2, 18
        ex, ey, er = self.w - 26, self.h // 2, 15
        if self._hit_circle(event.x, event.y, mx, my, mr):
            self.on_mic()
        elif self._hit_circle(event.x, event.y, ex, ey, er):
            self.on_expand()

    def set_mode_badge(self, is_live: bool = True) -> None:
        pass

    def set_state(self, text: str, color: str = GREEN, show_stop: bool = False, mic_bg: str = BLUE, mic_text: str = "mic") -> None:
        self._status_text = text if len(text) <= 13 else text[:12] + "…"
        self._state_color = color
        low = text.lower()
        if "hearing" in low or "speak" in low or "yes?" in low:
            self._wave_mode = "hearing"
        elif "checking" in low or "thinking" in low or "looking" in low or "working" in low or "transcrib" in low:
            self._wave_mode = "thinking"
        elif "freefall" in low or "wake" in low:
            self._wave_mode = "wake"
        elif "done" in low or "replied" in low or "ok" in low:
            self._wave_mode = "done"
        elif "err" in low or color == RED:
            self._wave_mode = "error"
        else:
            self._wave_mode = "idle"

        if mic_text in ("⏹", "cross") or (show_stop and color in (BLUE, AMBER)):
            self._mic_fill = BLUE if color == BLUE else (RED if color == RED else AMBER)
            self._mic_icon = "cross"
        elif "done" in low or "replied" in low or "ok" in low:
            self._mic_fill = "#1f6f47"
            self._mic_icon = "tick"
        else:
            self._mic_fill = "#242c3c"
            self._mic_icon = "mic"
        self._render()

    def show(self) -> None:
        self.win.deiconify()
        self.win.attributes("-topmost", True)

    def hide(self) -> None:
        self.win.withdraw()


class FreefallDesktopApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1040x740")
        self.root.minsize(820, 580)
        self.root.configure(bg="#10141d")
        try:
            self.root.attributes("-alpha", 0.96)
        except tk.TclError:
            pass
        apply_win11_rounded_corners(self.root)
        self._alerts: list[tuple[str, str, str]] = []  # (level, title, detail)
        self._voice_icon_state = "mic"

        self._logo_icon_img: tk.PhotoImage | None = None
        self._logo_header_img: tk.PhotoImage | None = None
        self._apply_window_icon()

        self.process: subprocess.Popen[str] | None = None
        self.recorder: WaveInRecorder | None = None
        self.voice_wav_path: Path | None = None
        self.log_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self.running = False
        self.listening = False
        self.show_settings = False
        self.show_raw_log = False
        self._has_activity = False

        # VAD state
        self._record_started_at = 0.0
        self._last_speech_at = 0.0
        self._speech_detected = False
        self._vad_job: str | None = None

        # Global hotkey thread state
        self._hotkey_tid: int | None = None

        # Wake-word continuous listening state
        self.wake_mode = False          # True once user clicks Mic once
        self.wake_awaiting_cmd = False  # True right after user says just "Aris"
        self._transcribing = False      # True while Gemini HTTP request is in flight
        self._transcribe_started_at = 0.0
        self._pending_restart = False   # True while a single scheduled restart is waiting
        self._restart_job: str | None = None
        self._last_chunk_at = 0.0

        # Audio devices
        self.mic_devices: list[tuple[int, str]] = list_wavein_devices()
        self.muted_mic_prefixes: set[str] = get_muted_mic_prefixes()
        self.mic_labels: dict[str, int] = {}
        mic_display_list: list[str] = []
        best_mic_id = choose_best_mic(self.mic_devices, self.muted_mic_prefixes)
        selected_mic_label = ""
        for dev_id, name in self.mic_devices:
            is_muted = any(name.lower().startswith(p) for p in self.muted_mic_prefixes if p)
            label = f"[{dev_id}] {name}{' (Muted)' if is_muted else ''}"
            self.mic_labels[label] = dev_id
            mic_display_list.append(label)
            if dev_id == best_mic_id:
                selected_mic_label = label
        self.mic_var = tk.StringVar(value=selected_mic_label)
        self.mic_display_list = mic_display_list

        # Overlays / floating widget
        self.overlay = ScreenOverlay(root)
        self.bubble = FloatingBubble(
            root,
            on_mic=self.toggle_voice,
            on_stop=self._bubble_stop,
            on_expand=self._toggle_main_window,
            on_toggle_mode=lambda: self._set_mode("dry-run" if self.mode_var.get() == "live" else "live"),
        )

        default_provider = load_configured_provider()
        if default_provider not in PROVIDER_OPTIONS:
            PROVIDER_OPTIONS.insert(0, default_provider)

        self.provider_var = tk.StringVar(value=default_provider)
        self.mode_var = tk.StringVar(value="live")
        self.turns_var = tk.StringVar(value="3")
        self.ontop_var = tk.BooleanVar(value=False)
        self.overlay_var = tk.BooleanVar(value=True)
        self.bubble_var = tk.BooleanVar(value=True)
        self.autorun_var = tk.BooleanVar(value=True)
        self.require_wake_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Ready (Live)")
        self.substatus_var = tk.StringVar(value="Click the mic once, then say \"Aris\" + any command.")

        self._build_ui()
        self._update_mode_buttons()
        self._refresh_key_badge()
        self.provider_var.trace_add("write", lambda *_: self._refresh_key_badge())

        self._start_global_hotkey()
        threading.Thread(target=load_installed_apps_index, daemon=True).start()
        self.root.after(70, self._drain_queue)
        self.root.after(1500, self._wake_watchdog)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        if not FREEFALL_PYTHON.is_file():
            self._set_status("Freefall engine missing", "Please reinstall Freefall v0.3.0 MSI.", RED)
            self._add_card("System", "Bundled Freefall runtime was not found.", RED, "⚠")
        else:
            self._show_welcome_state()

    def _apply_window_icon(self) -> None:
        try:
            if LOGO_ICO_PATH.is_file():
                self.root.iconbitmap(str(LOGO_ICO_PATH))
        except Exception:
            pass
        try:
            if LOGO_PNG_PATH.is_file():
                self._logo_icon_img = tk.PhotoImage(file=str(LOGO_PNG_PATH))
                self.root.iconphoto(True, self._logo_icon_img)
        except Exception:
            pass

    def _start_global_hotkey(self) -> None:
        """Listen for Ctrl + Shift + Space globally (works over every app)."""
        if os.name != "nt":
            return

        def hotkey_loop() -> None:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._hotkey_tid = int(kernel32.GetCurrentThreadId())
            ok = user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_SPACE)
            if not ok:
                return
            msg = wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                        self.log_queue.put(("hotkey_voice", ""))
            finally:
                user32.UnregisterHotKey(None, HOTKEY_ID)

        threading.Thread(target=hotkey_loop, daemon=True).start()

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TCombobox", fieldbackground="#1e2534", background="#1e2534", foreground=TEXT, bordercolor="#323d54")

        glass_bg = "#10141d"
        glass_card = "#171d29"
        glass_border = "#2d374c"

        self.main = tk.Frame(self.root, bg=glass_bg, padx=24, pady=18)
        self.main.pack(fill=tk.BOTH, expand=True)

        # ── Header (Logo + Live Pill + Float + Settings) ──
        header = tk.Frame(self.main, bg=glass_bg)
        header.pack(fill=tk.X, pady=(0, 14))

        brand = tk.Frame(header, bg=glass_bg)
        brand.pack(side=tk.LEFT)
        if LOGO_48_PATH.is_file():
            try:
                self._logo_header_img = tk.PhotoImage(file=str(LOGO_48_PATH))
                tk.Label(brand, image=self._logo_header_img, bg=glass_bg, bd=0).pack(side=tk.LEFT, padx=(0, 12))
            except Exception:
                pass
        bt = tk.Frame(brand, bg=glass_bg)
        bt.pack(side=tk.LEFT)
        tk.Label(bt, text="Aris", font=("Segoe UI", 18, "bold"), fg=TEXT, bg=glass_bg).pack(anchor="w")
        self.key_pill = tk.Label(bt, text="", font=("Segoe UI", 8), fg=MUTED, bg=glass_bg, anchor="w")
        self.key_pill.pack(anchor="w")

        rh = tk.Frame(header, bg=glass_bg)
        rh.pack(side=tk.RIGHT)

        tk.Label(rh, text="●  Live", font=("Segoe UI", 9, "bold"), bg="#242018", fg=AMBER, padx=12, pady=5).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(
            rh, text="Float", font=("Segoe UI", 9), bg=glass_card, fg=TEXT,
            activebackground=SURFACE_2, relief=tk.FLAT, padx=12, pady=5, cursor="hand2",
            highlightthickness=1, highlightbackground=glass_border, command=self._hide_to_bubble,
        ).pack(side=tk.LEFT, padx=(0, 8))
        self.settings_btn = tk.Button(
            rh, text="Settings", font=("Segoe UI", 9), bg=glass_card, fg=TEXT,
            activebackground=SURFACE_2, relief=tk.FLAT, padx=12, pady=5, cursor="hand2",
            highlightthickness=1, highlightbackground=glass_border, command=self._toggle_settings,
        )
        self.settings_btn.pack(side=tk.LEFT)

        # ── Collapsible Settings Drawer ──
        self.settings_frame = tk.Frame(self.main, bg=glass_card, padx=16, pady=12, highlightthickness=1, highlightbackground=glass_border)

        sr1 = tk.Frame(self.settings_frame, bg=glass_card)
        sr1.pack(fill=tk.X, pady=(0, 8))
        tk.Label(sr1, text="Model", font=("Segoe UI", 9), fg=MUTED, bg=glass_card, width=10, anchor="w").pack(side=tk.LEFT)
        ttk.Combobox(sr1, textvariable=self.provider_var, values=PROVIDER_OPTIONS, width=30, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(0, 16))
        tk.Label(sr1, text="Max steps", font=("Segoe UI", 9), fg=MUTED, bg=glass_card).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Combobox(sr1, textvariable=self.turns_var, values=["1", "2", "3", "6", "10"], width=4, state="readonly", font=("Segoe UI", 9)).pack(side=tk.LEFT)

        sr2 = tk.Frame(self.settings_frame, bg=glass_card)
        sr2.pack(fill=tk.X, pady=(0, 8))
        tk.Label(sr2, text="Microphone", font=("Segoe UI", 9), fg=MUTED, bg=glass_card, width=10, anchor="w").pack(side=tk.LEFT)
        ttk.Combobox(sr2, textvariable=self.mic_var, values=self.mic_display_list or ["(No mics)"], width=42, state="readonly", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(sr2, text="Test mic", font=("Segoe UI", 8), bg=SURFACE_2, fg=TEXT, relief=tk.FLAT, padx=10, pady=4, cursor="hand2", command=self.test_mic).pack(side=tk.LEFT)

        sr3 = tk.Frame(self.settings_frame, bg=glass_card)
        sr3.pack(fill=tk.X)
        for text, var, cmd in [
            ("Require 'Aris'", self.require_wake_var, None),
            ("Auto-run voice", self.autorun_var, None),
            ("Floating pill", self.bubble_var, lambda: self.bubble.show() if self.bubble_var.get() else self.bubble.hide()),
            ("Screen pointer", self.overlay_var, lambda: self.overlay.set_enabled(self.overlay_var.get())),
            ("Always on top", self.ontop_var, lambda: self.root.attributes("-topmost", self.ontop_var.get())),
        ]:
            tk.Checkbutton(
                sr3, text=text, variable=var, command=cmd, bg=glass_card, fg=TEXT,
                selectcolor=SURFACE_2, activebackground=glass_card, activeforeground=TEXT, font=("Segoe UI", 9),
            ).pack(side=tk.LEFT, padx=(0, 14))

        # ── Two-Column Body: Main Stage (Left) + Status & Alerts (Right) ──
        self.body_row = tk.Frame(self.main, bg=glass_bg)
        self.body_row.pack(fill=tk.BOTH, expand=True)
        self.status_card = self.body_row  # anchor for collapsible settings drawer

        left_col = tk.Frame(self.body_row, bg=glass_bg)
        left_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 14))

        # Quiet status bar on top of main stage
        st_bar = tk.Frame(left_col, bg=glass_bg, pady=2)
        st_bar.pack(fill=tk.X, pady=(0, 8))
        self.status_dot = tk.Label(st_bar, text="●", font=("Segoe UI", 9), fg=GREEN, bg=glass_bg)
        self.status_dot.pack(side=tk.LEFT, padx=(0, 7))
        tk.Label(st_bar, textvariable=self.status_var, font=("Segoe UI", 9, "bold"), fg=TEXT, bg=glass_bg).pack(side=tk.LEFT, padx=(0, 8))
        tk.Label(st_bar, textvariable=self.substatus_var, font=("Segoe UI", 8), fg=MUTED, bg=glass_bg).pack(side=tk.LEFT)
        self.stop_btn = tk.Button(
            st_bar, text="Stop", font=("Segoe UI", 8, "bold"), bg=RED, fg="#fff",
            relief=tk.FLAT, padx=10, pady=2, cursor="hand2", state=tk.DISABLED, command=self.stop_task,
        )
        self.stop_btn.pack(side=tk.RIGHT)

        # In-app live microphone level meter (shows exactly what your mic picks up inside the app)
        self.mic_meter_canvas = tk.Canvas(left_col, height=6, bg="#1d2432", highlightthickness=0, bd=0)
        self.mic_meter_canvas.pack(fill=tk.X, pady=(0, 8))
        self._mic_meter_rect = self.mic_meter_canvas.create_rectangle(0, 0, 0, 6, fill=GREEN, outline="")

        # Frosted Activity Feed (rounded border feel)
        self.feed_outer = tk.Frame(left_col, bg=glass_card, highlightthickness=1, highlightbackground=glass_border)
        self.feed_outer.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
        self.feed_canvas = tk.Canvas(self.feed_outer, bg=glass_card, highlightthickness=0, bd=0)
        self.feed_scroll = ttk.Scrollbar(self.feed_outer, orient="vertical", command=self.feed_canvas.yview)
        self.feed_inner = tk.Frame(self.feed_canvas, bg=glass_card, padx=20, pady=16)
        self.feed_window = self.feed_canvas.create_window((0, 0), window=self.feed_inner, anchor="nw")
        self.feed_canvas.configure(yscrollcommand=self.feed_scroll.set)
        self.feed_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.feed_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.feed_inner.bind("<Configure>", lambda _e: self.feed_canvas.configure(scrollregion=self.feed_canvas.bbox("all")))
        self.feed_canvas.bind("<Configure>", lambda e: self.feed_canvas.itemconfigure(self.feed_window, width=e.width))
        self.feed_canvas.bind_all("<MouseWheel>", lambda e: self.feed_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        # Collapsible technical log (hidden by default)
        self.raw_frame = tk.Frame(left_col, bg=LOG_BG, highlightthickness=1, highlightbackground=glass_border)
        self.raw_log = scrolledtext.ScrolledText(self.raw_frame, height=5, font=("Cascadia Mono", 8), bg=LOG_BG, fg=MUTED, relief=tk.FLAT, padx=8, pady=6, wrap=tk.WORD, state=tk.DISABLED)
        self.raw_log.pack(fill=tk.BOTH, expand=True)

        # Curvy Glass Pill Composer (icon-only Mic/Cross/Tick button — NO "Speak" text!)
        comp_canvas = tk.Canvas(left_col, height=62, bg=glass_bg, highlightthickness=0, bd=0)
        comp_canvas.pack(fill=tk.X)

        def _redraw_composer(event=None) -> None:
            cw = comp_canvas.winfo_width()
            if cw < 60:
                return
            comp_canvas.delete("bg_pill")
            draw_rounded_rect(comp_canvas, 1, 1, cw - 2, 60, r=28, fill=glass_card, outline="#3c4966", width=1.4, tags="bg_pill")
            comp_canvas.tag_lower("bg_pill")
            comp_canvas.coords(self._comp_text_win, 20, 31)
            comp_canvas.itemconfigure(self._comp_text_win, width=max(cw - 138, 120))
            comp_canvas.coords(self._comp_voice_win, cw - 82, 31)
            comp_canvas.coords(self._comp_run_win, cw - 34, 31)

        self.task_input = tk.Text(
            comp_canvas, height=1, font=("Segoe UI", 11), bg=glass_card, fg=TEXT,
            insertbackground=TEXT, relief=tk.FLAT, wrap=tk.NONE, padx=2, pady=4,
        )
        self.task_input.bind("<Return>", self._on_enter)
        self.task_input.focus_set()

        # Icon-only circular Voice button (Canvas — zero text label!)
        self.voice_btn_canvas = tk.Canvas(comp_canvas, width=42, height=42, bg=glass_card, highlightthickness=0, cursor="hand2")
        self.voice_btn_canvas.bind("<Button-1>", lambda _e: self.toggle_voice())
        # Hidden shim label so legacy `.configure(text=..., bg=...)` calls smoothly animate the icon!
        self.voice_btn = self._VoiceButtonShim(self._draw_composer_voice_icon)
        self._draw_composer_voice_icon("#242e42", "mic")

        # Circular Blue Send Arrow button
        run_canvas = tk.Canvas(comp_canvas, width=42, height=42, bg=glass_card, highlightthickness=0, cursor="hand2")
        run_canvas.create_oval(2, 2, 40, 40, fill=BLUE, outline="")
        draw_vector_icon(run_canvas, 21, 21, "arrow_right", "#ffffff")
        run_canvas.bind("<Button-1>", lambda _e: self.run_task())
        self.run_btn = self._SimpleBtnShim()

        self._comp_text_win = comp_canvas.create_window(20, 31, window=self.task_input, anchor="w", width=400)
        self._comp_voice_win = comp_canvas.create_window(460, 31, window=self.voice_btn_canvas, anchor="center")
        self._comp_run_win = comp_canvas.create_window(510, 31, window=run_canvas, anchor="center")
        comp_canvas.bind("<Configure>", _redraw_composer)

        # Quiet footer
        footer = tk.Frame(left_col, bg=glass_bg)
        footer.pack(fill=tk.X, pady=(8, 0))
        tk.Label(footer, text="Ctrl+Shift+Space  ·  English & Hindi  ·  Esc ×2 to stop", font=("Segoe UI", 8), fg=MUTED, bg=glass_bg).pack(side=tk.LEFT)
        tk.Button(footer, text="Clear", font=("Segoe UI", 8), bg=glass_bg, fg=MUTED, relief=tk.FLAT, cursor="hand2", command=self._clear_activity).pack(side=tk.RIGHT)
        self.raw_toggle_btn = tk.Button(footer, text="Technical log", font=("Segoe UI", 8), bg=glass_bg, fg=MUTED, relief=tk.FLAT, cursor="hand2", command=self._toggle_raw_log)
        self.raw_toggle_btn.pack(side=tk.RIGHT, padx=(0, 12))

        # ── Right Side Panel: Status & Errors (Front Page!) ──
        right_col = tk.Frame(self.body_row, bg=glass_bg, width=280)
        right_col.pack(side=tk.RIGHT, fill=tk.Y)
        right_col.pack_propagate(False)

        # System overview card (with live one-click Mic switcher right on the front page!)
        ov = tk.Frame(right_col, bg=glass_card, padx=14, pady=12, highlightthickness=1, highlightbackground=glass_border)
        ov.pack(fill=tk.X, pady=(26, 12))
        tk.Label(ov, text="System Status", font=("Segoe UI", 10, "bold"), fg=TEXT, bg=glass_card).pack(anchor="w", pady=(0, 8))

        self.ov_mic_lbl = tk.Label(ov, text="●  Microphone", font=("Segoe UI", 8, "bold"), fg=GREEN, bg=glass_card, anchor="w")
        self.ov_mic_lbl.pack(fill=tk.X, pady=(2, 2))
        mic_pick_row = tk.Frame(ov, bg=glass_card)
        mic_pick_row.pack(fill=tk.X, pady=(0, 6))
        self.front_mic_combo = ttk.Combobox(
            mic_pick_row, textvariable=self.mic_var, values=self.mic_display_list or ["(No mics)"],
            state="readonly", font=("Segoe UI", 8),
        )
        self.front_mic_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.front_mic_combo.bind("<<ComboboxSelected>>", self._on_mic_changed)
        tk.Button(
            mic_pick_row, text="↻", font=("Segoe UI", 8, "bold"), bg=SURFACE_2, fg=TEXT,
            relief=tk.FLAT, padx=6, pady=2, cursor="hand2", command=self._refresh_mics,
        ).pack(side=tk.RIGHT)

        self.ov_ai_lbl = tk.Label(ov, text="●  AI: Gemini Ready", font=("Segoe UI", 8), fg=GREEN, bg=glass_card, anchor="w")
        self.ov_ai_lbl.pack(fill=tk.X, pady=2)
        self.ov_wake_lbl = tk.Label(ov, text="●  Wake: Off", font=("Segoe UI", 8), fg=MUTED, bg=glass_card, anchor="w")
        self.ov_wake_lbl.pack(fill=tk.X, pady=2)
        self.ov_apps_lbl = tk.Label(ov, text="●  Apps: Indexing…", font=("Segoe UI", 8), fg=MUTED, bg=glass_card, anchor="w")
        self.ov_apps_lbl.pack(fill=tk.X, pady=2)

        # Alerts & Errors card (front page, right side!)
        al_card = tk.Frame(right_col, bg=glass_card, padx=14, pady=12, highlightthickness=1, highlightbackground=glass_border)
        al_card.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
        al_hdr = tk.Frame(al_card, bg=glass_card)
        al_hdr.pack(fill=tk.X, pady=(0, 8))
        tk.Label(al_hdr, text="Alerts & Errors", font=("Segoe UI", 10, "bold"), fg=TEXT, bg=glass_card).pack(side=tk.LEFT)
        tk.Button(al_hdr, text="Clear", font=("Segoe UI", 8), bg=glass_card, fg=MUTED, relief=tk.FLAT, cursor="hand2", command=self._clear_alerts).pack(side=tk.RIGHT)

        self.alerts_container = tk.Frame(al_card, bg=glass_card)
        self.alerts_container.pack(fill=tk.BOTH, expand=True)
        self._render_alerts()

        # Quick controls card
        qc = tk.Frame(right_col, bg=glass_card, padx=14, pady=12, highlightthickness=1, highlightbackground=glass_border)
        qc.pack(fill=tk.X)
        tk.Label(qc, text="Quick Controls", font=("Segoe UI", 10, "bold"), fg=TEXT, bg=glass_card).pack(anchor="w", pady=(0, 8))
        for label, cmd in [
            ("Test Microphone", self.test_mic),
            ("Sound Settings", lambda: os.startfile("ms-settings:sound")),
            ("Health Check", self.run_doctor),
            ("Preview Pointer", self.test_overlay),
            ("Open Logs", self.open_logs),
        ]:
            tk.Button(
                qc, text=label, font=("Segoe UI", 8), bg="#202838", fg=TEXT,
                activebackground=BORDER, relief=tk.FLAT, pady=5, anchor="w", padx=10,
                cursor="hand2", command=cmd,
            ).pack(fill=tk.X, pady=2)

        self.root.after(1500, self._refresh_apps_count)

    class _SimpleBtnShim:
        def configure(self, **_kw) -> None:
            pass

    class _VoiceButtonShim:
        def __init__(self, draw_fn) -> None:
            self._draw_fn = draw_fn

        def configure(self, **kw) -> None:
            text = str(kw.get("text", "")).lower()
            bg = kw.get("bg", "#242e42")
            if "wake" in text or "listen" in text or "stop" in text:
                self._draw_fn(BLUE if "wake" in text else AMBER, "cross")
            elif "think" in text or "…" in text:
                self._draw_fn("#2b364d", "mic")
            elif "done" in text:
                self._draw_fn("#1f6f47", "tick")
            else:
                self._draw_fn("#242e42" if bg in (SURFACE_2, "#242e42") else bg, "mic")

    def _draw_composer_voice_icon(self, fill: str, kind: str) -> None:
        c = self.voice_btn_canvas
        c.delete("all")
        c.create_oval(2, 2, 40, 40, fill=fill, outline="#4c5d7e", width=1)
        draw_vector_icon(c, 21, 21, kind, "#ffffff")

    def _refresh_apps_count(self) -> None:
        total = len(_START_MENU_APPS) + len(_UWP_APPS)
        if total > 0:
            self.ov_apps_lbl.configure(text=f"●  Apps: {total} ready", fg=GREEN)
        else:
            self.root.after(1000, self._refresh_apps_count)

    def _add_alert(self, level: str, title: str, detail: str) -> None:
        self._alerts.insert(0, (level, title, detail))
        self._alerts = self._alerts[:6]
        self._render_alerts()

    def _clear_alerts(self) -> None:
        self._alerts.clear()
        self._render_alerts()

    def _render_alerts(self) -> None:
        for ch in self.alerts_container.winfo_children():
            ch.destroy()
        if not self._alerts:
            tk.Label(
                self.alerts_container,
                text="✓  All good — no errors.",
                font=("Segoe UI", 8),
                fg=GREEN,
                bg="#171d29",
                anchor="w",
                pady=8,
            ).pack(fill=tk.X)
            return
        for level, title, detail in self._alerts:
            bg_c = "#2c1b1d" if level == "error" else "#2a2318"
            fg_c = RED if level == "error" else AMBER
            box = tk.Frame(self.alerts_container, bg=bg_c, padx=9, pady=7, highlightthickness=1, highlightbackground=fg_c)
            box.pack(fill=tk.X, pady=(0, 6))
            tk.Label(box, text=title, font=("Segoe UI", 8, "bold"), fg=fg_c, bg=bg_c, anchor="w").pack(fill=tk.X)
            tk.Label(box, text=detail, font=("Segoe UI", 8), fg=TEXT, bg=bg_c, anchor="w", justify=tk.LEFT, wraplength=220).pack(fill=tk.X, pady=(2, 0))

    # ── UI Helpers ──

    def _toggle_main_window(self) -> None:
        if self.root.state() == "withdrawn" or self.root.state() == "iconic":
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        else:
            self._hide_to_bubble()

    def _hide_to_bubble(self) -> None:
        self.bubble_var.set(True)
        self.bubble.show()
        self.root.withdraw()

    def _bubble_stop(self) -> None:
        self.wake_mode = False
        self.wake_awaiting_cmd = False
        if self.listening:
            self._cancel_voice()
        elif self.running:
            self.stop_task()

    def _toggle_settings(self) -> None:
        self.show_settings = not self.show_settings
        if self.show_settings:
            self.settings_frame.pack(fill=tk.X, pady=(0, 12), before=self.status_card)
            self.settings_btn.configure(bg=SURFACE_2, fg=TEXT, text="Close settings")
        else:
            self.settings_frame.pack_forget()
            self.settings_btn.configure(bg=SURFACE, fg=MUTED, text="Settings")

    def _toggle_raw_log(self) -> None:
        self.show_raw_log = not self.show_raw_log
        if self.show_raw_log:
            self.raw_frame.pack(fill=tk.X, pady=(0, 10), after=self.feed_outer)
            self.raw_toggle_btn.configure(text="Hide log")
        else:
            self.raw_frame.pack_forget()
            self.raw_toggle_btn.configure(text="Technical log")

    def _set_mode(self, mode: str) -> None:
        self.mode_var.set("live")
        self._update_mode_buttons()

    def _update_mode_buttons(self) -> None:
        self.bubble.set_mode_badge(True)

    def _refresh_key_badge(self) -> None:
        provider = self.provider_var.get().strip()
        key_name = required_key_for_provider(provider)
        label = friendly_model_label(provider)
        if key_name is None or read_user_env_var(key_name):
            self.key_pill.configure(text=f"{label}  ·  Connected", fg=MUTED, bg=BG)
        else:
            self.key_pill.configure(text=f"Missing {key_name}", fg=AMBER, bg=BG)

    def _set_status(self, title: str, sub: str, color: str) -> None:
        self.status_var.set(title)
        self.substatus_var.set(sub)
        self.status_dot.configure(fg=color)

    def _show_welcome_state(self) -> None:
        self._has_activity = False
        for c in self.feed_inner.winfo_children():
            c.destroy()
        box = tk.Frame(self.feed_inner, bg=SURFACE, pady=52)
        box.pack(fill=tk.X)
        tk.Label(
            box,
            text="How can I help?",
            font=("Segoe UI", 18, "bold"),
            bg=SURFACE,
            fg=TEXT,
        ).pack()
        tk.Label(
            box,
            text="Speak in English or Hindi, or type a command below.",
            font=("Segoe UI", 10),
            bg=SURFACE,
            fg=MUTED,
        ).pack(pady=(6, 22))

        chips = tk.Frame(box, bg=SURFACE)
        chips.pack()
        for label, action in [
            ("What's on my screen?", lambda: self._quick_run("Look at my screen and tell me what app is open.")),
            ("Open YouTube", lambda: self._quick_run("open youtube")),
            ("Minimize window", lambda: self._quick_run("minimize window")),
            ("Test pointer", self.test_overlay),
        ]:
            tk.Button(
                chips,
                text=label,
                font=("Segoe UI", 9),
                bg=SURFACE_2,
                fg=TEXT,
                activebackground=BORDER,
                activeforeground=TEXT,
                relief=tk.FLAT,
                padx=14,
                pady=7,
                cursor="hand2",
                highlightthickness=1,
                highlightbackground=BORDER,
                command=action,
            ).pack(side=tk.LEFT, padx=5)

    def _clear_activity(self) -> None:
        self.raw_log.configure(state=tk.NORMAL)
        self.raw_log.delete("1.0", tk.END)
        self.raw_log.configure(state=tk.DISABLED)
        self._show_welcome_state()

    def _add_card(self, title: str, body: str, accent: str = BLUE, icon: str = "•") -> None:
        if not self._has_activity:
            for c in self.feed_inner.winfo_children():
                c.destroy()
            self._has_activity = True
        row = tk.Frame(self.feed_inner, bg=SURFACE, pady=8)
        row.pack(fill=tk.X)
        meta = tk.Frame(row, bg=SURFACE)
        meta.pack(fill=tk.X)
        tk.Label(meta, text="●", font=("Segoe UI", 7), fg=accent, bg=SURFACE).pack(side=tk.LEFT, padx=(0, 7))
        tk.Label(meta, text=title, font=("Segoe UI", 9, "bold"), fg=MUTED, bg=SURFACE, anchor="w").pack(side=tk.LEFT)
        tk.Label(
            row,
            text=body,
            font=("Segoe UI", 10),
            fg=TEXT,
            bg=SURFACE,
            anchor="w",
            justify=tk.LEFT,
            wraplength=740,
            padx=14,
        ).pack(fill=tk.X, pady=(3, 4))
        tk.Frame(self.feed_inner, bg=BORDER, height=1).pack(fill=tk.X)
        self.root.after(20, lambda: self.feed_canvas.yview_moveto(1.0))
        # Mirror errors/warnings straight into the right-side Alerts & Errors panel!
        if accent == RED:
            self._add_alert("error", title, body)
        elif accent == AMBER and any(w in title.lower() for w in ("error", "silent", "pause", "issue")):
            self._add_alert("warn", title, body)

    def _append_raw(self, text: str) -> None:
        self.raw_log.configure(state=tk.NORMAL)
        self.raw_log.insert(tk.END, text)
        self.raw_log.see(tk.END)
        self.raw_log.configure(state=tk.DISABLED)

    def _log_event(self, category: str, message: str) -> None:
        """Log every voice/wake/command/action event both in-app and to runs/voice_activity.log."""
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] [{category}] {message}\n"
        self._append_raw(line)
        try:
            RUNS_DIR.mkdir(parents=True, exist_ok=True)
            log_file = RUNS_DIR / "voice_activity.log"
            with log_file.open("a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    def _update_in_app_mic_meter(self, peak: int) -> None:
        """Update the sleek in-app live microphone level bar."""
        try:
            w = max(self.mic_meter_canvas.winfo_width(), 1)
            norm = min(1.0, max(0.0, (peak - 80) / 3800.0))
            bar_w = int(round(w * norm))
            color = GREEN if peak >= self._adaptive_threshold else BLUE
            self.mic_meter_canvas.coords(self._mic_meter_rect, 0, 0, bar_w, 6)
            self.mic_meter_canvas.itemconfigure(self._mic_meter_rect, fill=color)
        except Exception:
            pass

    def _on_enter(self, event: tk.Event) -> str | None:
        if event.state & 0x0001:
            return None
        self.run_task()
        return "break"

    def _quick_run(self, prompt: str) -> None:
        self.task_input.delete("1.0", tk.END)
        self.task_input.insert("1.0", prompt)
        self.run_task()

    def _run_demo(self) -> None:
        old = self.provider_var.get()
        self.mode_var.set("dry-run")
        self._update_mode_buttons()
        self.task_input.delete("1.0", tk.END)
        self.task_input.insert("1.0", "scroll down")
        self._start_freefall(provider="fake:demo", task="scroll down", mode="dry-run")
        self.provider_var.set(old)

    def _set_busy(self, busy: bool) -> None:
        self.running = busy
        self.run_btn.configure(state=tk.DISABLED if busy else tk.NORMAL)
        self.voice_btn.configure(state=tk.DISABLED if busy else tk.NORMAL)
        self.stop_btn.configure(state=tk.NORMAL if busy else tk.DISABLED)

    def _build_env(self) -> dict[str, str]:
        env = os.environ.copy()
        for key_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY"):
            if not env.get(key_name):
                val = read_user_env_var(key_name)
                if val:
                    env[key_name] = val
        env["PYTHONUNBUFFERED"] = "1"
        return env

    # ── Voice (Direct WaveIn + Auto-VAD + Trigger Word + Gemini) ──

    def _on_mic_changed(self, _event=None) -> None:
        chosen = self.mic_var.get()
        self._log_event("MIC", f"Switched microphone to: {chosen}")
        if self.listening or self.wake_mode:
            was_wake = self.wake_mode
            self._cancel_voice()
            if was_wake:
                self.wake_mode = True
                self.root.after(250, self._start_voice_chunk)

    def _refresh_mics(self) -> None:
        self.mic_devices = list_wavein_devices()
        self.muted_mic_prefixes = get_muted_mic_prefixes()
        self.mic_labels.clear()
        new_list: list[str] = []
        best_id = choose_best_mic(self.mic_devices, self.muted_mic_prefixes)
        selected = ""
        for dev_id, name in self.mic_devices:
            is_muted = any(name.lower().startswith(p) for p in self.muted_mic_prefixes if p)
            label = f"[{dev_id}] {name}{' (Muted)' if is_muted else ''}"
            self.mic_labels[label] = dev_id
            new_list.append(label)
            if dev_id == best_id:
                selected = label
        self.mic_display_list = new_list
        if hasattr(self, "front_mic_combo"):
            self.front_mic_combo.configure(values=new_list or ["(No mics)"])
        if selected:
            self.mic_var.set(selected)
        self._log_event("MIC", f"Refreshed mics ({len(new_list)} found) -> {selected}")

    def _selected_mic_id(self) -> int:
        label = self.mic_var.get()
        return self.mic_labels[label] if label in self.mic_labels else choose_best_mic(self.mic_devices, self.muted_mic_prefixes)

    def test_mic(self) -> None:
        if self.listening or self.running:
            return
        dev_id = self._selected_mic_id()
        mic_label = self.mic_var.get() or f"Device {dev_id}"
        self._set_status("Testing microphone…", f"Speak normally for 2s into {mic_label}", AMBER)
        self.bubble.set_state("Testing mic…", AMBER, show_stop=False)
        self.overlay.show_banner("Mic test: speak normally for 2 seconds", color=AMBER, auto_hide_ms=2600)

        def worker() -> None:
            tmp_wav = Path(tempfile.gettempdir()) / "freefall_mic_check.wav"
            rec = WaveInRecorder(dev_id, max_seconds=3)
            rc = rec.start()
            if rc != 0:
                self.log_queue.put(("voice_err", f"Could not open {mic_label} (code {rc})."))
                return
            time.sleep(2.0)
            rec.stop_and_save(tmp_wav)
            try:
                peak, rms = measure_wav_peak(tmp_wav)
                msg = (
                    f"Mic: {mic_label}\nPeak: {peak}/32767 (RMS {rms})\n"
                    + ("Great — audio is coming through!" if peak >= 80 else "Very quiet. Try speaking louder or pick another mic.")
                )
                self.log_queue.put(("mic_test_done", f"{'OK' if peak >= 80 else 'LOW'}|{msg}"))
            finally:
                tmp_wav.unlink(missing_ok=True)

        threading.Thread(target=worker, daemon=True).start()

    def toggle_voice(self) -> None:
        """Click ONCE to enable continuous 'Freefall' wake-word mode; click again to turn off."""
        if self.wake_mode or self.listening:
            self.wake_mode = False
            self.wake_awaiting_cmd = False
            self._cancel_voice()
            return
        if self.running:
            return
        api_key = read_user_env_var("GEMINI_API_KEY")
        if not api_key:
            messagebox.showwarning(APP_TITLE, "GEMINI_API_KEY not found.")
            return
        self.wake_mode = True
        self.wake_awaiting_cmd = False
        self._start_voice_chunk()

    def _schedule_wake_restart(self, delay_ms: int = 180) -> None:
        """Single race-free scheduler for restarting the wake-word mic listener."""
        if not self.wake_mode or self.running or self.listening:
            return
        if self._restart_job:
            try:
                self.root.after_cancel(self._restart_job)
            except Exception:
                pass
            self._restart_job = None
        self._pending_restart = True

        def _fire() -> None:
            self._restart_job = None
            self._pending_restart = False
            self._start_voice_chunk()

        self._restart_job = self.root.after(delay_ms, _fire)

    def _start_voice_chunk(self) -> None:
        if not self.wake_mode or self.running or self.listening:
            return
        if self._restart_job:
            try:
                self.root.after_cancel(self._restart_job)
            except Exception:
                pass
            self._restart_job = None
        self._pending_restart = False
        if self._vad_job:
            try:
                self.root.after_cancel(self._vad_job)
            except Exception:
                pass
            self._vad_job = None

        try:
            dev_id = self._selected_mic_id()
            tmp_wav = Path(tempfile.gettempdir()) / "freefall_voice_input.wav"
            tmp_wav.unlink(missing_ok=True)
            self.voice_wav_path = tmp_wav

            rec = WaveInRecorder(dev_id, max_seconds=MAX_RECORD_SECONDS)
            rc = rec.start()
            if rc != 0:
                self._log_event("MIC_RETRY", f"open failed (code {rc}) on dev={dev_id}, retrying in 350ms")
                self._schedule_wake_restart(350)
                return

            self.recorder = rec
            self.listening = True
            now = time.monotonic()
            self._last_chunk_at = now
            self._record_started_at = now
            self._last_speech_at = now
            self._speech_detected = False
            self._noise_samples = []
            # Lower initial floor when user just said "Aris" so soft follow-ups always trigger!
            self._adaptive_threshold = 280 if self.wake_awaiting_cmd else 380

            if self.wake_awaiting_cmd:
                self.voice_btn.configure(text="Listening…", bg=AMBER, fg="#111318")
                self._set_status("Yes? Listening…", "Speak your command now (pause 0.8s when done).", AMBER)
                self.bubble.set_state("Yes? Speak…", AMBER, show_stop=True, mic_bg=AMBER, mic_text="⏹")
                self.overlay.show_banner("Yes? Listening for your command…", color=AMBER, auto_hide_ms=10000)
            else:
                self.voice_btn.configure(text="Wake: ON", bg=BLUE, fg="#ffffff")
                self.ov_wake_lbl.configure(text="●  Wake: Listening", fg=BLUE)
                self._set_status("Wake mode ON", "Say \"Aris\" followed by any command.", BLUE)
                self.bubble.set_state("Say 'Aris'…", BLUE, show_stop=True, mic_bg=BLUE, mic_text="⏹")
            self._vad_job = self.root.after(60, self._poll_vad)
        except Exception as exc:
            self.listening = False
            self._log_event("MIC_ERROR", f"_start_voice_chunk error: {exc}")
            self._schedule_wake_restart(500)

    def _poll_vad(self) -> None:
        if not self.listening or self.recorder is None:
            return
        try:
            peak = self.recorder.poll_recent_peak()
            now = time.monotonic()
            elapsed = now - self._record_started_at

            if elapsed < 0.20:
                self._noise_samples.append(peak)
                if self._noise_samples:
                    baseline = sorted(self._noise_samples)[len(self._noise_samples) // 2]
                    cap = 700 if self.wake_awaiting_cmd else 950
                    floor = 260 if self.wake_awaiting_cmd else 300
                    self._adaptive_threshold = min(cap, max(floor, int(baseline * 2.1)))
            else:
                norm = min(1.0, max(0.0, (peak - 100) / 3400.0))
                self._update_in_app_mic_meter(peak)
                if peak >= self._adaptive_threshold:
                    self._speech_detected = True
                    self._last_speech_at = now
                    self.bubble.push_audio_level(max(0.28, norm))
                elif self._speech_detected:
                    self.bubble.push_audio_level(norm * 0.4)

            max_chunk_s = 12.0 if self.wake_awaiting_cmd else 7.5
            if self._speech_detected and (now - self._last_speech_at) >= VAD_SILENCE_STOP_S:
                self._finish_voice_recording()
                return
            if not self._speech_detected and elapsed >= (10.0 if self.wake_awaiting_cmd else 14.0):
                if self.recorder is not None:
                    self.recorder.abort()
                    self.recorder = None
                self.listening = False
                if self.wake_mode:
                    self.wake_awaiting_cmd = False
                    self._schedule_wake_restart(120)
                return
            if self._speech_detected and elapsed >= max_chunk_s:
                self._finish_voice_recording()
                return

            self._vad_job = self.root.after(60, self._poll_vad)
        except Exception as exc:
            self.listening = False
            self._log_event("VAD_ERROR", f"_poll_vad error: {exc}")
            self._schedule_wake_restart(300)

    def _wake_watchdog(self) -> None:
        """Self-healing watchdog: only intervenes if Wake mode is truly stalled."""
        try:
            if self.wake_mode and not self.running and not self.listening and not self._pending_restart:
                if self._transcribing:
                    if (time.monotonic() - self._transcribe_started_at) > 15.0:
                        self._transcribing = False
                        self._log_event("WATCHDOG", "Transcription timed out — resuming Wake mode")
                        self._schedule_wake_restart(100)
                elif (time.monotonic() - self._last_chunk_at) > 2.0:
                    self._log_event("WATCHDOG", "Wake mode stalled — auto-resuming listener")
                    self._schedule_wake_restart(100)
        except Exception:
            pass
        self.root.after(1500, self._wake_watchdog)

    def _finish_voice_recording(self) -> None:
        if not self.listening:
            return
        if self._vad_job:
            self.root.after_cancel(self._vad_job)
            self._vad_job = None
        self.listening = False
        self._transcribing = True
        self._transcribe_started_at = time.monotonic()
        was_awaiting = self.wake_awaiting_cmd
        # ALWAYS update bubble & status immediately so it never looks stuck on "Hearing"
        self._set_status("Checking voice…", "Sending clip to Gemini.", BLUE)
        self.bubble.set_state("Checking…", BLUE, show_stop=True, mic_bg=BLUE, mic_text="…")

        wav_path = self.voice_wav_path
        rec = self.recorder
        self.recorder = None
        recorded_bytes = rec.stop_and_save(wav_path) if (rec and wav_path) else 0
        api_key = read_user_env_var("GEMINI_API_KEY") or ""

        def worker() -> None:
            try:
                if wav_path is None or not wav_path.is_file() or recorded_bytes < 1000:
                    self.log_queue.put(("log_ev", f"VOICE_SHORT|Clip too short ({recorded_bytes} bytes)"))
                    self.log_queue.put(("wake_resume", ""))
                    return
                peak, _rms = measure_wav_peak(wav_path)
                if peak < 15:
                    self.log_queue.put(("log_ev", f"VOICE_SILENT|peak={peak}/32767"))
                    self.log_queue.put(("wake_resume", ""))
                    return
                heard, cmds = transcribe_wav_with_gemini(wav_path, api_key)
                if not heard and not cmds:
                    self.log_queue.put(("log_ev", "VOICE_EMPTY|No speech recognized"))
                    self.log_queue.put(("wake_resume", ""))
                    return
                payload = json.dumps({"heard": heard, "commands": cmds, "awaiting": was_awaiting})
                self.log_queue.put(("voice_ok", payload))
            except Exception as exc:
                self.log_queue.put(("voice_err", f"Transcription failed: {exc}"))
            finally:
                self._transcribing = False
                if wav_path and wav_path.exists():
                    wav_path.unlink(missing_ok=True)

        threading.Thread(target=worker, daemon=True).start()

    def _cancel_voice(self) -> None:
        if self._restart_job:
            try:
                self.root.after_cancel(self._restart_job)
            except Exception:
                pass
            self._restart_job = None
        self._pending_restart = False
        if self._vad_job:
            self.root.after_cancel(self._vad_job)
            self._vad_job = None
        if self.recorder is not None:
            self.recorder.abort()
            self.recorder = None
        self.listening = False
        self.voice_btn.configure(text="Speak", bg=SURFACE_2, fg=TEXT, state=tk.NORMAL)
        if not self.wake_mode:
            self.ov_wake_lbl.configure(text="●  Wake: Off", fg=MUTED)
        self.overlay.hide()
        is_dry = self.mode_var.get() == "dry-run"
        self.bubble.set_state("Preview" if is_dry else "Live ready", GREEN if is_dry else AMBER)
        self._set_status(
            "Ready to help" if is_dry else "Ready (Live Control)",
            "Click the mic once for hands-free \"Aris\" wake mode.",
            GREEN if is_dry else AMBER,
        )

    # ── Output Parsing & Execution ──

    def _process_output_line(self, line: str) -> None:
        self._append_raw(line)
        s = line.strip()
        if not s:
            return

        m_disp = RE_DISPLAY_RES.search(s)
        if m_disp:
            self.overlay.set_screen_size(int(m_disp.group(1)), int(m_disp.group(2)))
            self._set_status("Looking at your screen…", "Sending a fresh snapshot to Gemini.", BLUE)
            self.bubble.set_state("Looking…", BLUE, show_stop=True)
            return

        m_frame = RE_FRAME_RES.search(s)
        if m_frame:
            self.overlay.set_frame_size(int(m_frame.group(1)), int(m_frame.group(2)))
            self._set_status("Thinking…", "Planning the next step for you.", BLUE)
            self.bubble.set_state("Thinking…", BLUE, show_stop=True)
            return

        m_int = RE_INTERRUPTED.search(s)
        if m_int:
            self._set_status("Hold still 1.5s…", "Hands off mouse/keyboard so Freefall can act.", AMBER)
            self.bubble.set_state("Hold still 1.5s", AMBER, show_stop=True)
            self._add_card("Paused briefly", "Keep your mouse still for 1.5s so Freefall can start.", AMBER, "⏸")
            self.overlay.show_banner("Hold still 1.5s — Freefall is waiting to start", color=AMBER, auto_hide_ms=6000)
            return

        m_cmd = RE_CMD.search(s)
        if m_cmd:
            action = m_cmd.group(1).lower()
            rest = m_cmd.group(2).strip()
            is_dry = self.mode_var.get() == "dry-run"
            mode_tag = "Would " if is_dry else ""

            if action in ("say", "answer"):
                m_say = RE_SAY.match(rest)
                msg = m_say.group(1) if m_say else rest
                self._add_card("Freefall says", msg, BLUE, "●")
                self.overlay.show_subtitle(ai_text=msg, auto_hide_ms=8000)
                self.bubble.set_state("Replied!", GREEN, show_stop=True)
            elif action == "move":
                m_xy = RE_XY.match(rest)
                if m_xy:
                    x, y = float(m_xy.group(1)), float(m_xy.group(2))
                    sx, sy = self.overlay._map_xy(x, y)
                    threading.Thread(target=smooth_move_mouse, args=(sx, sy, 0.25), daemon=True).start()
                    self._add_card(f"{mode_tag}move pointer", f"Aim at ({int(x)}, {int(y)})", "#38bdf8", "●")
                    self.overlay.show_target("move", x, y, color="#38bdf8", label="Moving here")
            elif action in ("click", "doubleclick", "rightclick"):
                m_xy = RE_XY.match(rest)
                if m_xy:
                    x, y = float(m_xy.group(1)), float(m_xy.group(2))
                    sx, sy = self.overlay._map_xy(x, y)
                    threading.Thread(target=smooth_move_mouse, args=(sx, sy, 0.22), daemon=True).start()
                    self._add_card(f"{mode_tag}{action}", f"Target ({int(x)}, {int(y)})", GREEN, "●")
                    self.overlay.show_target(action, x, y, color=GREEN, label=action.title())
            elif action == "scroll":
                m_sc = RE_SCROLL.match(rest)
                if m_sc:
                    x, y, _dx, dy = (float(v) for v in m_sc.groups())
                    direction = "down" if dy > 0 else "up"
                    self._add_card(f"{mode_tag}scroll {direction}", f"Around ({int(x)}, {int(y)})", AMBER if is_dry else GREEN, "↕")
                    self.overlay.show_target("scroll", x, y, color=AMBER if is_dry else GREEN, label=f"Scroll {direction}", dy=dy)
            elif action == "type":
                self._add_card(f"{mode_tag}type text", rest, AMBER if is_dry else GREEN, "⌨")
                self.overlay.show_banner(f"{mode_tag}type {rest}", color=AMBER if is_dry else GREEN, auto_hide_ms=4500)
            elif action == "done":
                m_say = RE_SAY.match(rest)
                msg = m_say.group(1) if m_say else rest
                self.overlay.show_banner(f"Done: {msg}", color=GREEN, auto_hide_ms=4500)
            return

        m_res = RE_RESULT.search(s)
        if m_res:
            self._add_card("Finished", m_res.group(1), GREEN, "✅")
            return

        if "error" in s.lower() and "no error" not in s.lower():
            self._add_card("Issue", s, RED, "⚠")

    def test_overlay(self) -> None:
        self.overlay.set_enabled(True)
        self.overlay_var.set(True)
        self.overlay.show_banner("On-screen pointer active (click-through!)", color=BLUE, auto_hide_ms=4000)
        self.overlay.show_target("click", self.overlay.frame_w / 2, self.overlay.frame_h / 2, color="#38bdf8", label="Preview target")
        self._add_card("Pointer preview", "Blue target ring shown on screen. Mouse clicks pass right through it.", BLUE, "🎯")

    def run_task(self) -> None:
        task = self.task_input.get("1.0", tk.END).strip()
        if not task:
            messagebox.showinfo(APP_TITLE, "Type a task or click 🎤 Speak first.")
            return
        self._start_freefall(self.provider_var.get().strip(), task, self.mode_var.get())

    def _execute_command_sequence(self, commands: list[str], mode: str, provider: str) -> None:
        """Run 1 or more canonical commands (fast-path locally, fallback to Freefall vision)."""
        if not commands:
            return
        results: list[str] = []
        remaining: list[str] = []
        for idx, cmd in enumerate(commands):
            if mode == "live" and provider != "fake:demo":
                res = try_fast_local_command(cmd)
                if res is not None:
                    results.append(res)
                    if idx < len(commands) - 1:
                        time.sleep(0.28)
                    continue
            remaining.append(cmd)

        if results:
            joined = " → ".join(results)
            self._log_event("FAST", joined)
            self._add_card("Done instantly", joined, GREEN, "⚡")
            self._set_status("Done!", joined, GREEN)
            self.bubble.set_state("Done!", GREEN)
            self.overlay.show_subtitle(ai_text=joined, auto_hide_ms=4200)

        if remaining:
            self._start_freefall(provider, "; ".join(remaining), mode)

    def _start_freefall(self, provider: str, task: str, mode: str, from_voice: bool = False) -> None:
        if self.running:
            return
        if not FREEFALL_PYTHON.is_file():
            messagebox.showerror(APP_TITLE, f"Freefall runtime not found:\n{FREEFALL_PYTHON}")
            return

        # Fast-path local execution (<50ms) for common English commands in Live mode
        if mode == "live" and provider != "fake:demo":
            fast_msg = try_fast_local_command(task)
            if fast_msg is not None:
                self._add_card("You asked (Live • Instant)", task, "#a78bfa", "⚡")
                self._add_card("Done instantly", fast_msg, GREEN, "✅")
                self._set_status("Done! (<50 ms)", fast_msg, GREEN)
                self.bubble.set_state("Done!", GREEN)
                self.overlay.show_banner(fast_msg, color=GREEN, auto_hide_ms=2200)
                return

            # If typed in Hindi/Hinglish (didn't match English fast-path), resolve quickly via Gemini
            if not from_voice:
                api_key = read_user_env_var("GEMINI_API_KEY")
                if api_key and re.search(
                    r"[\u0900-\u097f]|\b(karo|kardo|kar\s+do|kholo|khol|band|neeche|upar|likho|batao|doosra|mera|meri|app\s+ko|pe\s+kya|chalao|roko|chhota|bada)\b",
                    task,
                    re.IGNORECASE,
                ):
                    self._add_card("You asked (Hindi/Hinglish)", task, "#a78bfa", "🌐")
                    self._set_status("Understanding Hindi/Hinglish…", task, BLUE)
                    self.bubble.set_state("Understanding…", BLUE, show_stop=True)

                    def hindi_worker() -> None:
                        try:
                            cmds = translate_typed_hindi_if_needed(task, api_key)
                        except Exception:
                            cmds = [task]
                        self.log_queue.put(("run_cmds", json.dumps({"commands": cmds, "mode": mode, "provider": provider})))

                    threading.Thread(target=hindi_worker, daemon=True).start()
                    return

        key_name = required_key_for_provider(provider)
        if key_name and not read_user_env_var(key_name):
            messagebox.showwarning(APP_TITLE, f"{key_name} is missing.")
            return

        turns = self.turns_var.get().strip() or "3"
        cmd = [str(FREEFALL_PYTHON), "-I", "-B", "-m", "freefall.cli", "run", "--provider", provider, "--text", task, "--max-turns", turns]
        if mode == "live":
            cmd.extend(["--live", "--yes-live"])

        badge = "Live" if mode == "live" else "Preview"
        self._add_card(f"You asked ({badge})", task, "#a78bfa", "🧑")
        self._set_status("Starting…", f"Using {friendly_model_label(provider)}", BLUE)
        self.bubble.set_state("Working…", BLUE, show_stop=True)
        self.overlay.show_banner(f"Freefall: {task}", color=BLUE, auto_hide_ms=10000)
        self._spawn(cmd)

    def run_doctor(self) -> None:
        if self.running:
            return
        self._add_card("Health Check", "Checking screen capture, API key & environment…", BLUE, "🩺")
        self._set_status("Checking health…", "Running Freefall doctor.", BLUE)
        self._spawn([str(FREEFALL_PYTHON), "-I", "-B", "-m", "freefall.cli", "doctor"], is_doctor=True)

    def _spawn(self, cmd: list[str], is_doctor: bool = False) -> None:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        self._set_busy(True)

        def worker() -> None:
            try:
                proc = subprocess.Popen(
                    cmd, cwd=str(WORKSPACE_DIR), env=self._build_env(),
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                self.process = proc
                assert proc.stdout is not None
                lines: list[str] = []
                for line in proc.stdout:
                    lines.append(line)
                    self.log_queue.put(("line", line))
                code = proc.wait()
                if is_doctor:
                    self.log_queue.put(("doctor_done", "".join(lines)))
                self.log_queue.put(("done", str(code)))
            except Exception as exc:
                self.log_queue.put(("line", f"[error] {exc}\n"))
                self.log_queue.put(("done", "1"))
            finally:
                self.process = None

        threading.Thread(target=worker, daemon=True).start()

    def _drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self.log_queue.get_nowait()
                if kind == "hotkey_voice":
                    self.toggle_voice()
                elif kind == "line":
                    self._process_output_line(payload)
                elif kind == "doctor_done":
                    ok_cap = "Screen capture    ok" in payload
                    ok_key = "found in $GEMINI_API_KEY" in payload
                    self._add_card("Health Check Result", f"Screen capture: {'OK' if ok_cap else 'Check'}\nGemini key: {'Connected' if ok_key else 'Missing'}", GREEN if (ok_cap and ok_key) else AMBER, "🩺")
                elif kind == "log_ev":
                    cat, msg = payload.split("|", 1)
                    self._log_event(cat, msg)
                elif kind == "wake_resume":
                    if self.wake_mode and not self.running and not self.listening:
                        self._schedule_wake_restart(160)
                elif kind == "done":
                    code = int(payload)
                    self._set_busy(False)
                    is_dry = self.mode_var.get() == "dry-run"
                    if code == 0:
                        self._set_status("Done! Ready for your next task.", "Say \"Freefall\" anytime while Wake mode is ON.", GREEN)
                        self.bubble.set_state("Preview" if is_dry else "Live ready", GREEN if is_dry else AMBER)
                    elif code < 0 or code == 15:
                        self._set_status("Stopped", "Task was canceled.", MUTED)
                        self.bubble.set_state("Stopped", MUTED)
                        self.overlay.show_banner("Stopped", color=MUTED, auto_hide_ms=2000)
                    else:
                        self._set_status("Finished with an issue", f"Exit code {code} — open technical log.", RED)
                        self.bubble.set_state("Error", RED)
                        self.overlay.show_banner("Something went wrong", color=RED, auto_hide_ms=3500)
                    if self.wake_mode and not self.listening:
                        self._schedule_wake_restart(300)
                elif kind == "mic_test_done":
                    status, msg = payload.split("|", 1)
                    is_ok = status == "OK"
                    self._set_status("Mic test complete", "Audio detected!" if is_ok else "Quiet mic detected.", GREEN if is_ok else AMBER)
                    self.bubble.set_state("Mic OK" if is_ok else "Mic quiet", GREEN if is_ok else AMBER)
                    self._add_card("Microphone Test", msg, GREEN if is_ok else AMBER, "🎤" if is_ok else "🔇")
                elif kind == "run_cmds":
                    data = json.loads(payload)
                    self._execute_command_sequence(data["commands"], data["mode"], data["provider"])
                elif kind == "voice_ok":
                    data = json.loads(payload)
                    heard = data.get("heard", "").strip()
                    cmds = [c for c in data.get("commands", []) if c.strip()]
                    was_awaiting = bool(data.get("awaiting", False))

                    if not was_awaiting and self.require_wake_var.get():
                        woke, rest = extract_after_wake_word(heard)
                        if not woke:
                            # Quietly log ignored background chat without reacting, then immediately resume listening!
                            short = heard if len(heard) <= 55 else heard[:52] + "…"
                            self._log_event("HEARD_IGNORED", f'"{heard}" (no wake word)')
                            self._set_status("Listening for 'Aris'…", f"Ignored: \"{short}\"", MUTED)
                            self.bubble.set_state("Say 'Aris'…", BLUE, show_stop=True, mic_bg=BLUE, mic_text="⏹")
                            if self.wake_mode:
                                self._schedule_wake_restart(180)
                            return
                        if not rest:
                            self.wake_awaiting_cmd = True
                            self._log_event("WAKE", f'"{heard}" -> awaiting command')
                            self._add_card("Wake word heard", "\"Aris\" — listening for your command…", BLUE, "●")
                            if self.wake_mode:
                                self._schedule_wake_restart(100)
                            return
                        cmds = [re.sub(r"\b(?:hey|ok|hi)?\s*(?:aris|aries|aeris|arris)\b", "", c, flags=re.IGNORECASE).strip(" ,;:.!?") for c in cmds]
                        cmds = [c for c in cmds if c] or ([rest] if rest else [])
                        heard = rest

                    self.wake_awaiting_cmd = False
                    display_text = heard or (", ".join(cmds))
                    self._log_event("CMD", f'heard="{display_text}" commands={cmds}')
                    self.task_input.delete("1.0", tk.END)
                    self.task_input.insert("1.0", display_text)
                    if self.autorun_var.get() and cmds:
                        steps_lbl = " → ".join(cmds)
                        self._add_card("Aris heard", f"\"{display_text}\"\nAction: {steps_lbl}", BLUE, "●")
                        self.overlay.show_subtitle(ai_text=steps_lbl, user_text=display_text, auto_hide_ms=4800)
                        self._execute_command_sequence(cmds, self.mode_var.get(), self.provider_var.get().strip())
                        # Resume wake-word listening after fast local commands finish
                        if self.wake_mode and not self.running:
                            self._schedule_wake_restart(260)
                    else:
                        self._add_card("Voice heard", f"\"{display_text}\"\nClick Run to execute.", TEAL, "●")
                        if self.wake_mode:
                            self._schedule_wake_restart(200)
                elif kind == "voice_silent":
                    if self.wake_mode:
                        self._schedule_wake_restart(220)
                    else:
                        self._cancel_voice()
                        self._add_card("Microphone silent", payload, AMBER, "🔇")
                        self.bubble.set_state("Mic silent", AMBER)
                elif kind == "voice_empty":
                    if self.wake_mode:
                        self.wake_awaiting_cmd = False
                        self._schedule_wake_restart(180)
                    else:
                        self._cancel_voice()
                elif kind == "voice_err":
                    self._add_alert("error", "Voice error", payload)
                    self._set_status("Voice issue", payload[:60], RED)
                    if self.wake_mode:
                        self.wake_awaiting_cmd = False
                        self._schedule_wake_restart(1000)
                    else:
                        self._cancel_voice()
                        self._add_card("Voice error", payload, RED, "⚠")
        except queue.Empty:
            pass
        self.root.after(70, self._drain_queue)

    def stop_task(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self._set_status("Stopping…", "Canceling the current task.", AMBER)

    def open_logs(self) -> None:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(RUNS_DIR))

    def _on_close(self) -> None:
        self._cancel_voice()
        if self._hotkey_tid is not None and os.name == "nt":
            try:
                ctypes.windll.user32.PostThreadMessageW(self._hotkey_tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
            except Exception:
                pass
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    FreefallDesktopApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
