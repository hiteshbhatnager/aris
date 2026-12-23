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
- **Current status:** Stable (`runs/crash.log` is `0` bytes). **Phase A–D complete:**
  - `app/nova_browser.py`: extension snapshot first, then localhost CDP (`127.0.0.1:9222/9223`, 8 s negative-probe cache; `build_unified_context()` dropped from `420.9 ms` → **`2.3 ms`**).
  - `browser_ext/` + `app/nova_native_host.py`: plain-JS Manifest V3 Chrome/Edge extension + stdlib length-prefixed JSON native host (`HKCU`-only registration via `register_host.py`).
  - **Phase E:** Native Windows `UIAutomationClient` reader (`observe_ui_elements()` in `nova_backend.py`, fixes `BUG-L5`, password-redacted, live-verified `Minimize`/`Restore`/`Close` rects in `3.4 s`) + bidirectional native messaging command/result queue (`enqueue_extension_command` → `pending_cmd` → `cmd_result` in `nova_browser.py` & `nova_native_host.py`).
  - **Phase G:** Persistent lazy-started PowerShell UIA worker (`_PersistentUIAWorker` + `shutdown_uia_worker()` + `atexit` + `stop_all()`/`_on_close()` cleanup) dropped **fresh** (uncached) UIA observation from `3486.2 ms` → **`199.7 ms`** (**17.5× faster!**), first call `1492.1 ms`, cached **`0.012 ms`**. Automatic `reset_uia_cache()` invalidation after every state-changing action.
  - **Phase H:** Native Windows system tray (`app/nova_tray.py`, `Shell_NotifyIconW`, 64-bit ctypes, pinned `WNDPROC`, `TaskbarCreated` recovery, `signal_existing_instance()`), background operation prefs (`minimize_to_tray`, `close_to_tray`, `start_minimized`, `disable_mic_when_hidden`), `validate_action_consistency()` wired into `_execute_commands()`, fixed `self.tts.is_speaking` property bug (`BUG-A20`), watchdog `RECOVERING`/`EXECUTING` loop (`BUG-A21`), conservative external-send approval guard, planner-error fail-safe (no fabricated vision fallback), generation-stamped fail-closed CLI/doctor events + `_proc_lock` ownership guards.
  - **Universal BYOK Provider Integration:** Added `app/nova_credentials.py` (Windows Credential Manager + DPAPI, provider+endpoint binding) and `app/nova_providers.py` (17 providers, dynamic paginated model discovery, redirect auth-stripping, HTTPS enforcement for remote / HTTP localhost-only, exponential backoff + jitter + `Retry-After`, independent model roles, multiple profiles in `app/nova_profiles.json` with zero plaintext keys, opt-in fallback disabled by default) + Settings → AI Models async UI in `app/nova_app.py`. Verified: `PY_COMPILE_ALL_10=PASS`, `tests/test_nova_providers.py` (**56 assertions** incl. DPAPI roundtrip), `tests/test_nova_regressions.py` (**154 assertions**).
  - **Midnight Aurora PySide6/QML Redesign:** Rollback checkpoint committed at `46b7910` (Tkinter `app/nova_app.py` and `Nova.lnk` preserved untouched until user switches). Installed official `PySide6==6.12.1` on Python `3.14.6`. Built `app/nova_qt.py`, `app/ui/controller.py`, 24 Lucide SVG icons (`app/ui/icons/`), `Theme.qml`, 10 reusable components (`NovaOrb`, `AudioWaveform`, `NavItem`, `Card`, `StatusPill`, `IconBtn`, `ActionButton`, `ToggleSwitch`, `NovaComboBox`, `NovaTextField`), 6 pages (`Home`, `Activity`, `Memory`, `AI Models`, `Settings`, `Diagnostics`), and `FloatingWindow.qml` (`420×86`). Fixed `QQuickStyle.setStyle("Basic")` (0 QML warnings), SVG `Theme.iconsUrl` resolution, UTF-8 encoding, and `1080×640` default height for 150% DPI laptops. Live footprint: **`225.21 MB` WS RAM** (~3.8× lighter than Skydive's `864.6 MB`), **`1.56%` idle CPU** (of 1 core).
  - **Phases I–N (Skydive-Inspired Core Upgrade):** Added `app/nova_safety.py` (`ActionSafetyEvaluator`, `is_credential_window`, `is_prompt_injection_suspect`, `UserTakeoverGuard`), `app/nova_screen.py` (`AdaptiveScreenObserver` w/ SHA-256 change detection & credential exclusion), and `app/nova_voice_stream.py` (honest `select_voice_transport()` + `AutonomousLoopRunner`). Wired into `NovaController` (`app/ui/controller.py`) with live Win32 `GetProcessMemoryInfo` RAM tile. Fixed compact `DiagnosticsPage.qml` clipping (`columns: root.width < 700 ? 2 : 3`, `wrapMode: Text.WrapAnywhere`). Verified: `PY_COMPILE_ALL_14=PASS`, **`244/244`** passing assertions across `test_nova_skydive_core.py` (34), `test_nova_providers.py` (56), and `test_nova_regressions.py` (154). Consolidated `Skydive.md` research notes (public reference `https://openai.com/index/meet-skydive/` — public high-level claims only, not verified internals) into these 4 root `.md` files and archived original externally.
  - **Phase F:** Narrowed `observe_ui_elements()` with `OrCondition` + `2.5 s` per-`hwnd` TTL cache (`UIA_COLD_MS=3486.2 ms` dominated by PowerShell/.NET cold start, **`UIA_WARM_MS=0.02 ms`**). Gemini Live API streaming **deferred** (requires paid per-minute audio billing; `gemini-3.1-flash-lite` free-tier REST preserved). `OpenWakeWord` / `faster-whisper` remain deferred on Python 3.14 Windows (`BUG-L2` open).
  - Official Gemini REST function calling (`call_gemini_function_calling()`, verified `focus_tab` `851 ms`, `media_action:pause`, `chat`), `TaskState`, `ExecutionLoopGuard`, and single-instance Windows mutex (`CreateMutexW`).
- **Pending / Future (only if requested):**
  1. Physical voice verification of Voice Agent Mode echo guard (`0.95 s`), GSMTC pause/resume, and long silence recovery (`BUG-L3`).
  2. Manual 2-step load of `browser_ext/` into normal Chrome/Edge + `register_host.py <EXTENSION_ID>`.
  3. 30-minute idle/active soak & sleep/resume tests.
  4. Portable `.exe` / Inno Setup installer (requires installing PyInstaller / Inno Setup — deferred pending user approval).
  5. User should rotate the Gemini API key previously pasted in early chat history and update `GEMINI_API_KEY`.

## 6. Verified Local OpenAI Skydive Inspection (2026-12-21, Non-Invasive)
- **Method:** Authorized Windows metadata only (`Get-StartApps`, `Get-AppxPackage`, `AppxManifest.xml`, `Get-AuthenticodeSignature`, top-level directory listing, `Get-Process`). **No** Ghidra/binary disassembly, no extraction of proprietary source/assets/credentials, no modification of Skydive.
- **Installation:** MSIX package `OpenAI.Codex` (`26.1215.5372.0`, x64, Store-signed by `OpenAI OpCo, LLC`, Valid Authenticode). Skydive shares the package with ChatGPT under AppID `OpenAI.Codex_2p2nqsd0c76g0!Skydive` (`app\ChatGPT.exe`, `ProductVersion 159.0.8154.113`). Companion runtime: `OpenAI.CodexPrimaryRuntime.v26-1218-836-0`.
- **Confirmed Framework Indicators:** Chromium / Owl Shell multi-process shell (`chrome.dll` ~343 MB, `v8_context_snapshot.bin`, `owl-shell-runtime.json`, ANGLE/Vulkan/DXC rendering).
- **Declared Entry Points (`AppxManifest.xml`):** `App`, `Skydive`, `CodexChromeNativeHost` (`extension-host.exe` — Chrome native messaging host for real browser tab/DOM control), `CodexCoreCommandRunner` (`codex-command-runner.exe` — isolated command runner).
- **Declared Windows Capabilities:** `runFullTrust`, `uiAccess`, `graphicsCaptureProgrammatic`, `graphicsCaptureWithoutBorder`, `internetClient`, `unvirtualizedResources`, `packagedServices`, `localSystemServices`.
- **Live Footprint vs NOVA:**
  - Skydive/ChatGPT (`OpenAI.Codex`): **11 processes**, **864.6 MB** total WS RAM, `309.91 s` cumulative CPU.
  - NOVA: **1 process**, **~53–56 MB** WS RAM (**~16× lighter**), **0.8%** idle CPU of 1 core.
- **Architectural Takeaways for NOVA (future, independent open-source):**
  1. Browser tab/DOM precision (`BUG-L1`) is solved cleanly via a lightweight local **Chrome native messaging / CDP bridge**, not window-title guessing.
  2. Borderless fast screen capture comes from **Windows Graphics Capture** (`graphicsCaptureWithoutBorder`) rather than repeated full-screen GDI screenshots.
  3. Isolated worker/runner process separation prevents native audio/automation crashes from affecting the UI shell.

## 7. External Archives (Outside Active Project)
- Quarantined legacy `alice_*` files & `backup_before_nova/`: `D:\ai projects\nova_quarantine_20261220\`
- Archived historical `.md`/`.txt` reports & `ARES_DIAGNOSTICS\`: `D:\ai projects\nova_archive_20261220\`
