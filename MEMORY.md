# MEMORY.md — NOVA Persistent Development Memory

> Development continuity file for AI coding agents. **Do not store API keys or secrets here.** Runtime conversation memory lives separately in `runs/nova_memory.sqlite`.

## 1. Established User Requirements
- **Name & Branding:** **NOVA** (`"Intelligence in motion."`), geometric `N` + four-point star logo, Midnight Black (`#080B11`) & Electric Blue (`#3B82F6`) / Ice Blue (`#60A5FA`) theme.
- **Languages:** English, Hindi (Devanagari), and informal Hinglish (Roman Hindi / WhatsApp style) with natural matching-language replies (`language_mode: "auto"`).
- **Interaction Modes:** **Subtitle Mode** (default) and **Voice Agent Mode** (TTS + echo guard + auto follow-up), sharing the same memory, intelligence, and tools.
- **Visual Computer Control:** `automation_mode: "visual"`, `cursor_speed: "fast"` (`0.16s`), `highlight_targets: true`, smooth real cursor movement and blue target rings.
- **Voice Defaults:** `auto_run_voice: true`, `end_of_speech_silence_s: 0.8` (adaptive `+0.25s` for longer sentences), `follow_up_window_s: 20.0`, `initial_speech_timeout_s: 10.0`, `auto_follow_up: true`.
- **Context Defaults:** `context_lifetime: 1800` (30 min, separate from 20 s mic follow-up), `reuse_browser_tabs: true`, `task_context_memory: true`.
- **Cost & Footprint:** Free-first (no paid services without approval), lightweight on Windows 11 / Intel i5 11th gen / 16 GB RAM / Iris Xe, minimal root clutter (max 4 `.md` files).

## 2. Project History & Key Decisions
- Started by installing **Freefall v0.3.0** (`C:\Program Files\Freefall\`) and building a custom Python/Tkinter desktop wrapper (historically named Freefall → Jarvis → Aris → Alice → Ares → **NOVA**).
- Refactored into 4 clean modules (`nova_engine.py`, `nova_backend.py`, `nova_icons.py`, `nova_app.py`) using zero extra pip packages.
- Repaired critical `BUG-A1` (`_drain_queue` early `return`), `BUG-A14` (unquoted `Nova.lnk` spaces), `BUG-A15` (destroyed `hero_logo` `TclError` → WinMM GC UAF `0xc0000005`), and `BUG-A16` (blind media toggle → native WinRT GSMTC).
- Replaced 55 ms idle full-canvas redraws with static idle rendering + `coords()` updates → idle CPU dropped from **`24.2%` → `0.8%`** of 1 core (`~53–56 MB` WS RAM).
- **Hardware discovery:** Laptop has two mics — Intel Smart Sound array (unmuted, auto-selected) and Realtek external mic (default, muted). Direct WinMM targeting Intel array solved silent recordings.

## 3. Repository Selection Rationale
- **Used:** Freefall v0.3.0 CLI (on-demand visual screen agent), Gemini `gemini-3.1-flash-lite` REST API (`x-goog-api-key`), Windows 11 WinRT GSMTC (distinct media control via PowerShell), Python stdlib `sqlite3` (structured memory persistence).
- **Rejected / Deferred (with reason):** `pipecat-ai/pipecat` & `livekit/agents` (Python 3.11–3.12, heavy overlapping WebRTC stacks), `SYSTRAN/faster-whisper` (`CTranslate2` lacks Python 3.14 Windows wheels), `mem0ai/mem0` (heavy vector DB), `microsoft/OmniParser` (PyTorch/YOLO/Florence-2 heavy for Iris Xe), `microsoft/UFO` & `Agent-S` (overlap Freefall CLI), `pywinrt`/`py-now-playing` (built-in WinRT GSMTC works with zero installs).

## 4. Failed Approaches (Do Not Repeat)
- Calling `mciSendString` for recording (always recorded muted default Realtek mic).
- Passing `app.auto_run_var.set(False)` inside `tests/test_nova_regressions.py` without stubbing `nb.save_prefs` (silently disabled voice execution in live `nova_prefs.json`).
- Including specific song examples like `"play Arijit Singh songs"` inside the Gemini STT prompt (caused hallucination/echo bias in Voice Agent Mode).
- Calling `_drain_queue()` manually in tests (hid `BUG-A1` early `return` bug).

## 5. Current Status & Next Priorities
- **Current status:** Stable, running cleanly (`runs/crash.log` is `0` bytes since `BUG-A15`).
- **Pending / Future (only if requested):**
  1. Physical voice verification of Voice Agent Mode echo guard (`0.95 s`), GSMTC pause/resume, and long silence recovery.
  2. Native Windows system tray icon + single-instance mutex (`CreateMutexW`).
  3. Optional UI Automation tree reader (`IUIAutomation`) for reading internal form field values before calling Freefall vision.
  4. Standalone `.exe` / installer packaging.
  5. User should rotate the Gemini API key previously pasted in early chat history and update `GEMINI_API_KEY`.

## 6. External Archives (Outside Active Project)
- Quarantined legacy `alice_*` files & `backup_before_nova/`: `D:\ai projects\nova_quarantine_20261220\`
- Archived historical `.md`/`.txt` reports & `ARES_DIAGNOSTICS\`: `D:\ai projects\nova_archive_20261220\`
