"""Alice Backend — preserved automation, voice, wake-word, NLP & Windows helpers.

Never reads, logs, or stores API key values to disk.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import struct
import subprocess
import threading
import time
import tomllib
import urllib.parse
import urllib.request
import wave
import webbrowser
from ctypes import wintypes
from pathlib import Path

if os.name == "nt":
    import winreg

APP_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = APP_DIR.parent
LOGO_DIR = WORKSPACE_DIR / "logo"
RUNS_DIR = WORKSPACE_DIR / "runs"
PREFS_PATH = APP_DIR / "alice_prefs.json"
CONFIG_PATH = Path.home() / ".config" / "freefall" / "config.toml"
FREEFALL_PYTHON = Path(r"C:\Program Files\Freefall\brain\python\python.exe")

APP_NAME = "Alice"
APP_TAGLINE = "Your thoughts. Into action."
DEFAULT_PROVIDER = "gemini:gemini-3.1-flash-lite"

PROVIDER_OPTIONS = [
    "gemini:gemini-3.1-flash-lite",
    "gemini:gemini-2.5-flash",
    "fake:demo",
    "openrouter:anthropic/claude-haiku-5.5",
    "openai:gpt-5-mini",
    "ollama:llava",
]

# Audio settings
SAMPLE_RATE = 16000
CHANNELS = 1
BITS_PER_SAMPLE = 16
MAX_RECORD_SECONDS = 15
VAD_SILENCE_STOP_S = 0.80

# Win32 constants
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_LWIN = 0x5B
VK_LEFT = 0x25
VK_RIGHT = 0x27
VK_UP = 0x26
VK_DOWN = 0x28
VK_HOME = 0x24
VK_END = 0x23
VK_RETURN = 0x0D
VK_BACK = 0x08
VK_ESCAPE = 0x1B
VK_TAB = 0x09
VK_F4 = 0x73
VK_PLUS = 0xBB
VK_MINUS = 0xBD
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_PLAY_PAUSE = 0xB3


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
        u32.SetCursorPos(int(round(sx + (tx - sx) * eased)), int(round(sy + (ty - sy) * eased)))
        time.sleep(duration_s / steps)


def win32_scroll(delta_notches: int) -> None:
    if os.name != "nt":
        return
    cx, cy = win32_get_cursor()
    u32 = ctypes.windll.user32
    sw, sh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
    if cy > int(sh * 0.82) or cy < int(sh * 0.08) or cx < int(sw * 0.08) or cx > int(sw * 0.92):
        smooth_move_mouse(sw // 2, sh // 2, duration_s=0.22)
    direction = 1 if delta_notches > 0 else -1
    for _ in range(abs(int(delta_notches))):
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
    if os.name != "nt" or not text:
        return
    u32 = ctypes.windll.user32
    events = []
    for ch in text:
        code = ord(ch)
        if code == 10:
            d = _INPUT(type=1); d.u.ki = _KEYBDINPUT(VK_RETURN, 0, 0, 0, 0)
            u = _INPUT(type=1); u.u.ki = _KEYBDINPUT(VK_RETURN, 0, KEYEVENTF_KEYUP, 0, 0)
            events.extend([d, u])
            continue
        d = _INPUT(type=1); d.u.ki = _KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0)
        u = _INPUT(type=1); u.u.ki = _KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
        events.extend([d, u])
    arr = (_INPUT * len(events))(*events)
    u32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))


def open_url(url: str) -> None:
    webbrowser.open(url)


def open_windows_app(target: str) -> None:
    os.startfile(target)


# ── Preferences & Startup helpers (never stores API keys) ──

DEFAULT_PREFS: dict = {
    "provider": DEFAULT_PROVIDER,
    "max_turns": "3",
    "require_wake": True,
    "auto_run_voice": True,
    "tts_enabled": True,
    "follow_up_window_s": 12.0,
    "confirm_destructive": True,
    "show_floating": True,
    "show_overlay": True,
    "always_on_top": False,
    "sidebar_collapsed": False,
    "floating_opacity": 0.94,
}


def load_prefs() -> dict:
    prefs = DEFAULT_PREFS.copy()
    try:
        if PREFS_PATH.is_file():
            data = json.loads(PREFS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                prefs.update({k: v for k, v in data.items() if k in DEFAULT_PREFS})
    except Exception:
        pass
    if "provider" not in prefs or not prefs["provider"]:
        prefs["provider"] = load_configured_provider()
    return prefs


def save_prefs(prefs: dict) -> None:
    try:
        safe = {k: prefs.get(k, DEFAULT_PREFS[k]) for k in DEFAULT_PREFS}
        PREFS_PATH.write_text(json.dumps(safe, indent=2), encoding="utf-8")
    except Exception:
        pass


def startup_shortcut_path() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/Alice.lnk"


def is_startup_enabled() -> bool:
    return os.name == "nt" and startup_shortcut_path().is_file()


def set_startup_enabled(enabled: bool) -> bool:
    if os.name != "nt":
        return False
    lnk = startup_shortcut_path()
    if not enabled:
        try:
            lnk.unlink(missing_ok=True)
            return True
        except Exception:
            return False
    try:
        ico = LOGO_DIR / "alice.ico"
        ps = (
            f"$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{str(lnk)}'); "
            f"$s.TargetPath = 'C:\\Python314\\pythonw.exe'; "
            f"$s.Arguments = '\"{str(APP_DIR / 'alice_app.py')}\"'; "
            f"$s.WorkingDirectory = '{str(WORKSPACE_DIR)}'; "
            f"$s.Description = 'Alice — {APP_TAGLINE}'; "
            f"$s.IconLocation = '{str(ico)},0'; "
            f"$s.Save()"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=6)
        return lnk.is_file()
    except Exception:
        return False


# ── Env / provider helpers ──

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
    if ":" in provider:
        vendor, model = provider.split(":", 1)
        return f"{vendor.title()} · {model}"
    return provider


# ── Installed Windows app index & open/close ──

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

PROTECTED_PROCESSES = {
    "explorer", "dwm", "csrss", "winlogon", "services", "lsass", "smss",
    "system", "idle", "svchost", "registry", "fontdrvhost", "wininit",
}

APP_PROCESS_ALIASES: dict[str, list[str]] = {
    "chrome": ["chrome"], "google chrome": ["chrome"],
    "edge": ["msedge"], "microsoft edge": ["msedge"],
    "firefox": ["firefox"], "brave": ["brave"],
    "vs code": ["code"], "vscode": ["code"], "code": ["code"],
    "notepad": ["notepad"], "calculator": ["calculatorapp", "calc"], "calc": ["calculatorapp", "calc"],
    "settings": ["systemsettings"], "paint": ["mspaint"],
    "word": ["winword"], "excel": ["excel"], "powerpoint": ["powerpnt"],
    "spotify": ["spotify"], "discord": ["discord"], "telegram": ["telegram"],
    "whatsapp": ["whatsapp"], "instagram": ["instagram"], "vlc": ["vlc"],
    "steam": ["steam"], "zoom": ["zoom"], "teams": ["ms-teams", "teams"], "slack": ["slack"],
    "obs": ["obs64"], "terminal": ["windowsterminal"], "cmd": ["cmd"], "powershell": ["powershell", "pwsh"],
    "task manager": ["taskmgr"], "photos": ["microsoft.photos", "photos"],
    "camera": ["windowscamera"], "store": ["winstore.app"], "microsoft store": ["winstore.app"],
}

_APP_INDEX_LOCK = threading.Lock()
_START_MENU_APPS: dict[str, str] = {}
_UWP_APPS: dict[str, str] = {}
_APP_INDEX_LOADED = False


def load_installed_apps_index() -> None:
    global _APP_INDEX_LOADED
    if _APP_INDEX_LOADED:
        return
    sm: dict[str, str] = {}
    uwp: dict[str, str] = {}
    if os.name == "nt":
        for root in (
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        ):
            if root.is_dir():
                for lnk in root.rglob("*.lnk"):
                    key = lnk.stem.strip().lower()
                    if key and "uninstall" not in key:
                        sm.setdefault(key, str(lnk))
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=8, creationflags=subprocess.CREATE_NO_WINDOW,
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
        _START_MENU_APPS.clear(); _START_MENU_APPS.update(sm)
        _UWP_APPS.clear(); _UWP_APPS.update(uwp)
        _APP_INDEX_LOADED = True


def get_app_index_count() -> int:
    with _APP_INDEX_LOCK:
        return len(_START_MENU_APPS) + len(_UWP_APPS)


def open_any_windows_app(name: str) -> str | None:
    q = name.strip().lower()
    if not q:
        return None
    if not _APP_INDEX_LOADED:
        load_installed_apps_index()
    with _APP_INDEX_LOCK:
        if q in _START_MENU_APPS:
            open_windows_app(_START_MENU_APPS[q])
            return f"Opened {name.strip().title()}."
        if q in _UWP_APPS:
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{_UWP_APPS[q]}"])
            return f"Opened {name.strip().title()}."
        sm_matches = sorted((k for k in _START_MENU_APPS if q in k), key=len)
        if sm_matches:
            open_windows_app(_START_MENU_APPS[sm_matches[0]])
            return f"Opened {sm_matches[0].title()}."
        uwp_matches = sorted((k for k in _UWP_APPS if q in k), key=len)
        if uwp_matches:
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{_UWP_APPS[uwp_matches[0]]}"])
            return f"Opened {uwp_matches[0].title()}."
    return None


def get_foreground_window_title() -> str:
    if os.name != "nt":
        return ""
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        length = u32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        u32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value
    except Exception:
        return ""


def close_any_windows_app(name: str) -> str | None:
    q = name.strip().lower()
    if not q or os.name != "nt":
        return None
    # If target is a known website (like YouTube) and the foreground browser tab matches, close that tab cleanly!
    if q in KNOWN_SITES:
        fg_title = get_foreground_window_title().lower()
        if q in fg_title:
            win32_hotkey(VK_CONTROL, _vk("W"))
            return f"Closed the {name.strip().title()} tab."
    candidates = [c for c in APP_PROCESS_ALIASES.get(q, [re.sub(r"[^a-z0-9._-]", "", q)]) if c and c not in PROTECTED_PROCESSES]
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
        f"($_.MainWindowHandle -ne 0 -and $_.MainWindowTitle.ToLower().Contains($q))) }}; "
        f"foreach ($p in $procs) {{ if ($p.MainWindowHandle -ne 0) {{ if ($p.CloseMainWindow()) {{ $closed += $p.ProcessName }} }} }}; "
        f"if ($closed.Count -eq 0 -and $procs.Count -gt 0) {{ foreach ($p in $procs) {{ if ($cands -contains $p.ProcessName.ToLower()) {{ Stop-Process -Id $p.Id -ErrorAction SilentlyContinue; $closed += $p.ProcessName }} }} }}; "
        f"($closed | Select-Object -Unique) -join ','"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=6, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return f"Closed {name.strip().title()}." if (res.stdout or "").strip() else f"{name.strip().title()} isn't open."
    except Exception:
        return None


def is_destructive_command(cmd: str) -> str | None:
    """Return human-readable approval reason if command warrants confirmation."""
    t = cmd.strip().lower()
    if re.search(r"\b(delete|remove|erase|format|uninstall|shutdown|restart\s+pc|empty\s+recycle)\b", t):
        return f"This action may permanently modify or delete data:\n“{cmd}”"
    if re.match(r"^(?:please\s+)?(?:send\s+(?:this\s+)?(?:email|message|mail|text)|pay|purchase|buy)\b", t):
        return f"This action sends a message or makes a change externally:\n“{cmd}”"
    # Closing a browser tab for a known website is easily reversible (Ctrl+Shift+T), so skip approval popup for those
    m_close = re.match(r"^(?:please\s+)?(?:close|quit|exit|kill|shut\s+down)\s+(.+)$", t)
    if m_close:
        target = re.sub(r"^(?:the|my|this|current)\s+", "", m_close.group(1).strip())
        if target in ("tab", "youtube tab", "google tab") or target in KNOWN_SITES:
            return None
        return f"Close application or window?\n“{cmd}”"
    return None


def try_fast_local_command(task: str) -> str | None:
    raw = task.strip()
    t = raw.lower().strip(" .!?")

    # Typing / writing
    m_type = re.match(r"^(?:please\s+)?(?:type|write)\s+(.+)$", raw, re.IGNORECASE)
    if m_type:
        content = m_type.group(1).strip()
        if len(content) >= 2 and content[0] == content[-1] and content[0] in ('"', "'"):
            content = content[1:-1]
        if content:
            win32_type_unicode(content)
            preview = content if len(content) <= 45 else content[:42] + "…"
            return f'Typed: "{preview}"'

    # Search YouTube / Google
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

    # Open websites & any installed Windows app
    m_open = re.match(r"^(?:please\s+)?(?:open|launch|start|go\s+to)\s+(.+)$", t)
    if m_open:
        target = re.sub(r"^(?:the|my)\s+", "", m_open.group(1).strip())
        target = re.sub(r"\s+(?:app|application|program|website|site|page)$", "", target)
        if target in KNOWN_APPS:
            open_windows_app(KNOWN_APPS[target]); return f"Opened {target.title()}."
        if target in KNOWN_SITES:
            open_url(KNOWN_SITES[target]); return f"Opened {target.title()}."
        any_app = open_any_windows_app(target)
        if any_app is not None:
            return any_app
        if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?", target):
            open_url(f"https://{target}"); return f"Opened {target}."

    # Close any Windows app by name
    m_close = re.match(r"^(?:please\s+)?(?:close|quit|exit|kill|shut\s+down)\s+(.+)$", t)
    if m_close:
        target = re.sub(r"^(?:the|my|this|current)\s+", "", m_close.group(1).strip())
        target = re.sub(r"\s+(?:app|application|program)$", "", target)
        if target not in ("tab", "window", "app", "screen", "browser"):
            res = close_any_windows_app(target)
            if res is not None:
                return res

    # Window & tab management
    if re.fullmatch(r"(?:please\s+)?(?:minimize|minimise)(?:\s+(?:my|this|the|current))?(?:\s+(?:tab|window|app|screen|browser))?", t):
        sw, _ = get_screen_center(); smooth_move_mouse(int(sw * 1.72), 20, 0.25)
        win32_hotkey(VK_LWIN, VK_DOWN); return "Minimized active window."
    if re.fullmatch(r"(?:please\s+)?(?:minimize|minimise)\s+all|show\s+(?:the\s+)?desktop", t):
        sw, sh = get_screen_center(); smooth_move_mouse(sw * 2 - 6, sh * 2 - 6, 0.25)
        win32_hotkey(VK_LWIN, _vk("D")); return "Toggled desktop view."
    if re.fullmatch(r"(?:please\s+)?(?:maximize|maximise|full\s*screen)(?:\s+(?:my|this|the|current))?(?:\s+(?:tab|window|app|browser))?", t):
        sw, _ = get_screen_center(); smooth_move_mouse(int(sw * 1.82), 20, 0.25)
        win32_hotkey(VK_LWIN, VK_UP); return "Maximized active window."
    if re.fullmatch(r"(?:please\s+)?close(?:\s+(?:my|this|the|current))?\s+tab", t):
        win32_hotkey(VK_CONTROL, _vk("W")); return "Closed current tab."
    if re.fullmatch(r"(?:please\s+)?(?:reopen|restore|undo\s+close)(?:\s+(?:the|last|closed))?\s+tab", t):
        win32_hotkey(VK_CONTROL, VK_SHIFT, _vk("T")); return "Reopened last closed tab."
    if re.fullmatch(r"(?:please\s+)?(?:open\s+)?(?:a\s+)?new\s+tab", t):
        win32_hotkey(VK_CONTROL, _vk("T")); return "Opened a new tab."
    if re.fullmatch(r"(?:please\s+)?close(?:\s+(?:my|this|the|current))?\s+(?:window|app)", t):
        if os.name == "nt":
            try:
                fg = ctypes.windll.user32.GetForegroundWindow()
                fg_pid = wintypes.DWORD(0)
                ctypes.windll.user32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid))
                if int(fg_pid.value) == os.getpid():
                    return "Kept Alice running (use the window X button to exit)."
            except Exception:
                pass
        sw, _ = get_screen_center(); smooth_move_mouse(int(sw * 1.94), 20, 0.25)
        win32_hotkey(VK_MENU, VK_F4); return "Closed active window."
    if re.fullmatch(r"(?:please\s+)?(?:switch|next)\s+tab", t):
        win32_hotkey(VK_CONTROL, VK_TAB); return "Switched to next tab."
    if re.fullmatch(r"(?:please\s+)?(?:previous|prev|last)\s+tab", t):
        win32_hotkey(VK_CONTROL, VK_SHIFT, VK_TAB); return "Switched to previous tab."
    m_tn = re.fullmatch(r"(?:please\s+)?(?:switch|go)\s+to\s+tab\s+([1-9])", t)
    if m_tn:
        win32_hotkey(VK_CONTROL, ord(m_tn.group(1))); return f"Switched to tab {m_tn.group(1)}."
    if re.fullmatch(r"(?:please\s+)?(?:switch|next)\s+(?:window|app)", t):
        win32_hotkey(VK_MENU, VK_TAB); return "Switched window."
    if re.fullmatch(r"(?:please\s+)?(?:refresh|reload)(?:\s+(?:the\s+)?(?:page|tab))?", t):
        win32_hotkey(VK_CONTROL, _vk("R")); return "Refreshed page."
    if re.fullmatch(r"(?:please\s+)?zoom\s+in", t):
        win32_hotkey(VK_CONTROL, VK_PLUS); return "Zoomed in."
    if re.fullmatch(r"(?:please\s+)?zoom\s+out", t):
        win32_hotkey(VK_CONTROL, VK_MINUS); return "Zoomed out."
    if re.fullmatch(r"(?:please\s+)?reset\s+zoom", t):
        win32_hotkey(VK_CONTROL, ord("0")); return "Reset zoom."

    # Scroll & nav
    if re.fullmatch(r"(?:please\s+)?scroll\s+(?:way\s+|a\s+lot\s+)?down(?:\s+(?:the\s+)?page|\s+slightly|\s+a\s+bit|\s+more)?", t):
        win32_scroll(-10 if ("way" in t or "lot" in t) else (-3 if ("slightly" in t or "bit" in t) else -6))
        return "Scrolled down."
    if re.fullmatch(r"(?:please\s+)?scroll\s+(?:way\s+|a\s+lot\s+)?up(?:\s+(?:the\s+)?page|\s+slightly|\s+a\s+bit|\s+more)?", t):
        win32_scroll(10 if ("way" in t or "lot" in t) else (3 if ("slightly" in t or "bit" in t) else 6))
        return "Scrolled up."
    if re.fullmatch(r"(?:scroll|go)\s+(?:to\s+)?(?:the\s+)?top", t):
        win32_hotkey(VK_CONTROL, VK_HOME); return "Jumped to the top."
    if re.fullmatch(r"(?:scroll|go)\s+(?:to\s+)?(?:the\s+)?bottom", t):
        win32_hotkey(VK_CONTROL, VK_END); return "Jumped to the bottom."
    if re.fullmatch(r"(?:go\s+)?back", t):
        win32_hotkey(VK_MENU, VK_LEFT); return "Navigated back."
    if re.fullmatch(r"(?:go\s+)?forward", t):
        win32_hotkey(VK_MENU, VK_RIGHT); return "Navigated forward."

    # Editing & media
    for pat, vks, msg in [
        (r"(?:please\s+)?copy(?:\s+that|\s+this)?", (VK_CONTROL, _vk("C")), "Copied."),
        (r"(?:please\s+)?paste(?:\s+it|\s+that)?", (VK_CONTROL, _vk("V")), "Pasted."),
        (r"(?:please\s+)?cut(?:\s+that|\s+this)?", (VK_CONTROL, _vk("X")), "Cut."),
        (r"(?:please\s+)?undo", (VK_CONTROL, _vk("Z")), "Undid last action."),
        (r"(?:please\s+)?redo", (VK_CONTROL, _vk("Y")), "Redid last action."),
        (r"(?:please\s+)?select\s+all", (VK_CONTROL, _vk("A")), "Selected all."),
        (r"(?:please\s+)?save(?:\s+(?:this|the\s+file))?", (VK_CONTROL, _vk("S")), "Saved."),
    ]:
        if re.fullmatch(pat, t):
            win32_hotkey(*vks); return msg
    if re.fullmatch(r"(?:press\s+)?enter", t):
        win32_tap_vk(VK_RETURN); return "Pressed Enter."
    if re.fullmatch(r"(?:press\s+)?backspace", t):
        win32_tap_vk(VK_BACK); return "Pressed Backspace."
    if re.fullmatch(r"(?:press\s+)?escape", t):
        win32_tap_vk(VK_ESCAPE); return "Pressed Escape."
    if re.fullmatch(r"(?:play|pause|resume)(?:\s+music|\s+video)?", t):
        win32_tap_vk(VK_MEDIA_PLAY_PAUSE); return "Toggled play/pause."
    if re.fullmatch(r"(?:mute|unmute)(?:\s+audio|\s+sound|\s+volume)?", t):
        win32_tap_vk(VK_VOLUME_MUTE); return "Toggled mute."
    if re.fullmatch(r"(?:turn\s+)?volume\s+up", t):
        for _ in range(3):
            win32_tap_vk(VK_VOLUME_UP)
        return "Turned volume up."
    if re.fullmatch(r"(?:turn\s+)?volume\s+down", t):
        for _ in range(3):
            win32_tap_vk(VK_VOLUME_DOWN)
        return "Turned volume down."
    return None


# ── Wake word & trigger keywords ──

WAKE_WORD_RE = re.compile(
    r"^\s*(?:hey|hi|ok|okay|hello|yo|arey|sun|suno)?[\s,.:!?-]*"
    r"(?:alice|alys|alis|alise|ellice|ellis|एलिस|अलिस|ऐलिस)"
    r"[\s,.:!?-]*(.*)$",
    re.IGNORECASE,
)

TRIGGER_KEYWORD_RE = re.compile(
    r"[\s,;:.!?]*(?:stop|go|execute|run it|do it|send it|over|now please)[\s.!?,]*$",
    re.IGNORECASE,
)


def extract_after_wake_word(text: str) -> tuple[bool, str]:
    m = WAKE_WORD_RE.match(text.strip())
    if m:
        return True, m.group(1).strip(" ,;:.!?")
    low = text.lower()
    for token in ("alice", "alys", "alis", "alise", "एलिस", "अलिस", "ऐलिस"):
        if token in low:
            cleaned = re.sub(re.escape(token), "", text, flags=re.IGNORECASE).strip(" ,;:.!?")
            return True, cleaned
    return False, ""


def strip_trigger_keyword(text: str) -> str:
    cleaned = text.strip()
    stripped = TRIGGER_KEYWORD_RE.sub("", cleaned).strip(" ,;:.!?")
    return stripped if stripped else cleaned.strip(" ,;:.!?")


# ── Audio recording (direct WinMM waveIn, auto-skips muted mics) ──

PS_MIC_STATUS = r"""
$code = @'
using System;
using System.Runtime.InteropServices;
public class AliceMicInfo {
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] private class MMDeviceEnumerator {}
    [Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceEnumerator { int EnumAudioEndpoints(int d, int s, out IMMDeviceCollection c); int GetDefaultAudioEndpoint(int d, int r, out IMMDevice e); }
    [Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceCollection { int GetCount(out uint c); int Item(uint i, out IMMDevice d); }
    [Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDevice { int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o); int OpenPropertyStore(int a, out IPropertyStore ps); int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id); }
    [Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IPropertyStore { int GetCount(out uint c); int GetAt(uint i, out PROPERTYKEY k); int GetValue(ref PROPERTYKEY k, out PROPVARIANT v); }
    [StructLayout(LayoutKind.Sequential)] private struct PROPERTYKEY { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Explicit)] private struct PROPVARIANT { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr pwszVal; }
    [Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioEndpointVolume {
        int A(IntPtr p); int B(IntPtr p); int C(out uint c);
        int D(float f, ref Guid g); int E(float f, ref Guid g); int F(out float f); int G(out float f);
        int H(uint n, float f, ref Guid g); int I(uint n, float f, ref Guid g); int J(uint n, out float f); int K(uint n, out float f);
        int SetMute([MarshalAs(UnmanagedType.Bool)] bool b, ref Guid g); int GetMute([MarshalAs(UnmanagedType.Bool)] out bool b);
    }
    public static void Print() {
        var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        IMMDeviceCollection col; en.EnumAudioEndpoints(1, 1, out col);
        uint count; col.GetCount(out count);
        Guid IID = typeof(IAudioEndpointVolume).GUID;
        var PKEY = new PROPERTYKEY { fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), pid = 14 };
        for (uint i = 0; i < count; i++) {
            IMMDevice dev; col.Item(i, out dev);
            IPropertyStore ps; dev.OpenPropertyStore(0, out ps);
            PROPVARIANT pv; ps.GetValue(ref PKEY, out pv);
            string name = pv.pwszVal != IntPtr.Zero ? Marshal.PtrToStringUni(pv.pwszVal) : "";
            object o; dev.Activate(ref IID, 23, IntPtr.Zero, out o);
            bool muted; ((IAudioEndpointVolume)o).GetMute(out muted);
            Console.WriteLine((muted ? "MUTED|" : "LIVE|") + name);
        }
    }
}
'@
Add-Type -TypeDefinition $code
[AliceMicInfo]::Print()
"""


class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("vDriverVersion", wintypes.DWORD),
        ("szPname", wintypes.WCHAR * 32), ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD), ("wReserved1", wintypes.WORD),
    ]


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD), ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD), ("cbSize", wintypes.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD), ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD), ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t),
    ]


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
            capture_output=True, text=True, timeout=6, creationflags=subprocess.CREATE_NO_WINDOW,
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
    unmuted = [(i, n) for i, n in devices if not any(n.lower().startswith(p) for p in muted_prefixes if p)]
    pool = unmuted or devices
    for i, n in pool:
        if "microphone array" in n.lower() or "intel" in n.lower():
            return i
    return pool[0][0]


class WaveInRecorder:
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
        ba = CHANNELS * (BITS_PER_SAMPLE // 8)
        fmt = WAVEFORMATEX(1, CHANNELS, SAMPLE_RATE, SAMPLE_RATE * ba, ba, BITS_PER_SAMPLE, 0)
        rc = int(winmm.waveInOpen(ctypes.byref(self.hwi), self.device_id, ctypes.byref(fmt), 0, 0, 0))
        if rc != 0:
            return rc
        buf_len = SAMPLE_RATE * ba * self.max_seconds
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
        if not self.active or self.buf is None or self.hdr is None:
            return 0
        rec = int(self.hdr.dwBytesRecorded)
        start = self._last_read_byte
        if rec - start < 2:
            return 0
        end = start + ((rec - start) // 2) * 2
        self._last_read_byte = end
        raw = self.buf.raw[start:end]
        return max((abs(s) for s in struct.unpack(f"<{len(raw) // 2}h", raw)), default=0)

    def stop_and_save(self, wav_path: Path) -> int:
        if not self.active or self.buf is None or self.hdr is None:
            return 0
        winmm = ctypes.windll.winmm
        winmm.waveInStop(self.hwi)
        winmm.waveInReset(self.hwi)
        rec = int(self.hdr.dwBytesRecorded)
        raw = self.buf.raw[:rec]
        winmm.waveInUnprepareHeader(self.hwi, ctypes.byref(self.hdr), ctypes.sizeof(self.hdr))
        winmm.waveInClose(self.hwi)
        self.active = False
        if rec >= 2:
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(CHANNELS); wf.setsampwidth(BITS_PER_SAMPLE // 8)
                wf.setframerate(SAMPLE_RATE); wf.writeframes(raw[: (rec // 2) * 2])
        return rec

    def abort(self) -> None:
        if not self.active:
            return
        winmm = ctypes.windll.winmm
        try:
            winmm.waveInStop(self.hwi); winmm.waveInReset(self.hwi)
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
    return max(abs(s) for s in samples), round((sum(s * s for s in samples) / len(samples)) ** 0.5, 1)


def parse_voice_intent_json(raw_text: str) -> tuple[str, list[str], str]:
    s = raw_text.strip()
    if not s or s == "__EMPTY__":
        return "", [], ""
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.IGNORECASE).strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            heard = str(obj.get("heard") or "").strip()
            reply = str(obj.get("reply") or "").strip()
            cmds_raw = obj.get("commands") or []
            if isinstance(cmds_raw, str):
                cmds_raw = [cmds_raw]
            cmds = [strip_trigger_keyword(str(c)) for c in cmds_raw if str(c).strip()]
            return heard, cmds, reply
    except Exception:
        pass
    clean = strip_trigger_keyword(s)
    return s, ([clean] if clean else []), ""


def transcribe_wav_with_gemini(wav_path: Path, api_key: str, context_text: str = "") -> tuple[str, list[str], str]:
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    if len(raw) >= 4:
        samples = struct.unpack(f"<{len(raw) // 2}h", raw[: (len(raw) // 2) * 2])
        down = samples[::2]
        buf_path = wav_path.with_suffix(".8k.wav")
        with wave.open(str(buf_path), "wb") as out:
            out.setnchannels(1); out.setsampwidth(2)
            out.setframerate(SAMPLE_RATE // 2)
            out.writeframes(struct.pack(f"<{len(down)}h", *down))
        audio_bytes = buf_path.read_bytes()
        buf_path.unlink(missing_ok=True)
    else:
        audio_bytes = wav_path.read_bytes()

    audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
    ctx_block = f"\nRecent conversation:\n{context_text}\n" if context_text else ""
    prompt = (
        "Listen to the user's voice (English, Hindi, or Hinglish/mixed). "
        "IMPORTANT: Always keep the wake word 'Alice' verbatim in 'heard' if spoken. "
        'Return ONLY valid JSON: {"heard": "<exact words>", "reply": "<brief natural confirmation or answer>", "commands": ["<english command>", ...]}. '
        'If no intelligible speech, return {"heard":"","reply":"","commands":[]}. '
        "If the user is just thanking/greeting (e.g. 'thank you', 'hello'), leave commands empty and put a warm brief reply. "
        "Split multi-step commands joined by 'aur', 'and', 'phir' into separate array items. "
        "Canonical forms: scroll down | scroll up | scroll to top | scroll to bottom | "
        "minimize window | maximize window | show desktop | close tab | new tab | reopen tab | "
        "switch tab | previous tab | go to tab <1-9> | close window | switch window | refresh | "
        "zoom in | zoom out | reset zoom | go back | go forward | copy | paste | cut | undo | redo | "
        "select all | save | enter | backspace | escape | play | pause | mute | volume up | volume down | "
        "open <app/site> | close <app> | search youtube for <q> | search google for <q> | type <text>."
        + ctx_block
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "audio/wav", "data": audio_b64}}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 150, "responseMimeType": "application/json"},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=14) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return parse_voice_intent_json(" ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip())


def translate_typed_hindi_if_needed(task: str, api_key: str, context_text: str = "") -> list[str]:
    ctx_block = f"\nRecent conversation:\n{context_text}\n" if context_text else ""
    prompt = (
        "Convert this user command (English, Hindi, or Hinglish) into 1 or more canonical English commands. "
        "Split multi-step commands joined by 'aur', 'and', 'phir' into separate array items. "
        'Return ONLY JSON: {"commands": ["..."]}. '
        "Example: 'minimize kar do app ko aur doosra app kholo' -> {\"commands\":[\"minimize window\",\"switch window\"]}.\n"
        f"{ctx_block}Command: {task}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 90, "responseMimeType": "application/json"},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    _, cmds, _ = parse_voice_intent_json(" ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip())
    return cmds or [task]
