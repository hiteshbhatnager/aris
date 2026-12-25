<div align="center">

<img src="logo/nova_logo.png" alt="NOVA Logo" width="108" />

# NOVA

**Intelligence in motion.**

A fast, lightweight, privacy-first **Windows 11 AI desktop assistant** built with **PySide6 Midnight Aurora QML** and a native **Python Win32** backend.

[![Platform](https://img.shields.io/badge/Windows%2011-x64-0F172A?style=flat-square&logo=windows&logoColor=60A5FA)](https://github.com/hiteshbhatnager/nova/releases/latest)
[![Release](https://img.shields.io/badge/Release-v2.1.0-2563EB?style=flat-square)](https://github.com/hiteshbhatnager/nova/releases/latest)
[![UI](https://img.shields.io/badge/UI-Midnight%20Aurora%20QML-1E293B?style=flat-square&logo=qt&logoColor=41CD52)](app/nova_qt.py)
[![Python](https://img.shields.io/badge/Python-3.14-1E293B?style=flat-square&logo=python&logoColor=FBBF24)](pyproject.toml)
[![License](https://img.shields.io/badge/License-MIT-16A34A?style=flat-square)](LICENSE)

[Download Installer (`v2.1.0`)](https://github.com/hiteshbhatnager/nova/releases/latest) · [Execution Modes](#execution-modes) · [Safety & Privacy](#safety--privacy) · [BYOK AI Setup](#supported-ai-providers-byok) · [Developer Guide](#architecture--developer-guide)

</div>

---

## Why NOVA?

Most desktop AI wrappers either ship an `800+ MB` Chromium shell or blindly simulate clicks from stale guesses. **NOVA** pairs a sleek **Midnight Aurora** desktop shell (`PySide6 6.12.1`) with native Windows APIs so it starts fast, stays light, and understands your screen before acting:

- **Speak naturally once, chain multiple commands:** Say **"Hey NOVA"** or **"NOVA"**, run your first command, then keep issuing follow-up commands for **~6.5 seconds** (`5s / 6.5s / 8s` selectable) without repeating the wake word every time.
- **Multilingual out of the box:** Understands and replies naturally in **English**, **Hindi (Devanagari)**, and **Hinglish** (WhatsApp-style mixed speech).
- **Screen-first awareness:** Captures compressed active-window / desktop context, reads native **Windows UI Automation (`UIAutomationClient`)** controls, inspects open browser tabs, and uses your active pointer/keyboard cleanly.
- **Four safe control modes:** Switch anytime between **Drive**, **Background**, **Guide** (on-screen visual arrows/boxes without clicking), and **Dry-run** (safe preview).
- **Zero-secret architecture:** Bring Your Own API Key (BYOK) — stored inside **Windows Credential Manager / DPAPI**, never logged to files or SQLite.

---

## Quick Start (Windows Users)

> **No Python installation required** — the Windows installer bundles Python, Qt Quick/QML, icons, and native integrations in a per-user folder.

1. **Download** [`NOVA-Setup-v2.1.0-x64.exe`](https://github.com/hiteshbhatnager/nova/releases/latest) *(or grab [`NOVA-Portable-v2.1.0-x64.zip`](https://github.com/hiteshbhatnager/nova/releases/latest) + `SHA256SUMS.txt` for portable use)*.
2. **Install & Launch** via your Desktop **NOVA** icon or Start Menu (installs to `%LOCALAPPDATA%\Programs\NOVA` without admin rights and preserves your settings across updates).
3. **Connect Your AI Key** in **AI Models**:
   - Paste any supported key (Gemini `AIza…` / `AQ.…`, OpenAI `sk-proj-…`, Anthropic `sk-ant-…`, Groq `gsk_…`, OpenRouter `sk-or-…`, xAI `xai-…`, DeepSeek, or Mistral).
   - Click **Connect Automatically** — NOVA identifies the prefix locally (only asking when a prefix like `sk-…` is shared across providers), verifies compatible tool-calling models, and prioritizes free tiers.
4. **Start Giving Commands:**
   - Click the compact **48×48 floating mic orb** (expands to a live waveform pill) or press `Ctrl + Shift + Space`.
   - Say **"Hey NOVA, open YouTube"** -> then immediately follow up with **"search lofi beats"**, **"scroll down"**, or **"pause music"**.

---

## Key Features

### Hands-Free Voice & Smart Subtitles
- **Dual Interaction Modes:**
  - **Subtitle Mode *(default)*:** Quiet, fast desktop control with live under-widget command captions (`SubtitleWindow.qml`).
  - **Voice Agent Mode:** Speaks responses via Windows TTS with an active `0.95 s` echo guard so NOVA never hears its own voice.
- **Responsive Listening:** Low-latency WinMM PCM16 recording (`16 kHz`), automatic Intel Microphone Array selection (skipping muted inputs), adaptive noise floor (`220` default floor that never inflates into speech onset), and quick `80 ms` re-arming between follow-up commands.

### Execution Modes

| Mode | Mouse / Keyboard | Best For | Safety & Behavior |
|---|---|---|---|
| **Drive** *(default)* | Full visual cursor (`NovaCursorWindow.qml`) + `SendInput` | Interactive desktop control | Enforces structured confirmation pill & global `Esc ×2` + user-takeover pause |
| **Background** | Posts non-intrusive window/UIA messages | Doing tasks while keeping your cursor | Avoids stealing focus/pointer where supported by the target window |
| **Guide** | Read-only visual overlays (`AnnotationOverlayWindow.qml`) | Guided walkthroughs & tutorials | Draws `box`, `circle`, `arrow`, numbered `step`, `label`, and `card` hints without clicking |
| **Dry-run** | Preview only (zero OS mutations) | Testing prompts & replaying tasks | Logs planned actions, draws preview boxes, and never modifies apps/tabs |

### Desktop, Browser & App Intelligence
- **Installed Apps First:** Searches 236+ Start Menu `.lnk` entries & Windows Store/UWP apps (`Get-StartApps`) ahead of web fallbacks when you ask for desktop apps (`"open Instagram from Start menu"`, `"open WhatsApp"`).
- **Existing Tab & Window Reuse:** Focuses already-open minimized taskbar windows or matching browser tabs instead of spawning duplicates; includes a lightweight Manifest V3 Chrome/Edge extension + localhost CDP bridge (`app/nova_browser.py`).
- **Distinct Windows Media Control:** Uses native Windows 11 **WinRT GSMTC** (`pause`, `resume`, `stop`, `next`, `previous`) — idempotent actions, never blind play/pause toggles.
- **Visual UI Grounding:** Combines `_PersistentUIAWorker` (`~196 ms` uncached, `0.02 ms` cached) with JPEG-compressed GDI screen capture (`click_element`, `inspect_screen`) for icon-only or WebView UIs.
- **Productivity Workspace:** Live Home **Now** task strip, **Quick Dry-Run Demo**, **Insert** / **Copy Report** message actions, Activity stage timings (`See` / `AI` / `Act` / `Total`) + **Replay in Dry-run**, and **Per-App Notes** (`AppNotesStore`) scoped strictly to active apps.

---

## Safety & Privacy

NOVA treats desktop automation as security-critical:

- **Global `Esc ×2` Kill Switch & Takeover Protection:** Listen-only Win32 `WH_KEYBOARD_LL` / `WH_MOUSE_LL` monitor (`GlobalKillSwitchMonitor`) aborts immediately on pressing `Esc` twice, while `SendInput` events are stamped with `NOVA_INPUT_TAG` (`0x4E564131`) so `UserTakeoverGuard` distinguishes NOVA's actions from physical mouse/keyboard input and pauses instantly when you take control.
- **Single-Owner Acting Lock:** Cross-process `ActingLock` ensures two instances never fight over your pointer or keyboard, with guaranteed `try/finally` modifier key release (`Ctrl` / `Alt` / `Shift` / `Win`).
- **Non-Bypassable Safety Floor & Countdown Pill:** Blocked arbitrary `shell_command` execution, invisible-character & Cyrillic/Greek homoglyph normalization (`strip_obfuscation`), EXE + title awareness, and mandatory confirmation (`SafetyDecision.always_ask`) for credentials, purchases, external sends, and quit/close shortcuts. Pending prompts render a floating `ConfirmPillWindow.qml` countdown that **auto-cancels on expiry** (never auto-approves).
- **Credential & Screen Privacy:** Automatically excludes and blacks out visible password managers (`1Password`, `Bitwarden`, `KeePassXC`, `LastPass`, `Dashlane`, `Proton Pass`, `CredentialUIBroker`, and NOVA's own AI Models panel), supports **Private single-app screen masking**, and filters Guide overlay text against fake links (`strip_links`) and password/OTP solicitation (`asks_for_secret`).
- **Typed-Secret Log Scrubbing:** `TypedTextScrubber` redacts recently typed passwords and Luhn-verified card numbers from activity logs, diagnostics, and SQLite memory (`[typed N chars: card number]`).

---

## Supported AI Providers (BYOK)

Connect any supported provider in **AI Models** using only your API key (`app/nova_providers.py`, `app/nova_ai_router.py`):

| Provider | Key Prefix Detected | Capabilities Routed | Verification Status |
|---|---|---|---|
| **Google Gemini** | `AIza…`, `AQ.…` | Chat, Tools, Vision, STT | **Live end-to-end verified** |
| **OpenAI** | `sk-proj-…`, `sk-svcacct-…`, `sk-None-…` | Chat, Tools, Vision, Whisper STT | Mock/protocol verified |
| **Anthropic Claude** | `sk-ant-…` | Chat, Tools, Vision | Mock/protocol verified |
| **Groq** | `gsk_…` | Chat, Tools, Whisper STT | Mock/protocol verified |
| **OpenRouter** | `sk-or-…` | Chat, Tools, Vision | Mock/protocol verified |
| **xAI** | `xai-…` | Chat, Tools, Vision | Mock/protocol verified |
| **DeepSeek** | `sk-…` *(confirmed)* | Chat, Tools | Mock/protocol verified |
| **Mistral** | bare token *(confirmed)* | Chat, Tools, Vision | Mock/protocol verified |

- **Strict Free-First Policy (`allow_paid_models = False` default):** Automatic key fallback and routing never upgrade to paid tiers without explicit consent, track official HTTP rate-limit headers (`Retry-After`, `x-ratelimit-*`, `anthropic-ratelimit-*`) alongside local usage estimates, and never fabricate external billing credits.

---

## Keyboard Shortcuts & Controls

| Shortcut / Control | Action |
|---|---|
| `Ctrl + Shift + Space` | Toggle listening / stop current session |
| `Esc` twice quickly (`Esc ×2`) | Global instant abort (stops voice, planner, input, & releases modifiers) |
| Floating `48×48` Orb | Click to start/stop listening · Drag anywhere (position remembered) |
| System Tray Menu | Show NOVA · Toggle Listening · Stop Current Task · Exit NOVA |

---

## Architecture & Developer Guide

### Request & Action Pipeline

```text
Voice (WinMM PCM16, 16 kHz) / Text Input
  ├─▶ Adaptive VAD (_poll_vad: 220 initial floor, quick 80ms resume, 6.5s wake follow-up window)
  ├─▶ Router STT + Live Context (Gemini/Whisper + Desktop Windows + Tabs + UIA + App Notes)
  ├─▶ Queue -> Qt Main Thread (_drain_queue) -> Wake/Echo/Safety Guards (ActionSafetyEvaluator)
  ├─▶ Fast Win32 / WinRT GSMTC / Browser Bridge  OR  Multi-Turn Screen-First AI Tool Loop
  └─▶ Verification -> SQLite Task Memory -> Annotations / Blue Cursor / Optional TTS (0.95s echo guard)
```

<details>
<summary><strong>Project Structure & Core Modules (click to expand)</strong></summary>

| Path | Responsibility & Key Symbols | Dependencies |
|---|---|---|
| `main.py` | Entry point (`python main.py` UI, `--check` verification, `faulthandler`, scrubbed crash reporter) | stdlib, `frontend`, `backend` |
| `app/nova_qt.py` | Midnight Aurora QML loader, independent top-level overlay windows, `_UiThreadBridge` queued wake IPC, Win32 single-instance mutex, `QSystemTrayIcon`, `Ctrl+Shift+Space` filter | `PySide6==6.12.1` |
| `app/ui/controller.py` | `NovaController` bridge connecting QML UI, WinMM VAD, wake arming, execution modes, BYOK routing, overlays, per-app notes, and watchdog timers | `PySide6`, `app/nova_*` |
| `app/ui/qml/` | Midnight Aurora views (`Main.qml`, `FloatingWindow.qml`, `SubtitleWindow.qml`, `NovaCursorWindow.qml`, `ConfirmPillWindow.qml`, `AnnotationOverlayWindow.qml`, `pages/*.qml`, `components/*.qml`) | Qt Quick / QML |
| `app/nova_engine.py` | Branding, `EXECUTION_MODES`, `AppNotesStore`, wake-word boundary matcher (`extract_after_wake_word`), `VoiceStateMachine`, `StructuredLogger`, `SQLiteMemoryStore`, `WindowsTTS`, `TOOL_REGISTRY`, `ExecutionLoopGuard` | stdlib (`sqlite3`, `subprocess`) |
| `app/nova_backend.py` | `WaveInRecorder`, `NOVA_INPUT_TAG`-stamped Win32 `SendInput`, GDI PNG/JPEG capture + Private single-app masking & password-manager blackout, `_PersistentUIAWorker`, `control_windows_media`, `open_any_windows_app`, `try_fast_local_command` | stdlib, `winmm`, `user32`, `gdi32`, PowerShell |
| `app/nova_safety.py` | `ActionSafetyEvaluator` (`always_ask`), `strip_obfuscation()`, `is_credential_window()`, `is_prompt_injection_suspect()`, `UserTakeoverGuard`, `TypedTextScrubber`, `ActingLock`, `GlobalKillSwitchMonitor` | stdlib (`ctypes`, `unicodedata`) |
| `app/nova_annotations.py` | Screen Guide geometry/color validator (`validate_annotation`), secret-prompt guard (`asks_for_secret`), Markdown/autolink neutralizer (`strip_links`) | stdlib |
| `app/nova_credentials.py` | Windows Credential Manager (`CredWriteW` / `CredReadW` / `CredDeleteW` / `CredEnumerateW`) + DPAPI encryption | stdlib (`ctypes`) |
| `app/nova_providers.py` | 8 UI-supported adapters, paginated model discovery, `filter_compatible_models()`, `nova_probe_echo`, `execute_tool_loop()`, `transcribe_audio()`, `analyze_image()`, `ProfileManager` | stdlib (`urllib`, `json`) |
| `app/nova_ai_router.py` | Zero-network `detect_provider_from_key()`, `QuotaAndUsageManager`, `IntelligentModelRouter`, `connect_api_key_automatically()`, `execute_task_with_router()` | stdlib, `nova_*` |
| `app/nova_screen.py` | `AdaptiveScreenObserver` (SHA-256 change detection & credential exclusion) | stdlib (`hashlib`) |
| `app/nova_voice_stream.py` | `select_voice_transport()` & `AutonomousLoopRunner` | stdlib |
| `app/nova_browser.py` + `browser_ext/` | Manifest V3 extension bridge, native host (`app/nova_native_host.py`), & localhost CDP client | Chrome / Edge |
| `tests/` | `test_nova_skydive_core.py`, `test_nova_providers.py`, `test_nova_regressions.py` | `PySide6`, `unittest.mock` |

</details>

### Running From Source & Running Tests

**Prerequisites:** Windows 11 (x64), Python `3.14.x`, `PySide6==6.12.1` (`pip install -r requirements.txt`).

```powershell
# Safe startup & config check (no UI/mic)
C:\Python314\python.exe main.py --check

# Launch Midnight Aurora desktop UI from source
C:\Python314\pythonw.exe main.py

# Run all 3 automated regression & core test suites
C:\Python314\python.exe scripts\run_tests.py
```

### Building Windows Release Artifacts

Install `pyinstaller` (`pip install pyinstaller`) and **Inno Setup 6** (`ISCC.exe`), then run:

```powershell
C:\Python314\python.exe packaging\build_release.py
```

Outputs generated inside `dist/`:
- `NOVA/NOVA.exe` *(one-directory PyInstaller build preserving replaceable LGPLv3 PySide6 Qt DLLs)*
- `NOVA-Setup-v2.1.0-x64.exe` *(current-user Windows installer, preserves `%LOCALAPPDATA%\NOVA\`)*
- `NOVA-Portable-v2.1.0-x64.zip` *(portable archive)*
- `SHA256SUMS.txt` *(SHA-256 checksums for verification)*

### Troubleshooting
- **Startup issue?** Check `%LOCALAPPDATA%\NOVA\logs\startup.log` (installed) or `runtime\logs\startup.log` (source). Fatal errors write a scrubbed traceback to `crashes\crash.log` and show `NOVA — Startup Error`.
- **Voice didn't hear your follow-up or mic looks stuck?** Open **Settings → Behavior** to confirm **Require wake word** & **Follow-up window** (`5s / 6.5s / 8s`), or click **Diagnostics → Reset Voice Engine**.
- **AI command failed without running?** Open **AI Models** and ensure your API key status shows connected/verified.

---

## Contributing & License

- **License:** First-party NOVA code is released under the [MIT License](LICENSE). Third-party notices (Python PSF-2.0, PySide6/Qt LGPLv3, Lucide ISC) are documented in [packaging/THIRD_PARTY_LICENSES.txt](packaging/THIRD_PARTY_LICENSES.txt).
- **Guidelines:** Run `python main.py --check` and `python scripts/run_tests.py` before opening a PR. Never commit API keys, logs, user preferences, or SQLite memory. See [AGENTS.md](AGENTS.md), [agent/MEMORY.md](agent/MEMORY.md), and [agent/BUGS.md](agent/BUGS.md).
