"""NOVA UI Components, Design Tokens & Geometric 'N' + Four-Point Star Logo.

Performance: Static rendering at idle (0 timers burning CPU during standby!).
Animations run ONLY during active states (listening, thinking, executing, transcribing).
"""

from __future__ import annotations

import ctypes
import math
import os
import tkinter as tk

# Official NOVA Design System Palette
BG_MAIN = "#080B11"        # Midnight Black
BG_SECONDARY = "#101620"   # Secondary background
BG_CARD = "#141C29"        # Surface
BG_ELEVATED = "#1A2433"    # Elevated surface
BG_HOVER = "#1E2B3E"
PRIMARY_BLUE = "#3B82F6"   # Primary accent
ACCENT_BLUE = "#60A5FA"    # Secondary accent (Ice Blue)
TEXT_PRIMARY = "#F1F5F9"
TEXT_MUTED = "#94A3B8"
TEXT_DIM = "#64748B"
BORDER = "#243041"
BORDER_SUBTLE = "#1C2635"
BORDER_ACTIVE = "#334A6B"
SUCCESS = "#22C55E"
SUCCESS_BG = "#0F2418"
WARNING = "#F59E0B"
WARNING_BG = "#261E0E"
ERROR = "#EF4444"
ERROR_BG = "#2A1215"
TRANSPARENT_KEY = "#010203"

FONT_FAMILY = "Segoe UI"


def apply_win11_window_style(win: tk.Misc) -> None:
    """Native Windows 11 rounded corners + dark title bar via DWM."""
    if os.name != "nt":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.windll.dwmapi
        val = ctypes.c_int(2)  # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(val), ctypes.sizeof(val))
        dark = ctypes.c_int(1)  # DWMWA_USE_IMMERSIVE_DARK_MODE
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
    except Exception:
        pass


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    r: int = 12,
    fill: str = "",
    outline: str = "",
    width: float = 1,
    tags: str = "",
) -> int:
    r = max(2, min(r, int((x2 - x1) / 2), int((y2 - y1) / 2)))
    pts = [
        x1 + r, y1, x2 - r, y1,
        x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r,
        x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=width, tags=tags)


def draw_lucide_icon(
    canvas: tk.Canvas,
    cx: float,
    cy: float,
    name: str,
    color: str = TEXT_PRIMARY,
    size: float = 16,
    tags: str = "",
) -> None:
    s = size / 2.0
    lw = 1.7
    if name == "home":
        canvas.create_line(cx - s, cy - 0.5, cx, cy - s, cx + s, cy - 0.5, fill=color, width=lw, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)
        canvas.create_line(cx - s * 0.72, cy + 0.5, cx - s * 0.72, cy + s * 0.9, cx + s * 0.72, cy + s * 0.9, cx + s * 0.72, cy + 0.5, fill=color, width=lw, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)
    elif name == "plus":
        canvas.create_line(cx - s * 0.75, cy, cx + s * 0.75, cy, fill=color, width=lw, capstyle=tk.ROUND, tags=tags)
        canvas.create_line(cx, cy - s * 0.75, cx, cy + s * 0.75, fill=color, width=lw, capstyle=tk.ROUND, tags=tags)
    elif name == "history":
        canvas.create_oval(cx - s * 0.85, cy - s * 0.85, cx + s * 0.85, cy + s * 0.85, outline=color, width=lw, tags=tags)
        canvas.create_line(cx, cy - s * 0.45, cx, cy, cx + s * 0.38, cy + s * 0.25, fill=color, width=lw, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)
    elif name == "settings":
        canvas.create_oval(cx - s * 0.36, cy - s * 0.36, cx + s * 0.36, cy + s * 0.36, outline=color, width=lw, tags=tags)
        for k in range(6):
            ang = k * math.pi / 3.0
            canvas.create_line(
                cx + math.cos(ang) * s * 0.52, cy + math.sin(ang) * s * 0.52,
                cx + math.cos(ang) * s * 0.88, cy + math.sin(ang) * s * 0.88,
                fill=color, width=lw + 0.3, capstyle=tk.ROUND, tags=tags,
            )
    elif name == "activity":
        canvas.create_line(cx - s * 0.9, cy, cx - s * 0.45, cy, cx - s * 0.18, cy - s * 0.7, cx + s * 0.18, cy + s * 0.7, cx + s * 0.45, cy, cx + s * 0.9, cy, fill=color, width=lw, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)
    elif name == "mic":
        canvas.create_oval(cx - s * 0.34, cy - s * 0.88, cx + s * 0.34, cy - s * 0.12, fill=color, outline="", tags=tags)
        canvas.create_rectangle(cx - s * 0.34, cy - s * 0.5, cx + s * 0.34, cy + s * 0.15, fill=color, outline="", tags=tags)
        canvas.create_arc(cx - s * 0.65, cy - s * 0.38, cx + s * 0.65, cy + s * 0.52, start=180, extent=180, style=tk.ARC, outline=color, width=lw, tags=tags)
        canvas.create_line(cx, cy + s * 0.52, cx, cy + s * 0.9, fill=color, width=lw, capstyle=tk.ROUND, tags=tags)
        canvas.create_line(cx - s * 0.35, cy + s * 0.9, cx + s * 0.35, cy + s * 0.9, fill=color, width=lw, capstyle=tk.ROUND, tags=tags)
    elif name == "send":
        canvas.create_line(cx - s * 0.65, cy, cx + s * 0.55, cy, fill=color, width=lw + 0.4, capstyle=tk.ROUND, tags=tags)
        canvas.create_line(cx + s * 0.05, cy - s * 0.52, cx + s * 0.62, cy, cx + s * 0.05, cy + s * 0.52, fill=color, width=lw + 0.4, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)
    elif name == "stop":
        r = s * 0.52
        canvas.create_rectangle(cx - r, cy - r, cx + r, cy + r, fill=color, outline="", tags=tags)
    elif name == "check":
        canvas.create_line(cx - s * 0.65, cy + s * 0.05, cx - s * 0.18, cy + s * 0.55, cx + s * 0.72, cy - s * 0.48, fill=color, width=lw + 0.6, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)
    elif name == "x":
        r = s * 0.52
        canvas.create_line(cx - r, cy - r, cx + r, cy + r, fill=color, width=lw + 0.4, capstyle=tk.ROUND, tags=tags)
        canvas.create_line(cx + r, cy - r, cx - r, cy + r, fill=color, width=lw + 0.4, capstyle=tk.ROUND, tags=tags)
    elif name == "expand":
        canvas.create_line(cx - s * 0.52, cy + s * 0.52, cx + s * 0.52, cy - s * 0.52, fill=color, width=lw, capstyle=tk.ROUND, tags=tags)
        canvas.create_line(cx - s * 0.08, cy - s * 0.52, cx + s * 0.52, cy - s * 0.52, cx + s * 0.52, cy + s * 0.08, fill=color, width=lw, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)
    elif name == "minimize":
        canvas.create_line(cx - s * 0.6, cy + s * 0.25, cx + s * 0.6, cy + s * 0.25, fill=color, width=lw + 0.3, capstyle=tk.ROUND, tags=tags)
    elif name == "sidebar":
        canvas.create_rectangle(cx - s * 0.82, cy - s * 0.68, cx + s * 0.82, cy + s * 0.68, outline=color, width=lw, tags=tags)
        canvas.create_line(cx - s * 0.26, cy - s * 0.68, cx - s * 0.26, cy + s * 0.68, fill=color, width=lw, tags=tags)
    elif name == "shield":
        pts = [cx, cy - s * 0.88, cx + s * 0.72, cy - s * 0.52, cx + s * 0.62, cy + s * 0.28, cx, cy + s * 0.88, cx - s * 0.62, cy + s * 0.28, cx - s * 0.72, cy - s * 0.52]
        canvas.create_polygon(pts, outline=color, fill="", width=lw, joinstyle=tk.ROUND, tags=tags)


class AnimatedNovaLogo(tk.Canvas):
    """Geometric letter 'N' + subtle four-point star/nova motif.

    CPU-optimized: ZERO timer callbacks while idle/ready/standby/offline!
    """

    _ACTIVE_STATES = {"listening", "thinking", "transcribing", "executing"}

    def __init__(self, master: tk.Misc, size: int = 52, bg: str = BG_MAIN, **kw) -> None:
        super().__init__(master, width=size, height=size, bg=bg, highlightthickness=0, bd=0, **kw)
        self.size = size
        self._phase = 0.0
        self._state = "idle"
        self._anim_job: str | None = None
        self._star_id: int | None = None
        self._draw_static()
        self.bind("<Destroy>", self._on_destroy)

    def _on_destroy(self, _e=None) -> None:
        self._stop_timer()

    def _stop_timer(self) -> None:
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None

    def set_state(self, state: str) -> None:
        if not self.winfo_exists():
            self._stop_timer()
            return
        if state == self._state:
            return
        self._state = state
        try:
            self._draw_static()
            if state in self._ACTIVE_STATES and self.winfo_viewable():
                if self._anim_job is None:
                    self._anim_job = self.after(120, self._tick)
            else:
                self._stop_timer()
        except tk.TclError:
            self._stop_timer()

    def _tick(self) -> None:
        self._anim_job = None
        if not self.winfo_exists() or self._state not in self._ACTIVE_STATES:
            return
        self._phase += 0.28
        if self._star_id is not None and self.winfo_viewable():
            sz = self.size
            pulse = 1.0 + 0.16 * math.sin(self._phase)
            sx = sz * 0.77
            sy = sz * 0.23
            r = sz * 0.095 * pulse
            ir = r * 0.28
            pts = [sx, sy - r, sx + ir, sy - ir, sx + r, sy, sx + ir, sy + ir,
                   sx, sy + r, sx - ir, sy + ir, sx - r, sy, sx - ir, sy - ir]
            self.coords(self._star_id, *pts)
        self._anim_job = self.after(120, self._tick)

    def _draw_static(self) -> None:
        self.delete("all")
        sz = self.size
        pad = sz * 0.05
        stroke = max(2.2, sz * 0.105)
        n_color = {
            "listening": ACCENT_BLUE,
            "thinking": PRIMARY_BLUE,
            "transcribing": PRIMARY_BLUE,
            "executing": SUCCESS,
            "approval": WARNING,
            "offline": "#64748B",
            "error": ERROR,
        }.get(self._state, PRIMARY_BLUE)
        star_color = {
            "executing": SUCCESS,
            "approval": WARNING,
            "offline": "#94A3B8",
            "error": ERROR,
        }.get(self._state, ACCENT_BLUE)

        draw_rounded_rect(self, pad, pad, sz - pad, sz - pad, r=int(sz * 0.25), fill=BG_MAIN, outline=BORDER, width=1.2)

        # Geometric letter 'N'
        lx = sz * 0.30
        rx = sz * 0.70
        ty = sz * 0.28
        by = sz * 0.76
        self.create_line(lx, by, lx, ty, rx, by, rx, ty + sz * 0.06,
                         fill=n_color, width=stroke, capstyle=tk.ROUND, joinstyle=tk.ROUND)

        # Crisp four-point nova star at upper-right corner
        sx = sz * 0.77
        sy = sz * 0.23
        r = sz * 0.095
        ir = r * 0.28
        pts = [sx, sy - r, sx + ir, sy - ir, sx + r, sy, sx + ir, sy + ir,
               sx, sy + r, sx - ir, sy + ir, sx - r, sy, sx - ir, sy - ir]
        self._star_id = self.create_polygon(pts, fill=star_color, outline="")


class IconButton(tk.Canvas):
    def __init__(
        self,
        master: tk.Misc,
        icon: str,
        command,
        size: int = 34,
        bg_outer: str = BG_CARD,
        fill: str = BG_SECONDARY,
        hover_fill: str = BG_HOVER,
        icon_color: str = TEXT_PRIMARY,
        border: str = BORDER,
        circular: bool = True,
        **kw,
    ) -> None:
        super().__init__(master, width=size, height=size, bg=bg_outer, highlightthickness=0, bd=0, cursor="hand2", **kw)
        self.size = size
        self.icon = icon
        self.command = command
        self.fill = fill
        self.hover_fill = hover_fill
        self.icon_color = icon_color
        self.border = border
        self.circular = circular
        self._hovered = False
        self._draw()
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", lambda _e: self.command())

    def _set_hover(self, on: bool) -> None:
        self._hovered = on
        self._draw()

    def configure_icon(self, icon: str | None = None, fill: str | None = None, icon_color: str | None = None, border: str | None = None) -> None:
        if icon is not None:
            self.icon = icon
        if fill is not None:
            self.fill = fill
        if icon_color is not None:
            self.icon_color = icon_color
        if border is not None:
            self.border = border
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        sz = self.size
        f = self.hover_fill if self._hovered else self.fill
        if self.circular:
            self.create_oval(2, 2, sz - 2, sz - 2, fill=f, outline=self.border, width=1)
        else:
            draw_rounded_rect(self, 2, 2, sz - 2, sz - 2, r=9, fill=f, outline=self.border, width=1)
        draw_lucide_icon(self, sz / 2, sz / 2, self.icon, color=self.icon_color, size=sz * 0.46)
