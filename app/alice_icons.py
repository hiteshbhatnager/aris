"""Alice UI Components & Lucide-style vector icon primitives."""

from __future__ import annotations

import ctypes
import math
import os
import tkinter as tk

# Official Alice Color Palette
BG_MAIN = "#080B11"       # Midnight Black
BG_SECONDARY = "#101620"  # Deep Slate
BG_CARD = "#141C29"       # Deep Navy
BG_HOVER = "#1B2638"
PRIMARY_BLUE = "#3B82F6"  # Electric Blue
ACCENT_BLUE = "#60A5FA"   # Ice Blue
TEXT_PRIMARY = "#F1F5F9"  # Soft White
TEXT_MUTED = "#94A3B8"
BORDER = "#243041"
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
    """Crisp Lucide-style stroke icons rendered natively on a Tkinter Canvas."""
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
            x1, y1 = cx + math.cos(ang) * s * 0.52, cy + math.sin(ang) * s * 0.52
            x2, y2 = cx + math.cos(ang) * s * 0.88, cy + math.sin(ang) * s * 0.88
            canvas.create_line(x1, y1, x2, y2, fill=color, width=lw + 0.3, capstyle=tk.ROUND, tags=tags)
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
    elif name == "eye":
        canvas.create_arc(cx - s * 0.9, cy - s * 0.55, cx + s * 0.9, cy + s * 0.9, start=20, extent=140, style=tk.ARC, outline=color, width=lw, tags=tags)
        canvas.create_arc(cx - s * 0.9, cy - s * 0.9, cx + s * 0.9, cy + s * 0.55, start=200, extent=140, style=tk.ARC, outline=color, width=lw, tags=tags)
        canvas.create_oval(cx - s * 0.24, cy - s * 0.24, cx + s * 0.24, cy + s * 0.24, fill=color, outline="", tags=tags)
    elif name == "shield":
        pts = [cx, cy - s * 0.88, cx + s * 0.72, cy - s * 0.52, cx + s * 0.62, cy + s * 0.28, cx, cy + s * 0.88, cx - s * 0.62, cy + s * 0.28, cx - s * 0.72, cy - s * 0.52]
        canvas.create_polygon(pts, outline=color, fill="", width=lw, joinstyle=tk.ROUND, tags=tags)


class AnimatedAliceLogo(tk.Canvas):
    """Original stylized 'A' with curved orbital crossbar — subtle breathing animation."""

    def __init__(self, master: tk.Misc, size: int = 52, bg: str = BG_MAIN, **kw) -> None:
        super().__init__(master, width=size, height=size, bg=bg, highlightthickness=0, bd=0, **kw)
        self.size = size
        self._phase = 0.0
        self._state = "idle"  # idle | listening | thinking | executing | approval | offline
        self._draw()
        self._animate()

    def set_state(self, state: str) -> None:
        self._state = state

    def _animate(self) -> None:
        if not self.winfo_exists():
            return
        speed = {"idle": 0.06, "listening": 0.22, "thinking": 0.28, "executing": 0.24, "approval": 0.14, "offline": 0.02}.get(self._state, 0.06)
        self._phase += speed
        self._draw()
        self.after(55, self._animate)

    def _draw(self) -> None:
        self.delete("all")
        sz = self.size
        cx, cy = sz / 2.0, sz / 2.0
        pad = sz * 0.06
        draw_rounded_rect(self, pad, pad, sz - pad, sz - pad, r=int(sz * 0.26), fill=BG_MAIN, outline=BORDER, width=1.2)

        # Subtle orbital ring (rotates gently when active)
        orbit_color = {
            "listening": ACCENT_BLUE,
            "thinking": ACCENT_BLUE,
            "executing": SUCCESS,
            "approval": WARNING,
            "offline": "#475569",
        }.get(self._state, PRIMARY_BLUE)

        rx, ry = sz * 0.36, sz * 0.14
        ox_shift = math.sin(self._phase) * sz * 0.03
        # Curved orbital crossbar behind/across A
        self.create_arc(
            cx - rx, cy - ry + sz * 0.07 + ox_shift,
            cx + rx, cy + ry + sz * 0.07 + ox_shift,
            start=190, extent=165, style=tk.ARC, outline=orbit_color, width=max(1.8, sz * 0.055),
        )

        # Stylized geometric letter 'A'
        stroke = max(2.2, sz * 0.088)
        top_y = sz * 0.22
        bot_y = sz * 0.77
        span_x = sz * 0.24
        self.create_line(
            cx - span_x, bot_y, cx, top_y, cx + span_x, bot_y,
            fill=PRIMARY_BLUE if self._state != "offline" else "#64748B",
            width=stroke, capstyle=tk.ROUND, joinstyle=tk.ROUND,
        )

        # Front sweeping accent arc + subtle orbiting node dot
        self.create_arc(
            cx - rx, cy - ry + sz * 0.07 + ox_shift,
            cx + rx, cy + ry + sz * 0.07 + ox_shift,
            start=25, extent=135, style=tk.ARC, outline=ACCENT_BLUE if self._state != "offline" else "#64748B",
            width=max(1.4, sz * 0.04),
        )
        dot_ang = self._phase if self._state in ("listening", "thinking", "executing") else 0.7
        dx = cx + math.cos(dot_ang) * rx * 0.92
        dy = cy + sz * 0.07 + math.sin(dot_ang) * ry * 0.92
        dr = max(1.6, sz * 0.045)
        self.create_oval(dx - dr, dy - dr, dx + dr, dy + dr, fill=TEXT_PRIMARY if self._state != "offline" else "#94A3B8", outline="")


class IconButton(tk.Canvas):
    """Minimal rounded hoverable button using crisp Lucide-style icons."""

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
