# BUGS.md — Centralized NOVA Bug Tracker

> Statuses: `OPEN` · `INVESTIGATING` · `IN PROGRESS` · `FIXED` · `VERIFIED` · `BLOCKED` · `REGRESSION`

## Active / Open Limitations

| ID | Title | Severity | Status | Description & Next Step |
|---|---|---|---|---|
| `BUG-L1` | Background tab hidden inside same Chrome window | LOW | `FIXED` | Added zero-dep localhost CDP bridge (`app/nova_browser.py`) wired into `focus_existing_tab_or_window()`, `navigate_in_existing_tab_or_open()`, and `format_observation_for_ai()`. Works on hidden background tabs when Chrome/Edge is launched with `--remote-debugging-port=9222`; gracefully falls back to `EnumWindows` otherwise. |
| `BUG-L2` | Offline local wake-word unavailable on Python 3.14 | LOW | `OPEN` | Wake-word detection is cloud-backed opt-in (Gemini STT). `faster-whisper`/`openwakeword` require Python 3.11–3.12 wheels or C++ toolchains. |
| `BUG-L3` | Voice Agent Mode TTS room-acoustics echo guard | MEDIUM | `IN PROGRESS` | Echo guard was raised to `0.95 s` and STT prompt example bias was removed. Needs manual room-acoustics verification by user with Voice Agent Mode enabled. |
| `BUG-L4` | Native Windows system tray icon & single-instance activation | LOW | `VERIFIED` | Implemented `app/nova_tray.py` (`Shell_NotifyIconW`, 64-bit ctypes, pinned `WNDPROC`, `TaskbarCreated` Explorer restart recovery, full menu, dynamic status tooltips) + `signal_existing_instance()` via `PostMessageW` + background settings (`minimize_to_tray`, `close_to_tray`, `start_minimized`, `disable_mic_when_hidden`). Verified live: duplicate `Nova.lnk` launch logged `activated_existing=True` with 1 `pythonw.exe` (`PID 34832`, `58.33 MB` WS). |
| `BUG-L5` | Deep UI Automation form field inspection | LOW | `FIXED` | Implemented zero-dep native Windows `UIAutomationClient` reader (`observe_ui_elements()` in `nova_backend.py`) wired into `build_unified_context(include_ui=True)`. Redacts `IsPassword` fields (`[REDACTED_PASSWORD]`). Verified live (`Minimize`/`Restore`/`Close` rects in `3.4 s`). |

---

## Resolved & Verified Bugs (Regression Prevention)

| ID | Severity | Title & Root Cause | Fix & File(s) | Status |
|---|---|---|---|---|
| `BUG-A1` | CRITICAL | `_drain_queue()` early `return` killed Tkinter polling timer on `HEARD_IGNORED`, `WAKE`-only, and conversational replies | `_process_single_event()` + `try/finally` single-timer rescheduling (`70 ms`, batch cap `25`) + watchdog heartbeat (`nova_app.py`) | `VERIFIED` (`mainloop()` test) |
| `BUG-A2` | HIGH | Inconsistent `Alice`/`Ares`/`Jarvis` wake-word aliases; `Ares` not stripped | Centralized `NOVA` prefix-only wake-word config (`nova_engine.py`) | `VERIFIED` |
| `BUG-A3` | HIGH | Unstructured `"followup"`/`"idle"` TTS payloads bypassed `session_gen` guard | Structured `fsm.make_event("wake_resume", gen=..., mode=...)` + `cancelled` flag (`nova_engine.py`, `nova_app.py`) | `VERIFIED` |
| `BUG-A4` | HIGH | `reset_voice_engine()` didn't filter stale voice events or verify drain loop | Selective stale-voice filtering + `_ensure_drain_loop()` (`nova_app.py`) | `VERIFIED` |
| `BUG-A5` | HIGH | `stop_all()` didn't bump `session_gen`, clear `_transcribing`, or clear `pending_approval` | Full cancellation of session, flags, timers, TTS, Freefall proc & approval bar (`nova_app.py`) | `VERIFIED` |
| `BUG-A6` | MEDIUM | Hardcoded Gemini STT model + `?key=` in URL query string | Configurable `stt_model` + `x-goog-api-key` header (`nova_backend.py`) | `VERIFIED` |
| `BUG-A7` | MEDIUM | `_on_close()` didn't stop TTS or cancel all timer handles | Sets `_closing=True`, stops TTS, cancels all timers, posts `WM_QUIT` (`nova_app.py`) | `VERIFIED` |
| `BUG-A8` | MEDIUM | Global `bind_all("<MouseWheel>")` scrolled hidden Home feed | Page-specific `_page_canvases` scrolling (`nova_app.py`) | `VERIFIED` |
| `BUG-A9` | SEC | `validate_tool_call()` imported but unused | `classify_command_to_tool()` + `validate_tool_call()` + `validate_action_consistency()` enforced (`nova_engine.py`, `nova_app.py`) | `VERIFIED` |
| `BUG-A10` | LOW | Typed Hindi command dropped `ConversationMemory` context | Passes `recent_context_text()` and records typed turns (`nova_app.py`) | `VERIFIED` |
| `BUG-A11` | LOW | Monkey-patched `FloatingAssistant.on_minimize` out of sync | Clean `_hide_floating()` / `_show_floating()` callbacks (`nova_app.py`) | `VERIFIED` |
| `BUG-A12` | LOW | Unchecked WinMM return codes | Full return-code checks across all 8 WinMM calls + partial-init unwind (`nova_backend.py`) | `VERIFIED` |
| `BUG-A13` | SEC | Unsafe PowerShell string interpolation in app closer/TTS | Env-var parameter passing (`$env:NOVA_*`) (`nova_backend.py`, `nova_engine.py`) | `VERIFIED` |
| `BUG-A14` | CRITICAL | Unquoted `Nova.lnk` `Arguments` failed silently on spaces (`d:\ai`, exit code 2) | Rebuilt `Nova.lnk` with quoted args + `runs/startup.log` + fatal `MessageBoxW` dialog (`nova_app.py`) | `VERIFIED` |
| `BUG-A15` | CRITICAL | Destroyed `hero_logo` / `sidebar_apps_lbl` `TclError` → un-aborted `WaveInRecorder` GC UAF → native `0xc0000005` crash | `winfo_exists()` guards, 64-bit WinMM `argtypes`/`restype`, `_ACTIVE_WAVEIN_REFS` GC pinning, `faulthandler` `runs/crash.log` (`nova_app.py`, `nova_icons.py`, `nova_backend.py`) | `VERIFIED` (15× mic stress, `crash.log` = 0 bytes) |
| `BUG-A16` | HIGH | `open YouTube and play music` mapped to blind `VK_MEDIA_PLAY_PAUSE`; `pause` toggled; rapid duplicates looped; context lost | Native WinRT GSMTC (`control_windows_media`), `collapse_youtube_play_commands()`, `open_youtube_and_play()`, `focus_existing_tab_or_window()`, `SQLiteMemoryStore` (30m TTL), `ExecutionLoopGuard`, context-enriched Freefall (`nova_backend.py`, `nova_engine.py`, `nova_app.py`) | `VERIFIED` (live Chrome GSMTC) |
| `BUG-A17` | HIGH | Regression test overwrote live `app/nova_prefs.json` with `auto_run_voice: false` | Stubbed `nb.save_prefs` in `tests/test_nova_regressions.py` + restored `auto_run_voice: true` | `VERIFIED` |
| `BUG-A18` | MEDIUM | `SQLiteMemoryStore` didn't explicitly close connection handles on Windows | Explicit `con.close()` in `finally:` blocks (`nova_engine.py`) | `VERIFIED` |
| `BUG-A19` | MEDIUM | `nova_browser.open_tab()` sent HTTP `GET` to `/json/new`, which modern Chrome (`>=111`) rejects with `405` | Changed `open_tab()` to HTTP `PUT` (with `GET` fallback) + added strict localhost host check & `2 MB` WebSocket frame cap (`nova_browser.py`) | `VERIFIED` (real headless Chrome CDP) |
| `BUG-A20` | HIGH | `voice_ok` handler called `self.tts.is_speaking()` even though `WindowsTTS.is_speaking` is a `@property` returning `bool`, raising `TypeError: 'bool' object is not callable` when `auto_run_var=True` | Removed parentheses (`self.tts.is_speaking`) in `nova_app.py` and added `auto_run=True` + `wake_mode=True` `mainloop()` test | `VERIFIED` (`test_nova_regressions.py`) |
| `BUG-A21` | HIGH | Fast commands left FSM stuck in `EXECUTING` when follow-up/wake was off, and `_wake_watchdog()` called `RECOVERING -> RECOVERING` (a no-op in `VoiceStateMachine.transition()`), causing repeated `RECOVERING` timeout loops | Transition `EXECUTING -> IDLE` on fast completion when not waiting for follow-up/planner/CLI; in `_wake_watchdog()`, abort stale recorder/restart timer, reset timed-out `RECOVERING -> IDLE`, bound retries, and settle `IDLE` when `wake_mode=False` (`nova_app.py`) | `VERIFIED` (`test_nova_regressions.py`) |
