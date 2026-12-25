# NOVA — Intelligence in motion.

**Version:** `2.1.0` (`APP_VERSION = "2.1.0"` in `app/nova_engine.py`)  
**Platform:** Windows 11 (64-bit) · Python `3.14.6` · UI: **Midnight Aurora** (`PySide6 6.12.1` / Qt Quick QML)

NOVA is a lightweight, native Windows AI desktop assistant inspired by OpenAI Skydive. It combines hands-free English/Hindi/Hinglish voice control, visual mouse automation, live desktop observation, structured task memory, native WinRT media control, and on-demand Freefall screen vision.

---

## 1. Implemented vs Partial Features

**Implemented & Working:**
- Midnight Aurora Qt Quick / QML desktop UI (`app/nova_qt.py`, `app/ui/controller.py`, `app/ui/qml/`) with Qt event-queue polling, watchdog recovery, and zero-dependency stdlib backend (`nova_engine`, `nova_backend`, `nova_ai_router`, `nova_providers`, `nova_safety`, `nova_screen`, `nova_voice_stream`)
- Dual interaction modes (top-bar switch): **Subtitle Mode** (default) and **Voice Agent Mode** (TTS + echo guard + auto follow-up), plus compact independent top-level `FloatingWindow` (`48×48` idle circular mic → `140×44` live waveform capsule) & under-widget `SubtitleWindow` (`"Transcribing…"` / running command)
- Direct WinMM PCM16 microphone recording (`WaveInRecorder`) with 64-bit `ctypes` prototypes, GC pinning, full return-code checks, continuous listening w/ silent buffer rotation, and strict `"Hey NOVA"` / `"NOVA"` wake-word gate (`require_wake`)
- Native Windows single-instance mutex (`CreateMutexW` + `Local\NOVA_Qt_ActivateWindowEvent`) & Qt `QSystemTrayIcon` system tray preventing duplicate launches and preserving floating controls across minimize/hide
- Full keyboard control (`press_key` via Win32 `SendInput`, Start menu + hotkeys), native Store/UWP + Start Menu app launch ahead of browser fallback (`Instagram`, `WhatsApp`), and universal in-app UI clicking & multimodal screen vision (`click_element`, `inspect_screen`, 64-bit-safe GDI PNG capture)
- Fully automatic API-key-only AI Models & Intelligent Task Routing (`app/nova_ai_router.py`, `app/nova_providers.py`, `app/ui/controller.py`, `app/ui/qml/pages/AIModelsPage.qml`, `app/nova_credentials.py`):
  - **Simplified default UI:** API key input, Show/Hide button, **Connect Automatically**, **Add Another API Key**, **Remove Connected Key**, Connection status, and read-only Detected Provider / Task Routing / Quota & Usage summary (no manual provider/model/endpoint/role dropdowns).
  - **Zero-network key detection (`detect_provider_from_key`):** detects `AIza` / `AQ.` (`gemini`), `sk-ant-` (`anthropic`), `sk-or-` (`openrouter`), `gsk_` (`groq`), `xai-` (`xai`), `sk-proj-` / `sk-svcacct-` / `sk-None-` (`openai`) locally without network calls; requests inline confirmation ONLY when ambiguous (`sk-...` / bare tokens) before contacting a single provider endpoint.
  - **Protocol-complete multi-turn tool execution:** `GeminiNativeAdapter`, `AnthropicNativeAdapter`, and `OpenAICompatibleAdapter` (`gemini`, `openai`, `anthropic`, `deepseek`, `groq`, `xai`, `mistral`, `openrouter`) implement paginated discovery, incompatible-model filtering, `nova_probe_echo` tool-call probing, multi-turn `execute_tool_loop()`, `analyze_image()`, and provider-aware STT (`transcribe_with_router`). *(Live API end-to-end verified on Google Gemini; protocol/unit mocked on the remaining 7 providers.)*
  - **Intelligent task-based routing & Free-First policy (`IntelligentModelRouter` + `QuotaAndUsageManager`):** routes `conversation`, `automation`, `screen_vision`, `stt`, and `planning` across multiple connected keys, captures official `Retry-After` / `x-ratelimit-*` / `anthropic-ratelimit-*` response headers alongside clearly labeled local request/token estimates (`settings/nova_usage.json`, never fabricating credits), switches safely on pre-action `429`/`503`/`402`, blocks paid/unknown-tier switches unless explicitly authorized (`allow_paid_models=False` default), and auto-migrates/heals legacy CredMan keys cleanly.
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
- Global hotkey (`Ctrl + Shift + Space`), compact non-focus-stealing `FloatingWindow` (`48×48` idle circular mic → `140×44` active capsule w/ live RMS waveform + drag-position persistence), Diagnostics view, `logs/startup.log`, `crashes/crash.log` (`faulthandler`), and Windows fatal error dialog

**Partially Implemented / Deferred:**
- Wake-word detection is **cloud-backed opt-in** (not offline local wake-word; `faster-whisper`/`openwakeword` deferred on Python 3.14 Windows)
- Normal Chrome/Edge profile extension (`browser_ext/`) requires manual 2-step load + `register_host.py <EXTENSION_ID>` (isolated headless Chrome CDP is verified)
- Voice Agent Mode TTS room-acoustics echo guard (`0.95 s`) needs physical user test (`BUG-L3`)
- Standalone Windows installer (`NOVA-Setup-v2.1.0-x64.exe`, `114.00 MB` via PyInstaller `6.22.3` + Inno Setup `6.7.3`) & portable ZIP (`NOVA-Portable-v2.1.0-x64.zip`, `175.05 MB`) built and verified against installed Desktop/Start Menu shortcuts and live launch (`BUG-A22`, `BUG-A25`, `BUG-A26`, `BUG-A27`)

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

| Path | Purpose & Key Symbols | Dependencies |
|---|---|---|
| `main.py` | Centralized entry point (`--check` self-check & Midnight Aurora Qt launch, `faulthandler`, scrubbed fatal logs) | stdlib, `frontend`, `backend` |
| `app/nova_qt.py` + `app/ui/` | **Midnight Aurora** `PySide6 6.12.1` / Qt Quick QML desktop shell (6 pages, independent `FloatingWindow`/`SubtitleWindow`/`NovaCursorWindow`, `QSystemTrayIcon`, `NovaController` bridge) | `PySide6==6.12.1` |
| `app/nova_credentials.py` | Secure per-user credential store (Windows Credential Manager `CredWriteW`/`CredReadW`/`CredDeleteW`/`CredEnumerateW` metadata-only + DPAPI), provider+endpoint binding, masking | stdlib (`ctypes`) |
| `app/nova_providers.py` | 8 UI-supported protocol-verified adapters (`gemini`, `openai`, `anthropic`, `deepseek`, `groq`, `xai`, `mistral`, `openrouter`), paginated discovery, `http_json_request` header capture, `filter_compatible_models`, `nova_probe_echo`, `execute_tool_loop()`, `transcribe_audio()`, `analyze_image()`, `ProfileManager` | stdlib (`urllib`, `json`, `threading`) |
| `app/nova_ai_router.py` | Zero-network `detect_provider_from_key()`, `QuotaAndUsageManager`, `IntelligentModelRouter`, `connect_api_key_automatically()`, `execute_task_with_router()`, `transcribe_with_router()`, `analyze_screen_with_router()`, `locate_screen_target_with_router()` | stdlib (`nova_*`) |
| `app/nova_safety.py` | Structured `ActionSafetyEvaluator`, `is_credential_window()`, `is_prompt_injection_suspect()`, `UserTakeoverGuard` | stdlib (`ctypes`, `threading`) |
| `app/nova_screen.py` | `AdaptiveScreenObserver` combining active window, browser summary & UIA with local SHA-256 change detection & credential exclusion | stdlib (`hashlib`, `nova_*`) |
| `app/nova_voice_stream.py` | `select_voice_transport()` & `AutonomousLoopRunner` | stdlib (`nova_*`) |
| `app/nova_browser.py` | Multi-backend browser bridge (MV3 extension snapshot + localhost CDP w/ `PUT /json/new`, 8 s negative-probe cache) | stdlib (`urllib`, `socket`, `hashlib`, `struct`) |
| `app/nova_native_host.py` | Chrome/Edge Native Messaging Host (length-prefixed JSON, zero stdout debug logs) | stdlib (`struct`, `json`, `sys`) |
| `browser_ext/` | Manifest V3 extension (`manifest.json`, `background.js`, `register_host.py`) | Chrome / Edge |
| `app/nova_backend.py` | `WaveInRecorder`, Win32 `SendInput` (`win32_send_vks`/`parse_and_press_keys`), GDI PNG `capture_window_png_b64`, `click_ui_or_screen_element`, `inspect_active_screen`, `observe_desktop_state`, `observe_ui_elements`, `control_windows_media`, `open_any_windows_app`, `try_fast_local_command`, `transcribe_wav_with_gemini` | stdlib, `winmm.dll`, `user32.dll`, `gdi32.dll`, PowerShell |
| `app/nova_engine.py` | Identity constants, strict wake-word matcher (`extract_after_wake_word`), `VoiceStateMachine`, `StructuredLogger`, `SQLiteMemoryStore`, `ConversationMemory`, `WindowsTTS`, `TOOL_REGISTRY`, `validate_tool_call`, `ExecutionLoopGuard` | stdlib (`sqlite3`, `subprocess`, `threading`) |
| `logo/` | `nova.ico`, `nova_logo.svg`, `nova_logo_{16,32,48,64,128,256}.png` | Assets |
| `tests/` | `test_nova_skydive_core.py`, `test_nova_providers.py`, `test_nova_regressions.py` (Qt & backend suites, zero Tkinter) | `PySide6`, `unittest.mock` |
| `runs/` | Runtime logs, `nova_memory.sqlite`, and diagnostics | Runtime generated |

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

**Prerequisites (source mode only; Windows installer bundles Python & PySide6):**
- Windows 11 + Python `3.14.x` (`C:\Python314\python.exe`) with `PySide6==6.12.1`
- Optional BYOK API key configured in **AI Models** (stored securely via Windows Credential Manager / DPAPI) or Windows User environment variable (`GEMINI_API_KEY`)
- Optional: Freefall v0.3.0 installed at `C:\Program Files\Freefall\`

**Launch:**
- **Installed app:** Double-click **NOVA** on Desktop (`%USERPROFILE%\OneDrive\Desktop\NOVA.lnk`) or Start Menu (`NOVA`) -> `%LOCALAPPDATA%\Programs\NOVA\NOVA.exe`
- **From source:**
  ```powershell
  C:\Python314\pythonw.exe "d:\ai projects\sky dive\main.py"
  ```

**Run Regression Tests:**
```powershell
C:\Python314\python.exe "d:\ai projects\sky dive\scripts\run_tests.py"
```

**Troubleshooting:**
- Silent startup issue? Check `%LOCALAPPDATA%\NOVA\logs\startup.log` (installed/frozen mode) or `runtime\logs\startup.log` (source mode); fatal errors write a scrubbed report to `crashes\crash.log` and show a Windows `NOVA — Startup Error` dialog.
- Native crash? Check `%LOCALAPPDATA%\NOVA\crashes\crash.log` (`faulthandler` dump) and Windows Event Viewer (Application Error).
- Voice stalled? Click **Diagnostics → Reset Voice Engine**.
- For bugs, architecture rules, and development history, see [AGENTS.md](AGENTS.md), [agent/MEMORY.md](agent/MEMORY.md), and [agent/BUGS.md](agent/BUGS.md).

## 6. Modular Architecture & Entry Point

- **`main.py`** — Centralized entry point (`python main.py` for Midnight Aurora Qt/QML, `--check` for safe import/config verification).
- **`backend/`** — Domain packages (zero UI imports): `core` (`paths.py`, `logging_setup.py`), `intelligence`, `providers`, `voice`, `vision`, `automation`, `memory`, `security`, `system`.
- **`frontend/`** — Presentation facade launching `app/nova_qt.py` (Midnight Aurora QML).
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
- **First-launch onboarding:** No developer API key is required or bundled. Open **AI Models**, paste your API key (e.g. Gemini `AIza…`/`AQ.…`, OpenAI, Anthropic, Groq, OpenRouter, DeepSeek, Mistral, or xAI), confirm the provider only if the prefix is shared/ambiguous (`sk-…`), and click **Connect Automatically**. Keys are stored securely in Windows Credential Manager (never in JSON, logs, or SQLite).
- **Contributing:** Run `python main.py --check` and `python scripts/run_tests.py` before opening a PR. Never commit API keys, logs, preferences, or SQLite memory.
