"""Alice — Modern Desktop AI Assistant ("Your thoughts. Into action.").

Architecture:
- alice_backend.py : Preserved voice, wake-word, Hindi/English NLP, Win32 automation & prefs.
- alice_icons.py   : Lucide-style vector icons, rounded drawing primitives & animated Alice logo.
- alice_app.py     : Main dashboard, collapsible sidebar, Activity History, Settings,
                     Floating Assistant (with inline command input) & Subtitle Overlay.

Zero extra pip dependencies — pure Python standard library + Tkinter + Win32 ctypes.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

import alice_backend as ab
from alice_engine import (
    ConversationMemory,
    StructuredLogger,
    VoiceState,
    VoiceStateMachine,
    WindowsTTS,
    validate_tool_call,
)
from alice_icons import (
    ACCENT_BLUE,
    AnimatedAliceLogo,
    BG_CARD,
    BG_HOVER,
    BG_MAIN,
    BG_SECONDARY,
    BORDER,
    ERROR,
    ERROR_BG,
    FONT_FAMILY,
    IconButton,
    PRIMARY_BLUE,
    SUCCESS,
    SUCCESS_BG,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TRANSPARENT_KEY,
    WARNING,
    WARNING_BG,
    apply_win11_window_style,
    draw_lucide_icon,
    draw_rounded_rect,
)

# Win32 overlay / hotkey constants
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
HOTKEY_ID = 0xA11CE

# Output regexes for Freefall CLI
RE_DISPLAY_RES = re.compile(r"display\s+\d+\s+(\d+)x(\d+)\s+px")
RE_FRAME_RES = re.compile(r"frame\s+#\d+.*?(\d+)x(\d+),\s+\d+\s+KB")
RE_CMD = re.compile(r"cmd\s+\d+\.\d+\s+(\w+)\s*(.*)")
RE_SAY = re.compile(r'^"(.*)"$')
RE_XY = re.compile(r"^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
RE_SCROLL = re.compile(r"^(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
RE_RESULT = re.compile(r"result:\s+(.+)")
RE_INTERRUPTED = re.compile(r"interrupted:\s+(.+)")

if os.name == "nt":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


class ScreenOverlay:
    """Click-through HUD: target rings, scroll arrows & white/black outlined subtitles."""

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
            self.win, width=self.screen_w, height=self.screen_h,
            bg=TRANSPARENT_KEY, highlightthickness=0, bd=0,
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

    def map_xy(self, x: float, y: float) -> tuple[int, int]:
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

    def _draw_outlined_text(self, x: int, y: int, text: str, font: tuple, fill: str, width: int) -> None:
        t = 2
        for dx, dy in ((-t, 0), (t, 0), (0, -t), (0, t), (-t, -t), (t, -t), (-t, t), (t, t)):
            self.canvas.create_text(
                x + dx, y + dy, text=text, font=font, fill="#000000",
                justify=tk.CENTER, width=width, anchor="s", tags="subtitle",
            )
        self.canvas.create_text(
            x, y, text=text, font=font, fill=fill,
            justify=tk.CENTER, width=width, anchor="s", tags="subtitle",
        )

    def show_subtitle(self, ai_text: str = "", user_text: str = "", auto_hide_ms: int = 5200) -> None:
        if not self.enabled:
            return
        self._ensure_shown()
        self.canvas.delete("subtitle")
        cx = self.screen_w // 2
        base_y = self.screen_h - 134
        max_w = max(500, int(self.screen_w * 0.76))
        if ai_text:
            clean = ai_text if len(ai_text) <= 220 else ai_text[:217] + "…"
            self._draw_outlined_text(cx, base_y, clean, (FONT_FAMILY, 16, "bold"), "#FFFFFF", max_w)
            if user_text:
                cu = user_text if len(user_text) <= 120 else user_text[:117] + "…"
                self._draw_outlined_text(cx, base_y - 40, f"You: {cu}", (FONT_FAMILY, 12, "bold"), "#DBEAFE", max_w)
        elif user_text:
            cu = user_text if len(user_text) <= 180 else user_text[:177] + "…"
            self._draw_outlined_text(cx, base_y, f"You: {cu}", (FONT_FAMILY, 15, "bold"), "#FFFFFF", max_w)
        self._schedule_clear(auto_hide_ms)

    def show_target(self, action: str, fx: float, fy: float, color: str = PRIMARY_BLUE, label: str = "", dy: float = 0) -> None:
        if not self.enabled:
            return
        self._ensure_shown()
        sx, sy = self.map_xy(fx, fy)
        self.canvas.delete("target")
        r = 24
        self.canvas.create_oval(sx - r, sy - r, sx + r, sy + r, outline=color, width=2.5, tags="target")
        self.canvas.create_oval(sx - 5, sy - 5, sx + 5, sy + 5, fill=color, outline="#FFFFFF", width=1, tags="target")
        if action == "scroll" and dy != 0:
            d = 1 if dy > 0 else -1
            self.canvas.create_line(sx, sy + 28 * d, sx, sy + 62 * d, fill=ACCENT_BLUE, width=3.5, arrow=tk.LAST, tags="target")
        badge = label or action.title()
        tx = min(max(sx + 32, 80), self.screen_w - 180)
        ty = min(max(sy - 26, 70), self.screen_h - 40)
        draw_rounded_rect(self.canvas, tx - 8, ty - 13, tx + len(badge) * 8 + 14, ty + 13, r=8, fill=BG_CARD, outline=color, width=1.2, tags="target")
        self.canvas.create_text(tx, ty, text=badge, font=(FONT_FAMILY, 9, "bold"), fill=TEXT_PRIMARY, anchor="w", tags="target")
        if action in ("click", "doubleclick", "rightclick"):
            self._animate_ripple(sx, sy, color, 0)
        self._schedule_clear(4800)

    def _animate_ripple(self, sx: int, sy: int, color: str, step: int) -> None:
        if self._pulse_job:
            self.master.after_cancel(self._pulse_job)
        self.canvas.delete("ripple")
        if step > 7 or not self.enabled or self.win.state() == "withdrawn":
            return
        r = 18 + step * 7
        self.canvas.create_oval(sx - r, sy - r, sx + r, sy + r, outline=color, width=max(1, 3 - step // 3), tags="ripple")
        self._pulse_job = self.master.after(45, lambda: self._animate_ripple(sx, sy, color, step + 1))

    def hide(self) -> None:
        for job in (self._clear_job, self._pulse_job):
            if job:
                try:
                    self.master.after_cancel(job)
                except Exception:
                    pass
        self._clear_job = None
        self._pulse_job = None
        self.canvas.delete("all")
        self.win.withdraw()


class AudioWaveform(tk.Canvas):
    """Smooth blue multi-bar waveform for voice listening & processing states."""

    def __init__(self, master: tk.Misc, width: int = 86, height: int = 26, bars: int = 9, bg: str = BG_CARD) -> None:
        super().__init__(master, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self.w = width
        self.h = height
        self.n = bars
        self._mode = "idle"
        self._level = 0.0
        self._target = 0.0
        self._phase = 0.0
        self._bars = [0.08] * bars
        self._tick()

    def set_mode(self, mode: str) -> None:
        self._mode = mode

    def push_level(self, lvl: float) -> None:
        v = max(0.0, min(1.0, lvl))
        if v > self._target:
            self._target = v
        if v > 0.1:
            self._mode = "listening"

    def _tick(self) -> None:
        if not self.winfo_exists():
            return
        self._phase += 0.25
        if self._target > self._level:
            self._level = self._level * 0.35 + self._target * 0.65
        else:
            self._level = self._level * 0.72 + self._target * 0.28
        self._target *= 0.80

        env = [0.40, 0.62, 0.85, 1.0, 0.92, 1.0, 0.84, 0.60, 0.38][: self.n]
        for i in range(self.n):
            if self._mode == "listening":
                r = 0.55 + 0.45 * math.sin(self._phase * 1.9 + i * 0.85)
                t = max(0.14, min(1.0, self._level * env[i] * r + 0.10 * r))
                self._bars[i] = self._bars[i] * 0.34 + t * 0.66
            elif self._mode == "wake":
                t = 0.14 + 0.10 * math.sin(self._phase * 0.85 + i * 0.55)
                self._bars[i] = self._bars[i] * 0.75 + t * 0.25
            elif self._mode == "thinking":
                t = 0.20 + 0.36 * (0.5 + 0.5 * math.sin(self._phase * 1.7 - i * 0.65))
                self._bars[i] = self._bars[i] * 0.55 + t * 0.45
            else:
                self._bars[i] = self._bars[i] * 0.8 + (0.06 * env[i]) * 0.2

        self.delete("all")
        cy = self.h / 2.0
        gap = self.w / max(self.n, 1)
        start_x = gap / 2.0
        for i, val in enumerate(self._bars):
            x = start_x + i * gap
            hh = max(1.8, min(self.h / 2.0 - 2.0, 1.8 + val * (self.h / 2.0 - 3.5)))
            col = ACCENT_BLUE if self._mode in ("listening", "thinking") else (PRIMARY_BLUE if self._mode == "wake" else "#334155")
            self.create_line(x, cy - hh, x, cy + hh, fill=col, width=3.0, capstyle=tk.ROUND)
        self.after(55, self._tick)


class FloatingAssistant:
    """Compact draggable floating window with animated logo, command input, mic, stop, expand & minimize."""

    def __init__(self, master: tk.Tk, on_submit, on_mic, on_stop, on_expand, on_minimize, opacity: float = 0.94) -> None:
        self.master = master
        self.on_submit = on_submit
        self.on_mic = on_mic
        self.on_stop = on_stop
        self.on_expand = on_expand
        self.on_minimize = on_minimize
        self._dx = 0
        self._dy = 0

        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=BORDER)
        try:
            self.win.attributes("-alpha", opacity)
        except tk.TclError:
            pass
        apply_win11_window_style(self.win)

        sw = master.winfo_screenwidth()
        sh = master.winfo_screenheight()
        self.win.geometry(f"430x88+{sw // 2 - 215}+{sh - 134}")

        card = tk.Frame(self.win, bg=BG_SECONDARY, padx=10, pady=8)
        card.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        # Row 1: Animated logo + live status + waveform + expand/minimize/stop
        top = tk.Frame(card, bg=BG_SECONDARY)
        top.pack(fill=tk.X, pady=(0, 6))

        self.logo = AnimatedAliceLogo(top, size=28, bg=BG_SECONDARY)
        self.logo.pack(side=tk.LEFT, padx=(0, 8))

        self.status_dot = tk.Label(top, text="●", font=(FONT_FAMILY, 8), fg=SUCCESS, bg=BG_SECONDARY)
        self.status_dot.pack(side=tk.LEFT, padx=(0, 5))
        self.status_lbl = tk.Label(top, text="Ready", font=(FONT_FAMILY, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SECONDARY, anchor="w")
        self.status_lbl.pack(side=tk.LEFT, padx=(0, 8))

        self.wave = AudioWaveform(top, width=68, height=22, bars=9, bg=BG_SECONDARY)
        self.wave.pack(side=tk.LEFT)

        right = tk.Frame(top, bg=BG_SECONDARY)
        right.pack(side=tk.RIGHT)
        self.stop_btn = IconButton(right, "stop", self.on_stop, size=24, bg_outer=BG_SECONDARY, fill=ERROR_BG, hover_fill="#3F181C", icon_color=ERROR, border=ERROR, circular=True)
        self.min_btn = IconButton(right, "minimize", self.on_minimize, size=24, bg_outer=BG_SECONDARY, fill=BG_CARD, hover_fill=BG_HOVER, icon_color=TEXT_MUTED, border=BORDER, circular=True)
        self.min_btn.pack(side=tk.LEFT, padx=(4, 0))
        self.exp_btn = IconButton(right, "expand", self.on_expand, size=24, bg_outer=BG_SECONDARY, fill=BG_CARD, hover_fill=BG_HOVER, icon_color=TEXT_MUTED, border=BORDER, circular=True)
        self.exp_btn.pack(side=tk.LEFT, padx=(4, 0))

        # Row 2: Inline natural-language input + Mic + Send
        bot = tk.Frame(card, bg=BG_CARD, padx=8, pady=4, highlightthickness=1, highlightbackground=BORDER)
        bot.pack(fill=tk.X)

        self.entry = tk.Entry(
            bot, font=(FONT_FAMILY, 9), bg=BG_CARD, fg=TEXT_PRIMARY,
            insertbackground=ACCENT_BLUE, relief=tk.FLAT, bd=0,
        )
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(2, 6), ipady=3)
        self.entry.bind("<Return>", self._handle_enter)

        self.mic_btn = IconButton(bot, "mic", self.on_mic, size=26, bg_outer=BG_CARD, fill=BG_SECONDARY, hover_fill=BG_HOVER, icon_color=TEXT_PRIMARY, border=BORDER, circular=True)
        self.mic_btn.pack(side=tk.LEFT, padx=(0, 4))
        self.send_btn = IconButton(bot, "send", lambda: self._handle_enter(None), size=26, bg_outer=BG_CARD, fill=PRIMARY_BLUE, hover_fill=ACCENT_BLUE, icon_color="#FFFFFF", border=PRIMARY_BLUE, circular=True)
        self.send_btn.pack(side=tk.LEFT)

        for w in (top, self.logo, self.status_lbl, self.status_dot, card):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)

    def _start_drag(self, event: tk.Event) -> None:
        self._dx = event.x_root - self.win.winfo_x()
        self._dy = event.y_root - self.win.winfo_y()

    def _do_drag(self, event: tk.Event) -> None:
        self.win.geometry(f"+{event.x_root - self._dx}+{event.y_root - self._dy}")

    def _handle_enter(self, _event) -> None:
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, tk.END)
            self.on_submit(text)

    def set_opacity(self, alpha: float) -> None:
        try:
            self.win.attributes("-alpha", max(0.5, min(1.0, alpha)))
        except tk.TclError:
            pass

    def set_status(self, state: str, label: str, color: str, show_stop: bool = False, mic_active: bool = False) -> None:
        short = label if len(label) <= 20 else label[:19] + "…"
        self.status_lbl.configure(text=short)
        self.status_dot.configure(fg=color)
        self.logo.set_state(state)
        self.wave.set_mode(
            "listening" if state == "listening" else (
                "thinking" if state in ("thinking", "executing") else (
                    "wake" if "wake" in label.lower() or "alice" in label.lower() else "idle"
                )
            )
        )
        if mic_active:
            self.mic_btn.configure_icon("x", fill=PRIMARY_BLUE, icon_color="#FFFFFF", border=PRIMARY_BLUE)
        else:
            self.mic_btn.configure_icon("mic", fill=BG_SECONDARY, icon_color=TEXT_PRIMARY, border=BORDER)
        if show_stop:
            self.stop_btn.pack(side=tk.LEFT, before=self.min_btn)
        else:
            self.stop_btn.pack_forget()

    def show(self) -> None:
        self.win.deiconify()
        self.win.attributes("-topmost", True)

    def hide(self) -> None:
        self.win.withdraw()


class AliceApp:
    """Main Alice Desktop Application."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(ab.APP_NAME)
        self.root.geometry("1120x740")
        self.root.minsize(820, 560)
        self.root.configure(bg=BG_MAIN)
        apply_win11_window_style(self.root)

        self.prefs = ab.load_prefs()
        self._logo_img: tk.PhotoImage | None = None
        self._apply_app_icon()

        # Core state machine, logger, memory & TTS
        self.logger = StructuredLogger(ab.RUNS_DIR)
        self.memory = ConversationMemory(max_turns=14)
        self.tts = WindowsTTS()
        self.fsm = VoiceStateMachine(on_transition=self._on_fsm_transition)
        self._follow_up_until = 0.0
        self.follow_up_window_s = float(self.prefs.get("follow_up_window_s", 12.0))
        self.tts_var = tk.BooleanVar(value=bool(self.prefs.get("tts_enabled", True)))
        self.followup_var = tk.DoubleVar(value=self.follow_up_window_s)

        # Core runtime state
        self.log_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self.process: subprocess.Popen[str] | None = None
        self.recorder: ab.WaveInRecorder | None = None
        self.voice_wav_path: Path | None = None
        self.running = False
        self.listening = False
        self.wake_mode = False
        self.wake_awaiting_cmd = False
        self._transcribing = False
        self._transcribe_started_at = 0.0
        self._pending_restart = False
        self._restart_job: str | None = None
        self._vad_job: str | None = None
        self._last_chunk_at = 0.0
        self._hotkey_tid: int | None = None
        self._record_started_at = 0.0
        self._last_speech_at = 0.0
        self._speech_detected = False
        self._noise_samples: list[int] = []
        self._adaptive_threshold = 380

        # UI state
        self.active_page = "home"
        self.sidebar_collapsed = bool(self.prefs.get("sidebar_collapsed", False))
        self.session_items: list[tuple[str, str, str]] = []  # (role, body, color)
        self.pending_approval: dict | None = None
        self.viewing_screen = False

        # Variables synced with prefs
        self.provider_var = tk.StringVar(value=str(self.prefs.get("provider", ab.DEFAULT_PROVIDER)))
        self.turns_var = tk.StringVar(value=str(self.prefs.get("max_turns", "3")))
        self.require_wake_var = tk.BooleanVar(value=bool(self.prefs.get("require_wake", True)))
        self.auto_run_var = tk.BooleanVar(value=bool(self.prefs.get("auto_run_voice", True)))
        self.confirm_destructive_var = tk.BooleanVar(value=bool(self.prefs.get("confirm_destructive", True)))
        self.show_floating_var = tk.BooleanVar(value=bool(self.prefs.get("show_floating", True)))
        self.show_overlay_var = tk.BooleanVar(value=bool(self.prefs.get("show_overlay", True)))
        self.always_on_top_var = tk.BooleanVar(value=bool(self.prefs.get("always_on_top", False)))
        self.startup_var = tk.BooleanVar(value=ab.is_startup_enabled())
        self.opacity_var = tk.DoubleVar(value=float(self.prefs.get("floating_opacity", 0.94)))

        # Audio devices
        self.mic_devices = ab.list_wavein_devices()
        self.muted_prefixes = ab.get_muted_mic_prefixes()
        self.mic_labels: dict[str, int] = {}
        self.mic_display_list: list[str] = []
        best_mic = ab.choose_best_mic(self.mic_devices, self.muted_prefixes)
        selected_mic = ""
        for dev_id, name in self.mic_devices:
            is_muted = any(name.lower().startswith(p) for p in self.muted_prefixes if p)
            label = f"[{dev_id}] {name}{' (Muted)' if is_muted else ''}"
            self.mic_labels[label] = dev_id
            self.mic_display_list.append(label)
            if dev_id == best_mic:
                selected_mic = label
        self.mic_var = tk.StringVar(value=selected_mic)

        # Status vars
        self.state_key = "ready"
        self.status_text_var = tk.StringVar(value="Ready")
        self.status_detail_var = tk.StringVar(value="Click the mic or type a command to begin.")

        # Overlays & Floating Assistant
        self.overlay = ScreenOverlay(root)
        self.overlay.set_enabled(self.show_overlay_var.get())
        self.floating = FloatingAssistant(
            root,
            on_submit=self.submit_command_text,
            on_mic=self.toggle_voice,
            on_stop=self.stop_all,
            on_expand=self.show_dashboard,
            on_minimize=self.floating.hide if hasattr(self, "floating") else lambda: None,
            opacity=self.opacity_var.get(),
        )
        self.floating.on_minimize = self.floating.hide
        self.floating.min_btn.command = self.floating.hide
        if not self.show_floating_var.get():
            self.floating.hide()

        self.root.attributes("-topmost", self.always_on_top_var.get())
        self._build_layout()
        self._check_initial_status()

        # Background tasks
        self._start_global_hotkey()
        threading.Thread(target=ab.load_installed_apps_index, daemon=True).start()
        self.root.after(70, self._drain_queue)
        self.root.after(1500, self._wake_watchdog)
        self.root.after(1200, self._refresh_apps_count)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_app_icon(self) -> None:
        ico = ab.LOGO_DIR / "alice.ico"
        png = ab.LOGO_DIR / "alice_logo.png"
        try:
            if ico.is_file():
                self.root.iconbitmap(str(ico))
        except Exception:
            pass
        try:
            if png.is_file():
                self._logo_img = tk.PhotoImage(file=str(png))
                self.root.iconphoto(True, self._logo_img)
        except Exception:
            pass

    def _save_current_prefs(self) -> None:
        self.prefs.update({
            "provider": self.provider_var.get().strip() or ab.DEFAULT_PROVIDER,
            "max_turns": self.turns_var.get().strip() or "3",
            "require_wake": self.require_wake_var.get(),
            "auto_run_voice": self.auto_run_var.get(),
            "tts_enabled": self.tts_var.get(),
            "follow_up_window_s": round(float(self.followup_var.get()), 1),
            "confirm_destructive": self.confirm_destructive_var.get(),
            "show_floating": self.show_floating_var.get(),
            "show_overlay": self.show_overlay_var.get(),
            "always_on_top": self.always_on_top_var.get(),
            "sidebar_collapsed": self.sidebar_collapsed,
            "floating_opacity": round(float(self.opacity_var.get()), 2),
        })
        ab.save_prefs(self.prefs)

    def _check_initial_status(self) -> None:
        key_name = ab.required_key_for_provider(self.provider_var.get().strip())
        if key_name and not ab.read_user_env_var(key_name):
            self._set_status("offline", f"Missing {key_name}")
        elif not ab.FREEFALL_PYTHON.is_file():
            self._set_status("offline", "Automation engine missing")
        else:
            self._set_status("ready", "Click the mic or type a command.")

    def _set_status(self, state: str, detail: str = "") -> None:
        """Unified 6-state indicator: ready | listening | thinking | executing | approval | offline."""
        meta = {
            "ready": ("Ready", SUCCESS, SUCCESS_BG),
            "listening": ("Listening", ACCENT_BLUE, "#102038"),
            "thinking": ("Thinking", PRIMARY_BLUE, "#102038"),
            "executing": ("Executing", ACCENT_BLUE, "#102038"),
            "approval": ("Waiting for approval", WARNING, WARNING_BG),
            "offline": ("Offline", ERROR, ERROR_BG),
        }
        title, color, bg_c = meta.get(state, meta["ready"])
        self.state_key = state
        self.status_text_var.set(title)
        if detail:
            self.status_detail_var.set(detail)
        if hasattr(self, "status_pill"):
            self.status_pill.configure(text=f"●  {title}", fg=color, bg=bg_c)
        if hasattr(self, "hero_logo"):
            self.hero_logo.set_state(state)
        if hasattr(self, "main_wave"):
            self.main_wave.set_mode(
                "listening" if state == "listening" else (
                    "thinking" if state in ("thinking", "executing") else (
                        "wake" if self.wake_mode else "idle"
                    )
                )
            )
        show_stop = self.running or self.listening or state in ("listening", "thinking", "executing")
        self.floating.set_status(
            "listening" if state == "listening" else state,
            title,
            color,
            show_stop=show_stop,
            mic_active=(self.wake_mode or self.listening),
        )
        if hasattr(self, "mic_btn"):
            if self.wake_mode or self.listening:
                self.mic_btn.configure_icon("x", fill=PRIMARY_BLUE, icon_color="#FFFFFF", border=PRIMARY_BLUE)
            else:
                self.mic_btn.configure_icon("mic", fill=BG_SECONDARY, icon_color=TEXT_PRIMARY, border=BORDER)

    def _set_screen_viewing(self, active: bool) -> None:
        self.viewing_screen = active
        if hasattr(self, "screen_badge"):
            if active:
                self.screen_badge.configure(text="◉  Viewing screen", fg=ACCENT_BLUE, bg="#102038")
            else:
                self.screen_badge.configure(text="○  Screen idle", fg=TEXT_MUTED, bg=BG_CARD)

    # ── Layout ──

    def _build_layout(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TCombobox", fieldbackground=BG_CARD, background=BG_CARD, foreground=TEXT_PRIMARY, bordercolor=BORDER)

        self.shell = tk.Frame(self.root, bg=BG_MAIN)
        self.shell.pack(fill=tk.BOTH, expand=True)

        # Collapsible Sidebar
        self.sidebar = tk.Frame(self.shell, bg=BG_SECONDARY, width=66 if self.sidebar_collapsed else 224)
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self.sidebar.pack_propagate(False)
        tk.Frame(self.shell, bg=BORDER, width=1).pack(side=tk.LEFT, fill=tk.Y)

        self._build_sidebar()

        # Main Content Area
        self.content = tk.Frame(self.shell, bg=BG_MAIN)
        self.content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Top Bar
        topbar = tk.Frame(self.content, bg=BG_MAIN, padx=24, pady=14)
        topbar.pack(fill=tk.X)

        self.page_title_var = tk.StringVar(value="Home")
        tk.Label(topbar, textvariable=self.page_title_var, font=(FONT_FAMILY, 13, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN).pack(side=tk.LEFT)

        tb_right = tk.Frame(topbar, bg=BG_MAIN)
        tb_right.pack(side=tk.RIGHT)

        self.screen_badge = tk.Label(tb_right, text="○  Screen idle", font=(FONT_FAMILY, 8, "bold"), fg=TEXT_MUTED, bg=BG_CARD, padx=10, pady=5)
        self.screen_badge.pack(side=tk.LEFT, padx=(0, 8))

        self.status_pill = tk.Label(tb_right, text="●  Ready", font=(FONT_FAMILY, 8, "bold"), fg=SUCCESS, bg=SUCCESS_BG, padx=11, pady=5)
        self.status_pill.pack(side=tk.LEFT, padx=(0, 8))

        IconButton(
            tb_right, "expand", self.hide_to_floating, size=30,
            bg_outer=BG_MAIN, fill=BG_CARD, hover_fill=BG_HOVER, icon_color=TEXT_MUTED, border=BORDER, circular=False,
        ).pack(side=tk.LEFT)

        tk.Frame(self.content, bg=BORDER, height=1).pack(fill=tk.X)

        # Page container
        self.pages_host = tk.Frame(self.content, bg=BG_MAIN)
        self.pages_host.pack(fill=tk.BOTH, expand=True)

        self.home_page = tk.Frame(self.pages_host, bg=BG_MAIN)
        self.history_page = tk.Frame(self.pages_host, bg=BG_MAIN)
        self.settings_page = tk.Frame(self.pages_host, bg=BG_MAIN)

        self._build_home_page()
        self._build_history_page()
        self._build_settings_page()
        self._show_page("home")

    def _build_sidebar(self) -> None:
        for w in self.sidebar.winfo_children():
            w.destroy()
        collapsed = self.sidebar_collapsed
        self.sidebar.configure(width=66 if collapsed else 224)

        top = tk.Frame(self.sidebar, bg=BG_SECONDARY, padx=14, pady=16)
        top.pack(fill=tk.X)
        if not collapsed:
            brand = tk.Frame(top, bg=BG_SECONDARY)
            brand.pack(side=tk.LEFT)
            AnimatedAliceLogo(brand, size=28, bg=BG_SECONDARY).pack(side=tk.LEFT, padx=(0, 9))
            tk.Label(brand, text="Alice", font=(FONT_FAMILY, 13, "bold"), fg=TEXT_PRIMARY, bg=BG_SECONDARY).pack(side=tk.LEFT)
        IconButton(
            top, "sidebar", self._toggle_sidebar, size=28,
            bg_outer=BG_SECONDARY, fill=BG_SECONDARY, hover_fill=BG_HOVER, icon_color=TEXT_MUTED, border=BG_SECONDARY, circular=False,
        ).pack(side=tk.RIGHT if not collapsed else tk.TOP)

        nav = tk.Frame(self.sidebar, bg=BG_SECONDARY, padx=10)
        nav.pack(fill=tk.X, pady=(6, 0))

        items = [
            ("new", "plus", "New session", self.new_session),
            ("home", "home", "Home", lambda: self._show_page("home")),
            ("history", "history", "Activity history", lambda: self._show_page("history")),
            ("settings", "settings", "Settings", lambda: self._show_page("settings")),
        ]
        self._nav_rows: dict[str, tuple[tk.Frame, tk.Label | None, tk.Canvas]] = {}
        for key, icon, label, cmd in items:
            is_active = (key == self.active_page)
            bg_c = BG_CARD if is_active else BG_SECONDARY
            fg_c = ACCENT_BLUE if is_active else TEXT_MUTED
            row = tk.Frame(nav, bg=bg_c, padx=10, pady=9, cursor="hand2")
            row.pack(fill=tk.X, pady=2)
            ic = tk.Canvas(row, width=20, height=20, bg=bg_c, highlightthickness=0, cursor="hand2")
            ic.pack(side=tk.LEFT)
            draw_lucide_icon(ic, 10, 10, icon, color=fg_c, size=15)
            lbl = None
            if not collapsed:
                lbl = tk.Label(row, text=label, font=(FONT_FAMILY, 9, "bold" if is_active else "normal"), fg=TEXT_PRIMARY if is_active else TEXT_MUTED, bg=bg_c, cursor="hand2")
                lbl.pack(side=tk.LEFT, padx=(10, 0))
            for widget in (row, ic, lbl):
                if widget is not None:
                    widget.bind("<Button-1>", lambda _e, fn=cmd: fn())
                    widget.bind("<Enter>", lambda _e, r=row, i=ic, l=lbl, k=key: self._nav_hover(r, i, l, k, True))
                    widget.bind("<Leave>", lambda _e, r=row, i=ic, l=lbl, k=key: self._nav_hover(r, i, l, k, False))
            self._nav_rows[key] = (row, lbl, ic)

        # Bottom summary
        if not collapsed:
            bot = tk.Frame(self.sidebar, bg=BG_SECONDARY, padx=16, pady=14)
            bot.pack(side=tk.BOTTOM, fill=tk.X)
            tk.Frame(bot, bg=BORDER, height=1).pack(fill=tk.X, pady=(0, 10))
            self.sidebar_apps_lbl = tk.Label(bot, text="Apps: Indexing…", font=(FONT_FAMILY, 8), fg=TEXT_MUTED, bg=BG_SECONDARY, anchor="w")
            self.sidebar_apps_lbl.pack(fill=tk.X)
            tk.Label(bot, text="Ctrl + Shift + Space", font=(FONT_FAMILY, 8), fg="#64748B", bg=BG_SECONDARY, anchor="w").pack(fill=tk.X, pady=(2, 0))

    def _nav_hover(self, row: tk.Frame, ic: tk.Canvas, lbl: tk.Label | None, key: str, on: bool) -> None:
        if key == self.active_page:
            return
        bg_c = BG_HOVER if on else BG_SECONDARY
        row.configure(bg=bg_c)
        ic.configure(bg=bg_c)
        if lbl:
            lbl.configure(bg=bg_c, fg=TEXT_PRIMARY if on else TEXT_MUTED)

    def _toggle_sidebar(self) -> None:
        self.sidebar_collapsed = not self.sidebar_collapsed
        self._build_sidebar()
        self._refresh_apps_count()
        self._save_current_prefs()

    def _show_page(self, page: str) -> None:
        self.active_page = page
        for p in (self.home_page, self.history_page, self.settings_page):
            p.pack_forget()
        titles = {"home": "Home", "history": "Activity history", "settings": "Settings"}
        self.page_title_var.set(titles.get(page, "Home"))
        if page == "home":
            self.home_page.pack(fill=tk.BOTH, expand=True)
        elif page == "history":
            self._reload_history_page()
            self.history_page.pack(fill=tk.BOTH, expand=True)
        elif page == "settings":
            self.settings_page.pack(fill=tk.BOTH, expand=True)
        self._build_sidebar()
        self._refresh_apps_count()

    # ── Home Page ──

    def _build_home_page(self) -> None:
        wrap = tk.Frame(self.home_page, bg=BG_MAIN, padx=28, pady=18)
        wrap.pack(fill=tk.BOTH, expand=True)

        # Scrollable conversation / live activity feed
        feed_box = tk.Frame(wrap, bg=BG_MAIN)
        feed_box.pack(fill=tk.BOTH, expand=True, pady=(0, 14))

        self.feed_canvas = tk.Canvas(feed_box, bg=BG_MAIN, highlightthickness=0, bd=0)
        self.feed_scroll = ttk.Scrollbar(feed_box, orient="vertical", command=self.feed_canvas.yview)
        self.feed_inner = tk.Frame(self.feed_canvas, bg=BG_MAIN)
        self.feed_win = self.feed_canvas.create_window((0, 0), window=self.feed_inner, anchor="nw")
        self.feed_canvas.configure(yscrollcommand=self.feed_scroll.set)
        self.feed_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.feed_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.feed_inner.bind("<Configure>", lambda _e: self.feed_canvas.configure(scrollregion=self.feed_canvas.bbox("all")))
        self.feed_canvas.bind("<Configure>", lambda e: self.feed_canvas.itemconfigure(self.feed_win, width=e.width))
        self.feed_canvas.bind_all("<MouseWheel>", lambda e: self.feed_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        self._render_home_welcome()

        # Live Approval Bar (hidden unless Waiting for approval)
        self.approval_bar = tk.Frame(wrap, bg=WARNING_BG, padx=14, pady=10, highlightthickness=1, highlightbackground=WARNING)
        self.approval_lbl = tk.Label(self.approval_bar, text="", font=(FONT_FAMILY, 9), fg=TEXT_PRIMARY, bg=WARNING_BG, justify=tk.LEFT, anchor="w")
        self.approval_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        tk.Button(self.approval_bar, text="Cancel", font=(FONT_FAMILY, 8, "bold"), bg=BG_CARD, fg=TEXT_MUTED, relief=tk.FLAT, padx=12, pady=5, cursor="hand2", command=lambda: self._resolve_approval(False)).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(self.approval_bar, text="Approve", font=(FONT_FAMILY, 8, "bold"), bg=WARNING, fg="#080B11", relief=tk.FLAT, padx=14, pady=5, cursor="hand2", command=lambda: self._resolve_approval(True)).pack(side=tk.RIGHT)

        # Live Voice Waveform & Mic Meter Row
        voice_row = tk.Frame(wrap, bg=BG_MAIN)
        voice_row.pack(fill=tk.X, pady=(0, 6))
        self.main_wave = AudioWaveform(voice_row, width=92, height=20, bars=9, bg=BG_MAIN)
        self.main_wave.pack(side=tk.LEFT, padx=(0, 10))
        tk.Label(voice_row, textvariable=self.status_detail_var, font=(FONT_FAMILY, 8), fg=TEXT_MUTED, bg=BG_MAIN).pack(side=tk.LEFT)
        self.stop_main_btn = tk.Button(
            voice_row, text="Stop", font=(FONT_FAMILY, 8, "bold"), bg=ERROR_BG, fg=ERROR,
            relief=tk.FLAT, padx=12, pady=3, cursor="hand2", command=self.stop_all,
            highlightthickness=1, highlightbackground=ERROR,
        )

        # Rounded Command Composer
        comp = tk.Frame(wrap, bg=BG_CARD, padx=14, pady=10, highlightthickness=1, highlightbackground=BORDER)
        comp.pack(fill=tk.X)
        self.task_input = tk.Text(
            comp, height=2, font=(FONT_FAMILY, 10), bg=BG_CARD, fg=TEXT_PRIMARY,
            insertbackground=ACCENT_BLUE, relief=tk.FLAT, wrap=tk.WORD, padx=2, pady=3,
        )
        self.task_input.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        self.task_input.bind("<Return>", self._on_enter)
        self.task_input.focus_set()

        actions = tk.Frame(comp, bg=BG_CARD)
        actions.pack(side=tk.RIGHT)
        self.mic_btn = IconButton(actions, "mic", self.toggle_voice, size=38, bg_outer=BG_CARD, fill=BG_SECONDARY, hover_fill=BG_HOVER, icon_color=TEXT_PRIMARY, border=BORDER, circular=True)
        self.mic_btn.pack(side=tk.LEFT, padx=(0, 8))
        IconButton(actions, "send", self.run_from_input, size=38, bg_outer=BG_CARD, fill=PRIMARY_BLUE, hover_fill=ACCENT_BLUE, icon_color="#FFFFFF", border=PRIMARY_BLUE, circular=True).pack(side=tk.LEFT)

        tk.Label(
            wrap,
            text="Say “Alice” for hands-free control (English & Hindi)  ·  Ctrl+Shift+Space anywhere  ·  Esc twice to stop",
            font=(FONT_FAMILY, 8), fg="#64748B", bg=BG_MAIN,
        ).pack(anchor="w", pady=(7, 0))

    def _render_home_welcome(self) -> None:
        for ch in self.feed_inner.winfo_children():
            ch.destroy()
        hero = tk.Frame(self.feed_inner, bg=BG_MAIN, pady=48)
        hero.pack(fill=tk.X)
        self.hero_logo = AnimatedAliceLogo(hero, size=76, bg=BG_MAIN)
        self.hero_logo.set_state(self.state_key)
        self.hero_logo.pack(pady=(0, 14))
        tk.Label(hero, text="Alice", font=(FONT_FAMILY, 26, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN).pack()
        tk.Label(hero, text=ab.APP_TAGLINE, font=(FONT_FAMILY, 11), fg=TEXT_MUTED, bg=BG_MAIN).pack(pady=(4, 24))

        chips = tk.Frame(hero, bg=BG_MAIN)
        chips.pack()
        for label, cmd in [
            ("What's on my screen?", "Look at my screen and tell me what app is open."),
            ("Open YouTube", "open youtube"),
            ("Minimize window", "minimize window"),
            ("Scroll down", "scroll down"),
        ]:
            b = tk.Button(
                chips, text=label, font=(FONT_FAMILY, 9), bg=BG_CARD, fg=TEXT_PRIMARY,
                activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY, relief=tk.FLAT,
                padx=14, pady=8, cursor="hand2", highlightthickness=1, highlightbackground=BORDER,
                command=lambda c=cmd: self.submit_command_text(c),
            )
            b.pack(side=tk.LEFT, padx=5)

    def _add_feed_message(self, role: str, body: str, color: str = PRIMARY_BLUE) -> None:
        if not self.session_items:
            for ch in self.feed_inner.winfo_children():
                ch.destroy()
        self.session_items.append((role, body, color))
        card = tk.Frame(self.feed_inner, bg=BG_CARD, padx=16, pady=12, highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill=tk.X, pady=(0, 8))
        hdr = tk.Frame(card, bg=BG_CARD)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="●", font=(FONT_FAMILY, 7), fg=color, bg=BG_CARD).pack(side=tk.LEFT, padx=(0, 7))
        tk.Label(hdr, text=role, font=(FONT_FAMILY, 8, "bold"), fg=TEXT_MUTED, bg=BG_CARD).pack(side=tk.LEFT)
        tk.Label(hdr, text=time.strftime("%H:%M"), font=(FONT_FAMILY, 8), fg="#64748B", bg=BG_CARD).pack(side=tk.RIGHT)
        tk.Label(card, text=body, font=(FONT_FAMILY, 10), fg=TEXT_PRIMARY, bg=BG_CARD, anchor="w", justify=tk.LEFT, wraplength=740).pack(fill=tk.X, pady=(4, 0))
        self.root.after(20, lambda: self.feed_canvas.yview_moveto(1.0))

    def new_session(self) -> None:
        self.session_items.clear()
        self._show_page("home")
        self._render_home_welcome()
        self._set_status("ready", "New session started.")

    # ── Activity History Page ──

    def _build_history_page(self) -> None:
        wrap = tk.Frame(self.history_page, bg=BG_MAIN, padx=28, pady=18)
        wrap.pack(fill=tk.BOTH, expand=True)
        hdr = tk.Frame(wrap, bg=BG_MAIN)
        hdr.pack(fill=tk.X, pady=(0, 12))
        tk.Label(hdr, text="Recent Activity & Voice Log", font=(FONT_FAMILY, 12, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN).pack(side=tk.LEFT)
        tk.Button(hdr, text="Refresh", font=(FONT_FAMILY, 8), bg=BG_CARD, fg=TEXT_PRIMARY, relief=tk.FLAT, padx=12, pady=5, cursor="hand2", highlightthickness=1, highlightbackground=BORDER, command=self._reload_history_page).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(hdr, text="Open folder", font=(FONT_FAMILY, 8), bg=BG_CARD, fg=TEXT_MUTED, relief=tk.FLAT, padx=12, pady=5, cursor="hand2", highlightthickness=1, highlightbackground=BORDER, command=lambda: (ab.RUNS_DIR.mkdir(parents=True, exist_ok=True), os.startfile(str(ab.RUNS_DIR)))).pack(side=tk.RIGHT)

        self.history_text = scrolledtext.ScrolledText(
            wrap, font=("Cascadia Mono", 9), bg=BG_CARD, fg=TEXT_PRIMARY,
            relief=tk.FLAT, padx=14, pady=12, wrap=tk.WORD, state=tk.DISABLED,
            highlightthickness=1, highlightbackground=BORDER,
        )
        self.history_text.pack(fill=tk.BOTH, expand=True)

    def _reload_history_page(self) -> None:
        log_file = ab.RUNS_DIR / "voice_activity.log"
        content = "No activity logged yet."
        if log_file.is_file():
            try:
                lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
                content = "\n".join(lines[-200:]) if lines else content
            except Exception:
                pass
        self.history_text.configure(state=tk.NORMAL)
        self.history_text.delete("1.0", tk.END)
        self.history_text.insert("1.0", content)
        self.history_text.see(tk.END)
        self.history_text.configure(state=tk.DISABLED)

    # ── Settings Page (All 7 Requested Categories) ──

    def _build_settings_page(self) -> None:
        outer = tk.Frame(self.settings_page, bg=BG_MAIN, padx=28, pady=18)
        outer.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(outer, bg=BG_MAIN, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG_MAIN)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        def section(title: str, subtitle: str = "") -> tk.Frame:
            card = tk.Frame(inner, bg=BG_CARD, padx=18, pady=14, highlightthickness=1, highlightbackground=BORDER)
            card.pack(fill=tk.X, pady=(0, 12))
            tk.Label(card, text=title, font=(FONT_FAMILY, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD, anchor="w").pack(fill=tk.X)
            if subtitle:
                tk.Label(card, text=subtitle, font=(FONT_FAMILY, 8), fg=TEXT_MUTED, bg=BG_CARD, anchor="w").pack(fill=tk.X, pady=(1, 8))
            else:
                tk.Frame(card, bg=BG_CARD, height=6).pack()
            return card

        def check_row(parent: tk.Frame, text: str, var: tk.BooleanVar, on_change=None) -> None:
            def _cmd() -> None:
                self._save_current_prefs()
                if on_change:
                    on_change()
            tk.Checkbutton(
                parent, text=text, variable=var, command=_cmd, bg=BG_CARD, fg=TEXT_PRIMARY,
                selectcolor=BG_SECONDARY, activebackground=BG_CARD, activeforeground=TEXT_PRIMARY,
                font=(FONT_FAMILY, 9), anchor="w",
            ).pack(fill=tk.X, pady=2)

        # 1. AI Model & Provider
        s1 = section("AI Model & Provider", "API keys are read only from Windows environment variables — never saved here.")
        r1 = tk.Frame(s1, bg=BG_CARD); r1.pack(fill=tk.X, pady=(0, 6))
        tk.Label(r1, text="Provider / Model", font=(FONT_FAMILY, 9), fg=TEXT_MUTED, bg=BG_CARD, width=16, anchor="w").pack(side=tk.LEFT)
        cb_p = ttk.Combobox(r1, textvariable=self.provider_var, values=ab.PROVIDER_OPTIONS, width=34, font=(FONT_FAMILY, 9))
        cb_p.pack(side=tk.LEFT, padx=(0, 14))
        cb_p.bind("<<ComboboxSelected>>", lambda _e: (self._save_current_prefs(), self._check_initial_status()))
        tk.Label(r1, text="Max turns", font=(FONT_FAMILY, 9), fg=TEXT_MUTED, bg=BG_CARD).pack(side=tk.LEFT, padx=(0, 6))
        cb_t = ttk.Combobox(r1, textvariable=self.turns_var, values=["1", "2", "3", "6", "10"], width=4, state="readonly", font=(FONT_FAMILY, 9))
        cb_t.pack(side=tk.LEFT)
        cb_t.bind("<<ComboboxSelected>>", lambda _e: self._save_current_prefs())

        # 2. Voice & Microphone
        s2 = section("Voice & Microphone", "Auto-selects an unmuted microphone for English, Hindi & Hinglish commands.")
        r2 = tk.Frame(s2, bg=BG_CARD); r2.pack(fill=tk.X, pady=(0, 6))
        self.mic_combo = ttk.Combobox(r2, textvariable=self.mic_var, values=self.mic_display_list or ["(No mics)"], width=42, state="readonly", font=(FONT_FAMILY, 9))
        self.mic_combo.pack(side=tk.LEFT, padx=(0, 8))
        self.mic_combo.bind("<<ComboboxSelected>>", self._on_mic_changed)
        tk.Button(r2, text="Refresh", font=(FONT_FAMILY, 8), bg=BG_SECONDARY, fg=TEXT_PRIMARY, relief=tk.FLAT, padx=10, pady=4, cursor="hand2", command=self._refresh_mics).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(r2, text="Test mic", font=(FONT_FAMILY, 8), bg=PRIMARY_BLUE, fg="#FFFFFF", relief=tk.FLAT, padx=10, pady=4, cursor="hand2", command=self.test_mic).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(r2, text="Sound settings", font=(FONT_FAMILY, 8), bg=BG_SECONDARY, fg=TEXT_MUTED, relief=tk.FLAT, padx=10, pady=4, cursor="hand2", command=lambda: os.startfile("ms-settings:sound")).pack(side=tk.LEFT)
        check_row(s2, "Require “Alice” wake word before executing voice commands", self.require_wake_var)
        check_row(s2, "Auto-run spoken commands immediately after pause", self.auto_run_var)
        check_row(s2, "Speak responses aloud (Windows TTS with echo guard)", self.tts_var)
        r_fu = tk.Frame(s2, bg=BG_CARD); r_fu.pack(fill=tk.X, pady=(4, 0))
        tk.Label(r_fu, text="Follow-up window (s)", font=(FONT_FAMILY, 9), fg=TEXT_MUTED, bg=BG_CARD, width=20, anchor="w").pack(side=tk.LEFT)
        tk.Scale(
            r_fu, from_=0, to=25, resolution=1, orient=tk.HORIZONTAL,
            variable=self.followup_var, bg=BG_CARD, fg=TEXT_PRIMARY, troughcolor=BG_SECONDARY,
            highlightthickness=0, bd=0, length=180,
            command=lambda v: (setattr(self, "follow_up_window_s", float(v)), self._save_current_prefs()),
        ).pack(side=tk.LEFT)

        # 3. Appearance
        s3 = section("Appearance", "Midnight Black & Electric Blue theme active.")
        check_row(s3, "Keep main window on top of other apps", self.always_on_top_var, lambda: self.root.attributes("-topmost", self.always_on_top_var.get()))
        check_row(s3, "Show click-through screen pointer & white outlined subtitles", self.show_overlay_var, lambda: self.overlay.set_enabled(self.show_overlay_var.get()))

        # 4. Keyboard Shortcuts
        s4 = section("Keyboard Shortcuts")
        for key, desc in [
            ("Ctrl + Shift + Space", "Toggle hands-free voice listening from any app"),
            ("Enter", "Send command (Shift+Enter for new line in dashboard)"),
            ("Esc × 2", "Emergency stop during live screen control"),
        ]:
            row = tk.Frame(s4, bg=BG_CARD); row.pack(fill=tk.X, pady=2)
            tk.Label(row, text=key, font=("Cascadia Mono", 8, "bold"), fg=ACCENT_BLUE, bg=BG_SECONDARY, padx=8, pady=3, width=22, anchor="w").pack(side=tk.LEFT, padx=(0, 12))
            tk.Label(row, text=desc, font=(FONT_FAMILY, 9), fg=TEXT_MUTED, bg=BG_CARD).pack(side=tk.LEFT)

        # 5. Startup Behavior
        s5 = section("Startup Behavior")
        check_row(s5, "Launch Alice automatically when I sign in to Windows", self.startup_var, lambda: ab.set_startup_enabled(self.startup_var.get()))

        # 6. Permissions & Privacy
        s6 = section("Permissions & Privacy", "Screen frames are sent only when a vision task runs — clearly indicated in the top bar.")
        check_row(s6, "Ask for approval before destructive actions (closing apps, deleting, sending messages)", self.confirm_destructive_var)
        tk.Button(s6, text="Run health check (doctor)", font=(FONT_FAMILY, 8), bg=BG_SECONDARY, fg=TEXT_PRIMARY, relief=tk.FLAT, padx=12, pady=5, cursor="hand2", command=self.run_doctor).pack(anchor="w", pady=(6, 0))

        # 7. Floating Window Preferences
        s7 = section("Floating Window Preferences")
        check_row(s7, "Show compact floating assistant above other applications", self.show_floating_var, lambda: self.floating.show() if self.show_floating_var.get() else self.floating.hide())
        r7 = tk.Frame(s7, bg=BG_CARD); r7.pack(fill=tk.X, pady=(4, 0))
        tk.Label(r7, text="Opacity", font=(FONT_FAMILY, 9), fg=TEXT_MUTED, bg=BG_CARD, width=10, anchor="w").pack(side=tk.LEFT)
        tk.Scale(
            r7, from_=0.65, to=1.0, resolution=0.05, orient=tk.HORIZONTAL,
            variable=self.opacity_var, bg=BG_CARD, fg=TEXT_PRIMARY, troughcolor=BG_SECONDARY,
            highlightthickness=0, bd=0, length=200,
            command=lambda v: (self.floating.set_opacity(float(v)), self._save_current_prefs()),
        ).pack(side=tk.LEFT)

    # ── Helpers & Logging ──

    def _on_fsm_transition(self, prev: VoiceState, nxt: VoiceState, reason: str, rid: str) -> None:
        self.logger.log("STATE", f"{prev.value} -> {nxt.value}" + (f" | {reason}" if reason else ""), req_id=rid)

    def _speak(self, text: str, enter_follow_up: bool = True) -> None:
        if not self.tts_var.get() or not text.strip():
            return
        self.fsm.transition(VoiceState.SPEAKING, "tts_start")

        def _done() -> None:
            if enter_follow_up and self.wake_mode and self.follow_up_window_s > 0:
                self._follow_up_until = time.monotonic() + self.follow_up_window_s
                self.fsm.transition(VoiceState.WAITING_FOR_FOLLOW_UP, "tts_done_followup", force=True)
                self.log_queue.put(("wake_resume", "followup"))
            else:
                self.fsm.transition(VoiceState.IDLE, "tts_done", force=True)
                if self.wake_mode:
                    self.log_queue.put(("wake_resume", "idle"))

        self.tts.speak_async(text, on_done=_done)

    def _log_event(self, category: str, message: str, req_id: str | None = None, duration_ms: float | None = None) -> None:
        self.logger.log(category, message, req_id=req_id or self.fsm.request_id or "-", duration_ms=duration_ms)

    def _refresh_apps_count(self) -> None:
        count = ab.get_app_index_count()
        if count > 0 and hasattr(self, "sidebar_apps_lbl"):
            self.sidebar_apps_lbl.configure(text=f"Apps indexed: {count}")
        elif count == 0:
            self.root.after(1200, self._refresh_apps_count)

    def show_dashboard(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_to_floating(self) -> None:
        self.show_floating_var.set(True)
        self.floating.show()
        self.root.withdraw()

    def _on_enter(self, event: tk.Event) -> str | None:
        if event.state & 0x0001:
            return None
        self.run_from_input()
        return "break"

    def run_from_input(self) -> None:
        text = self.task_input.get("1.0", tk.END).strip()
        if not text:
            return
        self.task_input.delete("1.0", tk.END)
        self.submit_command_text(text)

    # ── Approval Flow ──

    def _request_approval(self, reason: str, commands: list[str], provider: str) -> None:
        self.pending_approval = {"commands": commands, "provider": provider}
        self._set_status("approval", "Waiting for your confirmation.")
        self.approval_lbl.configure(text=reason)
        self.approval_bar.pack(fill=tk.X, pady=(0, 10), before=self.main_wave.master)
        self.show_dashboard()
        self.overlay.show_subtitle(ai_text="Approval needed — please confirm", auto_hide_ms=8000)
        self._log_event("APPROVAL_WAIT", str(commands))
        self._speak("Please confirm this action.", enter_follow_up=False)

    def _resolve_approval(self, approved: bool) -> None:
        self.approval_bar.pack_forget()
        pending = self.pending_approval
        self.pending_approval = None
        if not pending:
            return
        if not approved:
            self._add_feed_message("Canceled", "Action was not approved.", TEXT_MUTED)
            self._set_status("ready", "Action canceled.")
            return
        self._execute_commands(pending["commands"], pending["provider"], skip_approval=True)

    # ── Command Execution ──

    def submit_command_text(self, text: str) -> None:
        task = text.strip()
        if not task or self.running:
            return
        provider = self.provider_var.get().strip() or ab.DEFAULT_PROVIDER
        self._add_feed_message("You", task, ACCENT_BLUE)
        self._log_event("INPUT", f'"{task}"')

        # Fast-path English check
        reason = ab.is_destructive_command(task) if self.confirm_destructive_var.get() else None
        if reason:
            self._request_approval(reason, [task], provider)
            return

        fast = ab.try_fast_local_command(task) if provider != "fake:demo" else None
        if fast is not None:
            self._log_event("FAST", fast)
            self._add_feed_message("Alice", fast, SUCCESS)
            self.overlay.show_subtitle(ai_text=fast, user_text=task, auto_hide_ms=4200)
            self._set_status("ready", fast)
            return

        # Hindi / Hinglish typed intent lookup
        api_key = ab.read_user_env_var("GEMINI_API_KEY")
        if api_key and provider != "fake:demo" and re.search(
            r"[\u0900-\u097f]|\b(karo|kardo|kar\s+do|kholo|khol|band|neeche|upar|likho|batao|doosra|mera|meri|app\s+ko|pe\s+kya|chalao|roko)\b",
            task, re.IGNORECASE,
        ):
            self._set_status("thinking", "Understanding Hindi / Hinglish…")

            def worker() -> None:
                try:
                    cmds = ab.translate_typed_hindi_if_needed(task, api_key)
                except Exception:
                    cmds = [task]
                self.log_queue.put(("run_cmds", json.dumps({"commands": cmds, "provider": provider})))

            threading.Thread(target=worker, daemon=True).start()
            return

        self._execute_commands([task], provider)

    def _execute_commands(self, commands: list[str], provider: str, skip_approval: bool = False) -> None:
        if not commands:
            return
        if not skip_approval and self.confirm_destructive_var.get():
            for c in commands:
                reason = ab.is_destructive_command(c)
                if reason:
                    self._request_approval(reason, commands, provider)
                    return

        done_msgs: list[str] = []
        remaining: list[str] = []
        for idx, cmd in enumerate(commands):
            if provider != "fake:demo":
                res = ab.try_fast_local_command(cmd)
                if res is not None:
                    done_msgs.append(res)
                    if idx < len(commands) - 1:
                        time.sleep(0.25)
                    continue
            remaining.append(cmd)

        if done_msgs:
            joined = " → ".join(done_msgs)
            self._log_event("FAST", joined)
            self.memory.add("assistant", joined, commands=commands)
            self._add_feed_message("Alice", joined, SUCCESS)
            self.overlay.show_subtitle(ai_text=joined, auto_hide_ms=4200)
            if self.wake_mode and self.follow_up_window_s > 0:
                self._follow_up_until = time.monotonic() + self.follow_up_window_s
                self.fsm.transition(VoiceState.WAITING_FOR_FOLLOW_UP, "followup_open", force=True)
                self._set_status("ready", f"{joined} · Waiting for follow-up")
            else:
                self._set_status("ready", joined)
            self._speak(joined, enter_follow_up=True)

        if remaining:
            self._run_freefall_cli("; ".join(remaining), provider)

    def _run_freefall_cli(self, task: str, provider: str) -> None:
        if not ab.FREEFALL_PYTHON.is_file():
            self._add_feed_message("Error", "Freefall automation engine not found.", ERROR)
            self._set_status("offline", "Engine missing")
            return
        key_name = ab.required_key_for_provider(provider)
        if key_name and not ab.read_user_env_var(key_name):
            self._add_feed_message("Error", f"Missing {key_name} environment variable.", ERROR)
            self._set_status("offline", f"Missing {key_name}")
            return

        turns = self.turns_var.get().strip() or "3"
        cmd = [
            str(ab.FREEFALL_PYTHON), "-I", "-B", "-m", "freefall.cli",
            "run", "--provider", provider, "--text", task, "--max-turns", turns, "--live", "--yes-live",
        ]
        self._spawn_proc(cmd, is_vision=True)

    def run_doctor(self) -> None:
        if self.running:
            return
        self._add_feed_message("Alice", "Running health check…", PRIMARY_BLUE)
        self._show_page("home")
        self._spawn_proc([str(ab.FREEFALL_PYTHON), "-I", "-B", "-m", "freefall.cli", "doctor"], is_doctor=True)

    def _spawn_proc(self, cmd: list[str], is_vision: bool = False, is_doctor: bool = False) -> None:
        ab.RUNS_DIR.mkdir(parents=True, exist_ok=True)
        self.running = True
        self.stop_main_btn.pack(side=tk.RIGHT)
        self._set_status("executing", "Starting task…")
        if is_vision:
            self._set_screen_viewing(True)

        env = os.environ.copy()
        for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY"):
            if not env.get(k):
                v = ab.read_user_env_var(k)
                if v:
                    env[k] = v
        env["PYTHONUNBUFFERED"] = "1"

        def worker() -> None:
            try:
                proc = subprocess.Popen(
                    cmd, cwd=str(ab.WORKSPACE_DIR), env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                self.process = proc
                lines: list[str] = []
                assert proc.stdout is not None
                for line in proc.stdout:
                    lines.append(line)
                    self.log_queue.put(("cli_line", line))
                code = proc.wait()
                if is_doctor:
                    self.log_queue.put(("doctor_done", "".join(lines)))
                self.log_queue.put(("cli_done", str(code)))
            except Exception as exc:
                self.log_queue.put(("cli_err", str(exc)))
            finally:
                self.process = None

        threading.Thread(target=worker, daemon=True).start()

    def _handle_cli_line(self, line: str) -> None:
        s = line.strip()
        if not s:
            return
        m_disp = RE_DISPLAY_RES.search(s)
        if m_disp:
            self.overlay.set_screen_size(int(m_disp.group(1)), int(m_disp.group(2)))
            self._set_status("thinking", "Viewing screen…")
            return
        m_frame = RE_FRAME_RES.search(s)
        if m_frame:
            self.overlay.set_frame_size(int(m_frame.group(1)), int(m_frame.group(2)))
            return
        m_int = RE_INTERRUPTED.search(s)
        if m_int:
            self._set_status("executing", "Pause mouse/keyboard for 1.5s…")
            self.overlay.show_subtitle(ai_text="Hold still 1.5s — Alice is waiting", auto_hide_ms=5000)
            return
        m_cmd = RE_CMD.search(s)
        if m_cmd:
            act, rest = m_cmd.group(1).lower(), m_cmd.group(2).strip()
            if act in ("say", "answer"):
                m_say = RE_SAY.match(rest)
                msg = m_say.group(1) if m_say else rest
                self._add_feed_message("Alice", msg, PRIMARY_BLUE)
                self.overlay.show_subtitle(ai_text=msg, auto_hide_ms=7500)
            elif act in ("move", "click", "doubleclick", "rightclick"):
                m_xy = RE_XY.match(rest)
                if m_xy:
                    fx, fy = float(m_xy.group(1)), float(m_xy.group(2))
                    sx, sy = self.overlay.map_xy(fx, fy)
                    threading.Thread(target=ab.smooth_move_mouse, args=(sx, sy, 0.24), daemon=True).start()
                    self.overlay.show_target(act, fx, fy, color=ACCENT_BLUE, label=act.title())
            elif act == "scroll":
                m_sc = RE_SCROLL.match(rest)
                if m_sc:
                    fx, fy, _dx, dy = (float(v) for v in m_sc.groups())
                    self.overlay.show_target("scroll", fx, fy, color=ACCENT_BLUE, label="Scroll", dy=dy)
            return
        m_res = RE_RESULT.search(s)
        if m_res:
            self._add_feed_message("Done", m_res.group(1), SUCCESS)

    # ── Voice / Wake Word ──

    def _on_mic_changed(self, _event=None) -> None:
        self._log_event("MIC", f"Switched to {self.mic_var.get()}")
        if self.wake_mode or self.listening:
            was_wake = self.wake_mode
            self._cancel_voice()
            if was_wake:
                self.wake_mode = True
                self._schedule_wake_restart(220)

    def _refresh_mics(self) -> None:
        self.mic_devices = ab.list_wavein_devices()
        self.muted_prefixes = ab.get_muted_mic_prefixes()
        self.mic_labels.clear()
        new_list: list[str] = []
        best = ab.choose_best_mic(self.mic_devices, self.muted_prefixes)
        selected = ""
        for dev_id, name in self.mic_devices:
            is_muted = any(name.lower().startswith(p) for p in self.muted_prefixes if p)
            label = f"[{dev_id}] {name}{' (Muted)' if is_muted else ''}"
            self.mic_labels[label] = dev_id
            new_list.append(label)
            if dev_id == best:
                selected = label
        self.mic_display_list = new_list
        if hasattr(self, "mic_combo"):
            self.mic_combo.configure(values=new_list or ["(No mics)"])
        if selected:
            self.mic_var.set(selected)

    def _selected_mic_id(self) -> int:
        lbl = self.mic_var.get()
        return self.mic_labels[lbl] if lbl in self.mic_labels else ab.choose_best_mic(self.mic_devices, self.muted_prefixes)

    def test_mic(self) -> None:
        if self.listening or self.running:
            return
        dev_id = self._selected_mic_id()
        self._set_status("listening", "Mic test — speak for 2 seconds…")

        def worker() -> None:
            tmp = Path(tempfile.gettempdir()) / "alice_mic_test.wav"
            rec = ab.WaveInRecorder(dev_id, max_seconds=3)
            if rec.start() != 0:
                self.log_queue.put(("voice_err", "Could not open microphone."))
                return
            time.sleep(2.0)
            rec.stop_and_save(tmp)
            try:
                peak, rms = ab.measure_wav_peak(tmp)
                self.log_queue.put(("mic_test_done", f"{peak}|{rms}"))
            finally:
                tmp.unlink(missing_ok=True)

        threading.Thread(target=worker, daemon=True).start()

    def _start_global_hotkey(self) -> None:
        if os.name != "nt":
            return

        def loop() -> None:
            u32 = ctypes.windll.user32
            self._hotkey_tid = int(ctypes.windll.kernel32.GetCurrentThreadId())
            if not u32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_SPACE):
                return
            msg = wintypes.MSG()
            try:
                while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                        self.log_queue.put(("hotkey", ""))
            finally:
                u32.UnregisterHotKey(None, HOTKEY_ID)

        threading.Thread(target=loop, daemon=True).start()

    def toggle_voice(self) -> None:
        if self.wake_mode or self.listening:
            self.wake_mode = False
            self.wake_awaiting_cmd = False
            self._cancel_voice()
            return
        if self.running:
            return
        if not ab.read_user_env_var("GEMINI_API_KEY"):
            self._add_feed_message("Error", "Missing GEMINI_API_KEY for voice input.", ERROR)
            self._set_status("offline", "Missing GEMINI_API_KEY")
            return
        self.wake_mode = True
        self.wake_awaiting_cmd = False
        self._start_voice_chunk()

    def _schedule_wake_restart(self, delay_ms: int = 180) -> None:
        if not self.wake_mode or self.running or self.listening:
            return
        if self._restart_job:
            try:
                self.root.after_cancel(self._restart_job)
            except Exception:
                pass
        self._pending_restart = True

        def _fire() -> None:
            self._restart_job = None
            self._pending_restart = False
            self._start_voice_chunk()

        self._restart_job = self.root.after(delay_ms, _fire)

    def _start_voice_chunk(self) -> None:
        if not self.wake_mode or self.running or self.listening:
            return
        # Self-echo guard: never capture Alice's own TTS voice!
        if self.tts.in_echo_guard(0.55):
            self._schedule_wake_restart(260)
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
            tmp = Path(tempfile.gettempdir()) / "alice_voice.wav"
            tmp.unlink(missing_ok=True)
            self.voice_wav_path = tmp
            rec = ab.WaveInRecorder(dev_id, max_seconds=ab.MAX_RECORD_SECONDS)
            rc = rec.start()
            if rc != 0:
                self._log_event("MIC_RETRY", f"open rc={rc}, retrying")
                self.fsm.transition(VoiceState.RECOVERING, "mic_open_retry", force=True)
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
            in_followup = self.wake_awaiting_cmd or (time.monotonic() < self._follow_up_until)
            self._adaptive_threshold = 280 if in_followup else 380
            self.fsm.transition(VoiceState.LISTENING, "mic_started", force=True)
            if in_followup:
                self._set_status("listening", "Listening for follow-up…")
            else:
                self._set_status("listening", "Say “Alice” + any command.")
            self._vad_job = self.root.after(60, self._poll_vad)
        except Exception as exc:
            self.listening = False
            self.fsm.transition(VoiceState.ERROR, str(exc), force=True)
            self._log_event("MIC_ERROR", str(exc))
            self._schedule_wake_restart(450)

    def _poll_vad(self) -> None:
        if not self.listening or self.recorder is None:
            return
        try:
            peak = self.recorder.poll_recent_peak()
            now = time.monotonic()
            elapsed = now - self._record_started_at
            if elapsed < 0.20:
                self._noise_samples.append(peak)
                baseline = sorted(self._noise_samples)[len(self._noise_samples) // 2]
                cap = 700 if self.wake_awaiting_cmd else 950
                floor = 260 if self.wake_awaiting_cmd else 300
                self._adaptive_threshold = min(cap, max(floor, int(baseline * 2.1)))
            else:
                norm = min(1.0, max(0.0, (peak - 100) / 3400.0))
                if peak >= self._adaptive_threshold:
                    self._speech_detected = True
                    self._last_speech_at = now
                    lvl = max(0.28, norm)
                    self.main_wave.push_level(lvl)
                    self.floating.wave.push_level(lvl)
                elif self._speech_detected:
                    self.main_wave.push_level(norm * 0.35)
                    self.floating.wave.push_level(norm * 0.35)

            if self._speech_detected and (now - self._last_speech_at) >= ab.VAD_SILENCE_STOP_S:
                self._finish_voice_recording()
                return
            if not self._speech_detected and elapsed >= (10.0 if self.wake_awaiting_cmd else 14.0):
                if self.recorder is not None:
                    self.recorder.abort()
                    self.recorder = None
                self.listening = False
                self.wake_awaiting_cmd = False
                self._schedule_wake_restart(120)
                return
            if self._speech_detected and elapsed >= (12.0 if self.wake_awaiting_cmd else 7.5):
                self._finish_voice_recording()
                return
            self._vad_job = self.root.after(60, self._poll_vad)
        except Exception as exc:
            self.listening = False
            self._log_event("VAD_ERROR", str(exc))
            self._schedule_wake_restart(300)

    def _wake_watchdog(self) -> None:
        try:
            if self.fsm.is_timed_out():
                self._log_event("WATCHDOG", f"State {self.fsm.state.value} timed out — recovering")
                self.fsm.transition(VoiceState.RECOVERING, "timeout", force=True)
                self._transcribing = False
                self.tts.stop()
                if self.wake_mode and not self.running and not self.listening:
                    self._schedule_wake_restart(150)
            elif self.wake_mode and not self.running and not self.listening and not self._pending_restart and not self._transcribing and not self.tts.is_speaking:
                if (time.monotonic() - self._last_chunk_at) > 2.0:
                    self._schedule_wake_restart(100)
        except Exception:
            pass
        self.root.after(1500, self._wake_watchdog)

    def _finish_voice_recording(self) -> None:
        if not self.listening:
            return
        if self._vad_job:
            try:
                self.root.after_cancel(self._vad_job)
            except Exception:
                pass
            self._vad_job = None
        self.listening = False
        self._transcribing = True
        self._transcribe_started_at = time.monotonic()
        rid = self.fsm.new_request()
        self.fsm.transition(VoiceState.TRANSCRIBING, "speech_ended", force=True)
        was_awaiting = self.wake_awaiting_cmd or (time.monotonic() < self._follow_up_until)
        self._set_status("thinking", "Processing speech…")

        wav = self.voice_wav_path
        rec = self.recorder
        self.recorder = None
        nbytes = rec.stop_and_save(wav) if (rec and wav) else 0
        api_key = ab.read_user_env_var("GEMINI_API_KEY") or ""
        ctx_text = self.memory.recent_context_text(limit=6)

        def worker() -> None:
            t0 = time.monotonic()
            try:
                if wav is None or not wav.is_file() or nbytes < 1000:
                    self.log_queue.put(("wake_resume", ""))
                    return
                peak, _ = ab.measure_wav_peak(wav)
                if peak < 15:
                    self.log_queue.put(("wake_resume", ""))
                    return
                heard, cmds, reply = ab.transcribe_wav_with_gemini(wav, api_key, context_text=ctx_text)
                dur_ms = (time.monotonic() - t0) * 1000
                if not heard and not cmds and not reply:
                    self.log_queue.put(("log_ev", f"VOICE_EMPTY|No speech recognized ({round(dur_ms)}ms)"))
                    self.log_queue.put(("wake_resume", ""))
                    return
                self.log_queue.put(("voice_ok", json.dumps({"rid": rid, "heard": heard, "commands": cmds, "reply": reply, "awaiting": was_awaiting, "ms": round(dur_ms)})))
            except Exception as exc:
                self.log_queue.put(("voice_err", str(exc)))
            finally:
                self._transcribing = False
                if wav and wav.exists():
                    wav.unlink(missing_ok=True)

        threading.Thread(target=worker, daemon=True).start()

    def _cancel_voice(self) -> None:
        for job in (self._restart_job, self._vad_job):
            if job:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        self._restart_job = None
        self._vad_job = None
        self._pending_restart = False
        if self.recorder is not None:
            self.recorder.abort()
            self.recorder = None
        self.listening = False
        self.overlay.hide()
        self._set_status("ready", "Click the mic or type a command to begin.")

    def stop_all(self) -> None:
        self.wake_mode = False
        self.wake_awaiting_cmd = False
        self._follow_up_until = 0.0
        self.tts.stop()
        self._cancel_voice()
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
            except Exception:
                pass
        self.running = False
        self._set_screen_viewing(False)
        self.stop_main_btn.pack_forget()
        self.fsm.transition(VoiceState.IDLE, "stop_all", force=True)
        self._set_status("ready", "Stopped.")

    # ── Event Queue ──

    def _drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self.log_queue.get_nowait()
                if kind == "hotkey":
                    self.toggle_voice()
                elif kind == "log_ev":
                    cat, msg = payload.split("|", 1)
                    self._log_event(cat, msg)
                elif kind == "wake_resume":
                    if self.wake_mode and not self.running and not self.listening:
                        self._schedule_wake_restart(160)
                elif kind == "cli_line":
                    self._handle_cli_line(payload)
                elif kind == "cli_done":
                    self.running = False
                    self._set_screen_viewing(False)
                    self.stop_main_btn.pack_forget()
                    code = int(payload)
                    self._set_status("ready" if code == 0 else "offline", "Done." if code == 0 else f"Exited ({code})")
                    if self.wake_mode and not self.listening:
                        self._schedule_wake_restart(260)
                elif kind == "cli_err":
                    self.running = False
                    self._set_screen_viewing(False)
                    self.stop_main_btn.pack_forget()
                    self._add_feed_message("Error", payload, ERROR)
                    self._set_status("offline", "Task error.")
                elif kind == "doctor_done":
                    ok_cap = "Screen capture    ok" in payload
                    ok_key = "found in $GEMINI_API_KEY" in payload
                    self._add_feed_message(
                        "Health Check",
                        f"Screen capture: {'OK' if ok_cap else 'Check'}  ·  Gemini API key: {'Connected' if ok_key else 'Missing'}",
                        SUCCESS if (ok_cap and ok_key) else WARNING,
                    )
                elif kind == "mic_test_done":
                    pk, rms = payload.split("|", 1)
                    ok = int(pk) >= 80
                    self._add_feed_message(
                        "Microphone Test",
                        f"Peak {pk}/32767 (RMS {rms}) — {'Audio detected!' if ok else 'Very quiet — check Settings → Microphone.'}",
                        SUCCESS if ok else WARNING,
                    )
                    self._set_status("ready", "Mic test finished.")
                elif kind == "run_cmds":
                    data = json.loads(payload)
                    self._execute_commands(data["commands"], data["provider"])
                elif kind == "voice_ok":
                    data = json.loads(payload)
                    rid = str(data.get("rid") or self.fsm.request_id or "-")
                    heard = data.get("heard", "").strip()
                    reply = str(data.get("reply") or "").strip()
                    cmds = [c for c in data.get("commands", []) if c.strip()]
                    dur_ms = data.get("ms")
                    was_awaiting = bool(data.get("awaiting", False))

                    if not was_awaiting and self.require_wake_var.get():
                        woke, rest = ab.extract_after_wake_word(heard)
                        if not woke:
                            self._log_event("HEARD_IGNORED", f'"{heard}" (no wake word)', req_id=rid, duration_ms=dur_ms)
                            short = heard if len(heard) <= 50 else heard[:47] + "…"
                            self._set_status("listening", f"Ignored: “{short}”")
                            if self.wake_mode:
                                self._schedule_wake_restart(180)
                            return
                        if not rest:
                            self.wake_awaiting_cmd = True
                            self.fsm.transition(VoiceState.WAKE_WORD_DETECTED, "wake_only", force=True)
                            self._log_event("WAKE", f'"{heard}" -> awaiting command', req_id=rid, duration_ms=dur_ms)
                            self._add_feed_message("Alice", "I'm listening.", ACCENT_BLUE)
                            self._speak("I'm listening.", enter_follow_up=True)
                            if self.wake_mode and not self.tts_var.get():
                                self._schedule_wake_restart(100)
                            return
                        cmds = [re.sub(r"\b(?:hey|ok|hi)?\s*(?:alice|alys|alis|alise)\b", "", c, flags=re.IGNORECASE).strip(" ,;:.!?") for c in cmds]
                        cmds = [c for c in cmds if c] or ([rest] if rest else [])
                        heard = rest

                    self.wake_awaiting_cmd = False
                    display = heard or ", ".join(cmds)
                    self.memory.add("user", display, commands=cmds)
                    self._log_event("CMD", f'heard="{display}" commands={cmds}', req_id=rid, duration_ms=dur_ms)

                    # Pure conversational reply (e.g. "thank you" / "hello")
                    if not cmds and reply:
                        self._add_feed_message("You (voice)", display, ACCENT_BLUE)
                        self._add_feed_message("Alice", reply, SUCCESS)
                        self.overlay.show_subtitle(ai_text=reply, user_text=display, auto_hide_ms=5000)
                        self._speak(reply, enter_follow_up=True)
                        if self.wake_mode and not self.tts_var.get():
                            self._schedule_wake_restart(260)
                        return

                    if self.auto_run_var.get() and cmds:
                        self._add_feed_message("You (voice)", display, ACCENT_BLUE)
                        self.overlay.show_subtitle(ai_text=" → ".join(cmds), user_text=display, auto_hide_ms=4200)
                        self.fsm.transition(VoiceState.EXECUTING, "execute_commands", force=True)
                        self._execute_commands(cmds, self.provider_var.get().strip())
                        if self.wake_mode and not self.running and not self.tts.is_speaking:
                            self._schedule_wake_restart(260)
                    else:
                        self.task_input.delete("1.0", tk.END)
                        self.task_input.insert("1.0", display)
                        self._set_status("ready", f"Heard: “{display}”")
                        if self.wake_mode:
                            self._schedule_wake_restart(200)
                elif kind == "voice_err":
                    self._log_event("VOICE_ERR", payload)
                    self._add_feed_message("Voice error", payload, ERROR)
                    self._set_status("offline", "Voice error.")
                    if self.wake_mode:
                        self.wake_awaiting_cmd = False
                        self._schedule_wake_restart(1000)
        except queue.Empty:
            pass
        self.root.after(70, self._drain_queue)

    def _on_close(self) -> None:
        self._save_current_prefs()
        self.wake_mode = False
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
    AliceApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
