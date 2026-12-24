# NOVA — Intelligence in motion.

**Version:** `2.1.0` (`APP_VERSION = "2.1.0"` in `app/nova_engine.py`)  
**Platform:** Windows 11 (64-bit) · Python `3.14.6` · UI: **Midnight Aurora** (`PySide6 6.12.1` / Qt Quick QML) + legacy Tkinter rollback (`app/nova_app.py`)

NOVA is a lightweight, native Windows AI desktop assistant inspired by OpenAI Skydive. It combines hands-free English/Hindi/Hinglish voice control, visual mouse automation, live desktop observation, structured task memory, native WinRT media control, and on-demand Freefall screen vision.

---

## 1. Implemented vs Partial Features

**Implemented & Working:**
- Single-timer, exception-isolated Tkinter event queue (`_drain_queue` + `_process_single_event` + watchdog heartbeat)
- Dual interaction modes (top-bar switch): **Subtitle Mode** (default) and **Voice Agent Mode** (TTS + echo guard + auto follow-up)
- Direct WinMM PCM16 microphone recording (`WaveInRecorder`) with 64-bit `ctypes` prototypes, GC pinning, full return-code checks, and automatic muted-mic skipping
- Native Windows single-instance mutex (`CreateMutexW`) + local window activation (`signal_existing_instance()` via `PostMessageW`) preventing duplicate launches
- Native Windows system tray icon (`app/nova_tray.py`, `Shell_NotifyIconW`) with dynamic status tooltips, full context menu, Explorer `TaskbarCreated` restart recovery, background minimize/close-to-tray settings, optional disable-mic-while-hidden, and clean `Exit NOVA`
- Universal BYOK AI provider integration (`app/nova_providers.py` + `app/nova_credentials.py`): 17 documented providers (Gemini native, Anthropic native, OpenAI-compatible/local/custom), dynamic model discovery with pagination, Windows Credential Manager + DPAPI secure key storage (bound to provider + endpoint), independent model roles (`intelligence`, `automation`, `stt`, `vision`), multiple saved profiles (`app/nova_profiles.json`, metadata only), exponential backoff + jitter + `Retry-After`, and opt-in fallback (disabled by default)
- Native Windows `UIAutomationClient` reader (`observe_ui_elements()`, password-redacted, lazy persistent PowerShell worker `_PersistentUIAWorker`: **`196.4 ms` fresh**, `0.020 ms` cached, auto-invalidated after actions, clean shutdown)
- Adaptive speech endpointing (`0.8 s` base silence, `+0.25 s` for longer sentences `>= 2.2 s`, `20 s` follow-up window, `10 s` initial timeout)
- Cloud STT & intent reasoning via Gemini `gemini-3.1-flash-lite` REST API (`x-goog-api-key` header) with live desktop observation (`obs_summary`) and Hinglish/Hindi/English auto-detection
- Distinct native Windows **WinRT GSMTC** media controls (`pause`, `resume`, `stop`, `next`, `previous`, `status`) — idempotent, never toggles blindly
- Browser tab reuse (`Ctrl+L` in existing matching window) & distinct `focus_tab` / `activate_window` tools (never spawns duplicate tabs)
- Multi-step YouTube search-and-play (`open_youtube_and_play`) & `collapse_youtube_play_commands()`
- Visual automation modes (`visual`, `fast`, `smart`), configurable cursor speed (`fast=0.16s`, `normal=0.26s`, `slow=0.40s`), click-through blue target rings (`ScreenOverlay`), and white/black outlined subtitles
- Universal `DesktopObserver` (`observe_desktop_state`, `find_window_by_reference`), ordinal/spatial references, repeat intent (`"do the same thing again"` / `"wahi kaam dobara kar do"`), and dynamic `plan_with_gemini()`
- 30-min structured `TaskContext` persisted in local SQLite (`runs/nova_memory.sqlite`)
- `ExecutionLoopGuard` (4 s rapid-duplicate blocker + 2-retry no-progress cap)
- 236+ installed Windows app index (Start Menu `.lnk` + Store/UWP via `Get-StartApps`), native Win32 system info (battery, RAM, local IP), and env-var-safe PowerShell app closer/TTS
- Global hotkey (`Ctrl + Shift + Space`), compact draggable `FloatingAssistant` (`420×96`), Diagnostics view, `runs/startup.log`, `runs/crash.log` (`faulthandler`), and Windows fatal error dialog

**Partially Implemented / Deferred:**
- Wake-word detection is **cloud-backed opt-in** (not offline local wake-word; `faster-whisper`/`openwakeword` deferred on Python 3.14 Windows)
- Normal Chrome/Edge profile extension (`browser_ext/`) requires manual 2-step load + `register_host.py <EXTENSION_ID>` (isolated headless Chrome CDP is verified)
- Voice Agent Mode TTS room-acoustics echo guard (`0.95 s`) needs physical user test (`BUG-L3`)
- Standalone `.exe` / Inno Setup installer packaging is evaluated & deferred (neither PyInstaller nor Inno Setup is installed; approval required before adding packaging dependencies)

---

## 2. Architecture & Pipeline

```text
Voice (WinMM PCM16, Intel Array)
  → Adaptive VAD (_poll_vad: 0.8s short / 1.05s long)
  → Gemini REST STT + Intent (x-goog-api-key, live obs_summary + TaskContext)
  → queue.Queue (self.log_queue)
  → Single-timer _drain_queue() (70ms, try/finally, batch cap=25)
  → Action semantics guard + collapse_youtube_play_commands + resolve_contextual_command
  → ExecutionLoopGuard (dedupe 4s, max_no_progress=2)
  → classify_command_to_tool() + validate_tool_call() (blocks shell_command)
  → Fast Win32 / WinRT GSMTC / focus_tab / Visual cursor OR plan_with_gemini() OR Freefall CLI
  → Verification + SQLiteMemoryStore + ScreenOverlay + optional WindowsTTS (0.95s echo guard)
  → Follow-up listening (20s window) / Wake standby
```

---

## 3. Project Structure & Key Files

| Path | Lines | Purpose & Key Symbols | Dependencies |
|---|---:|---|---|
| `app/nova_app.py` | 2,522 | Main UI, `NovaApp`, `FloatingAssistant`, `ScreenOverlay`, `AudioWaveform`, single-instance mutex + activation, tray integration, `_drain_queue`, `_execute_commands` (`validate_action_consistency`), `_run_freefall_cli`, `main` | `tkinter`, `ctypes`, `faulthandler`, `nova_*` |
| `app/nova_tray.py` | ~360 | Native Windows system tray (`NovaSystemTray`, `Shell_NotifyIconW`, 64-bit ctypes, pinned `WNDPROC`, `TaskbarCreated` recovery, `signal_existing_instance()`) | stdlib (`ctypes`, `threading`) |
| `app/nova_credentials.py` | ~220 | Secure per-user credential store (Windows Credential Manager `CredWriteW`/`CredReadW`/`CredDeleteW` + DPAPI `CryptProtectData`/`CryptUnprotectData`), provider+endpoint binding, masking | stdlib (`ctypes`) |
| `app/nova_providers.py` | ~520 | 17-provider adapter registry (Gemini native, Anthropic native, OpenAI-compatible, Ollama, Custom), dynamic paginated model discovery, redirect auth-stripping, backoff/jitter/`Retry-After`, roles, profiles, opt-in fallback | stdlib (`urllib`, `json`, `threading`) |
| `app/nova_safety.py` | ~220 | Structured `ActionSafetyEvaluator` (evaluates tool+args+window+target), `is_credential_window()`, `is_prompt_injection_suspect()`, `UserTakeoverGuard` (physical mouse/keyboard priority vs injected input) | stdlib (`ctypes`, `threading`) |
| `app/nova_screen.py` | ~140 | `AdaptiveScreenObserver` combining active window, browser summary & UIA with local SHA-256 change detection, pause/resume & credential-window exclusion | stdlib (`hashlib`, `nova_*`) |
| `app/nova_voice_stream.py` | ~130 | Honest `select_voice_transport()` (free REST fallback by default vs opt-in paid streaming stubs) + `AutonomousLoopRunner` (verified bounded loop w/ takeover & safety checks) | stdlib (`nova_*`) |
| `app/nova_qt.py` + `app/ui/` | — | **Midnight Aurora** `PySide6 6.12.1` / Qt Quick QML desktop shell (6 pages, 10 components, 24 Lucide SVGs, `FloatingWindow`, `QSystemTrayIcon`, `NovaController` bridge) | `PySide6==6.12.1` |
| `app/nova_browser.py` | ~290 | Multi-backend browser bridge: (1) MV3 extension snapshot (`runs/browser_bridge_state.json`), (2) localhost CDP (`127.0.0.1:9222/9223`, 8 s negative-probe cache, `PUT /json/new`, 2 MB WS cap) | stdlib (`urllib`, `socket`, `hashlib`, `struct`) |
| `app/nova_native_host.py` | ~105 | Stdlib Chrome/Edge Native Messaging Host (4-byte length-prefixed JSON, 1 MB cap, writes `runs/browser_bridge_state.json`, zero stdout debug logs) | stdlib (`struct`, `json`, `sys`) |
| `browser_ext/manifest.json` | 15 | Minimal Manifest V3 extension (`tabs`, `activeTab`, `scripting`, `nativeMessaging`) | Chrome / Edge |
| `browser_ext/background.js` | ~115 | Plain JS MV3 service worker pushing live tab snapshots & handling validated tab/media commands | Chrome / Edge APIs |
| `browser_ext/register_host.py` | ~55 | Current-user (`HKCU`) Native Messaging Host manifest installer (no admin required, strict 32-char ID check) | stdlib (`winreg`, `json`) |
| `app/nova_backend.py` | 1,786 | `WaveInRecorder`, `observe_desktop_state`, `focus_existing_tab_or_window`, `control_windows_media` (WinRT GSMTC), `try_fast_local_command`, `open_youtube_and_play`, `plan_with_gemini`, `transcribe_wav_with_gemini`, `load_prefs`/`save_prefs` | stdlib, `winmm.dll`, `user32.dll`, PowerShell |
| `app/nova_engine.py` | 808 | Identity constants, wake-word matcher (`extract_after_wake_word`), 15-state `VoiceStateMachine`, `StructuredLogger`, `SQLiteMemoryStore`, `ConversationMemory`, `WindowsTTS`, `TOOL_REGISTRY`, `validate_tool_call`, `validate_action_consistency`, `ExecutionLoopGuard` | stdlib (`sqlite3`, `subprocess`, `threading`) |
| `app/nova_icons.py` | 295 | Color palette tokens, Win11 DWM styling, Lucide vector icons, CPU-optimized `AnimatedNovaLogo`, `IconButton` | `tkinter`, `dwmapi` |
| `app/nova_prefs.json` | — | Persisted user settings (never stores API keys) | JSON |
| `logo/` | — | `nova.ico`, `nova_logo.svg`, `nova_logo_{16,32,48,64,128,256}.png` | Assets |
| `tests/test_nova_regressions.py` | — | Real Tkinter `root.after()` + `mainloop()` regression suite (43+ assertions) | `tkinter`, `nova_*` |
| `runs/` | — | `startup.log`, `crash.log`, `diagnostics.jsonl`, `voice_activity.log`, `nova_memory.sqlite`, Freefall session JSONLs | Runtime generated |

---

## 4. External Repositories & Integrations

| Repository | Status | License / Cost | Purpose & Location |
|---|---|---|---|
| **Freefall v0.3.0** (`https://github.com/walidboulanouar/freefall`) | **Installed** (`C:\Program Files\Freefall\`) | Open source | On-demand visual screen-use agent invoked via subprocess (`_run_freefall_cli`) |
| **Google Gemini REST API** (`gemini-3.1-flash-lite`) | **Active** (stdlib `urllib`) | Free tier eligible | Multimodal STT, Hinglish understanding, dynamic planning (`nova_backend.py`) |
| **Windows WinRT GSMTC** (built into Windows 11) | **Active** (PowerShell) | OS built-in | Distinct idempotent `pause`/`resume`/`stop`/`next`/`previous` media sessions |
| `googleapis/python-genai` | Evaluated (not installed) | Apache-2.0 | Covered cleanly by stdlib REST with zero deps |
| `pipecat-ai/pipecat`, `livekit/agents` | Evaluated (deferred) | BSD-2 / Apache-2.0 | Heavy WebRTC stacks; target Python 3.11–3.12 & streaming billing |
| `SYSTRAN/faster-whisper` | Evaluated (deferred) | MIT | `CTranslate2` lacks stable Python 3.14 Windows wheels |
| `mem0ai/mem0`, `pydantic/pydantic-ai` | Evaluated (deferred) | Apache-2.0 / MIT | Heavy deps; replaced by stdlib `sqlite3` & direct schema validation |
| `microsoft/UFO`, `microsoft/OmniParser`, `simular-ai/Agent-S` | Evaluated (deferred) | MIT / Apache-2.0 | Heavy PyTorch/vision/multi-agent stacks; overlap existing Freefall CLI |
| `ABUCKY0/py-now-playing`, `pywinrt/pywinrt` | Evaluated (deferred) | MIT | Replaced by built-in Windows 11 WinRT GSMTC via PowerShell |

---

## 5. Installation, Configuration & Launch

**Prerequisites:**
- Windows 11 + Python `3.14.x` at `C:\Python314\pythonw.exe`
- Windows User environment variable: `GEMINI_API_KEY` (never committed or saved in project files)
- Optional: Freefall v0.3.0 installed at `C:\Program Files\Freefall\`

**Launch:**
- Double-click **Nova** on Desktop (`C:\Users\HP\OneDrive\Desktop\Nova.lnk`, quoted args `"d:\ai projects\sky dive\app\nova_app.py"`)
- Or terminal:
  ```powershell
  C:\Python314\pythonw.exe "d:\ai projects\sky dive\app\nova_app.py"
  ```

**Run Regression Tests:**
```powershell
C:\Python314\python.exe "d:\ai projects\sky dive\tests\test_nova_regressions.py"
```

**Troubleshooting:**
- Silent startup issue? Check `runs\startup.log` (fatal errors also pop a Windows dialog).
- Native crash? Check `runs\crash.log` (`faulthandler` dump) and Windows Event Viewer (Application Error).
- Voice stalled? Click **Diagnostics → Reset Voice Engine**.
- For bugs, architecture rules, and development history, see [AGENTS.md](AGENTS.md), [agent/MEMORY.md](agent/MEMORY.md), and [agent/BUGS.md](agent/BUGS.md).

## 6. Modular Architecture & Entry Point

- **`main.py`** — Centralized entry point (`python main.py` for Midnight Aurora Qt/QML, `--ui tk` for Tkinter rollback, `--check` for safe import/config verification).
- **`backend/`** — Domain packages (zero UI imports): `core` (`paths.py`, `logging_setup.py`), `intelligence`, `providers`, `voice`, `vision`, `automation`, `memory`, `security`, `system`.
- **`frontend/`** — Presentation facade launching `app/nova_qt.py` (Midnight Aurora QML) or `app/nova_app.py` (Tkinter rollback).
- **`integrations/browser/`** — Chrome/Edge MV3 extension & CDP bridge facade (`browser_ext/` preserved in place so existing Chrome registration stays valid).
- **`config/defaults.json`** — Version-controlled default settings (schema `1`, zero secrets).
- **`scripts/`** — `run_tests.py` (single command running all 3 test suites), `diagnostics.py` (sanitized summary).
- **`agent/`** — Development continuity docs (`MEMORY.md`, `BUGS.md`) separated strictly from runtime SQLite memory.
- **`requirements.txt` / `pyproject.toml` / `.gitignore`** — Clean packaging metadata and repo hygiene.

## 7. Open-Source Packaging, License & Releases

- **License:** MIT (`LICENSE`). Third-party notices are in `packaging/THIRD_PARTY_LICENSES.txt` (PySide6/Qt `6.12.1` is dynamically linked under **LGPLv3**; keep one-directory builds so Qt DLLs remain replaceable).
- **Build artifacts (via `packaging/build_release.py` or GitHub Actions `.github/workflows/release.yml` on `v*` tags):**
  - `dist/NOVA/NOVA.exe` (PyInstaller one-directory build via `packaging/nova.spec`)
  - `dist/NOVA-Setup-v2.1.0-x64.exe` (current-user Inno Setup 6 installer via `packaging/nova_installer.iss`, preserves `%LOCALAPPDATA%\NOVA\`, no admin required)
  - `dist/NOVA-Portable-v2.1.0-x64.zip`
  - `dist/SHA256SUMS.txt`
- **Local build prerequisites (optional):** `pip install pyinstaller` and install **Inno Setup 6** (`ISCC.exe`), then run:
  ```powershell
  python packaging/build_release.py
  ```
- **First-launch onboarding:** No developer API key is required or bundled. Open **AI Models**, select a provider, enter your own API key (stored in Windows Credential Manager), click **Verify Key & Fetch Models**, select a discovered model, and click **Save & Activate**.
- **Contributing:** Run `python main.py --check` and `python scripts/run_tests.py` before opening a PR. Never commit API keys, logs, preferences, or SQLite memory.
