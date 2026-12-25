# AGENTS.md — Permanent AI Coding Agent Instructions for NOVA

Read this file **first** before modifying any code in `d:\ai projects\sky dive\`.

## 1. Required Onboarding Reading Order
1. `AGENTS.md` (this file)
2. `README.md` (architecture, real files, external repos, launch instructions)
3. `agent/MEMORY.md` (development memory — separate from runtime SQLite conversation memory!)
4. `agent/BUGS.md` (active & resolved bugs — prevents re-introducing regressions)
5. Inspect the actual target source files in `app/` before editing. When code disagrees with docs, trust the code and update the docs.

## 2. Project Objective & Non-Negotiable Rules
- Official app name: **NOVA** (`"Intelligence in motion."`). Do **not** revert to Alice, Ares, or Jarvis.
- Backend/core modules remain **lightweight and stdlib-first** (`nova_engine`, `nova_backend`, `nova_browser`, `nova_credentials`, `nova_providers`, `nova_ai_router`, `nova_safety`, `nova_screen`, `nova_voice_stream`). **`PySide6==6.12.1`** is explicitly approved for the **Midnight Aurora** Qt Quick / QML presentation layer (`app/nova_qt.py` + `app/ui/`). Do **not** add paid services without explicit user approval.
- **Never** hardcode individual user sentences, song names, or website-specific hacks to mask reasoning bugs. Build reusable tools and let NOVA reason over full context + live desktop observation.
- **Never** leave early `return` statements that skip timer rescheduling inside UI queue drainers.
- **Never** drop a `WaveInRecorder` reference without calling `.abort()` — WinMM DMA writes into `self.buf` and GC use-after-free causes native `0xc0000005` crashes.
- **Never** interpolate user speech, AI output, or window titles directly into PowerShell scripts. Always pass via environment variables (`$env:NOVA_*`).
- **Never** pass `GEMINI_API_KEY` or any API key in URL query strings (`?key=`) or write/log any key material anywhere (`nova_profiles.json`, `nova_usage.json`, `runs/nova_memory.sqlite`, logs). Use provider auth headers + Windows Credential Manager (`nova_credentials.py`).
- **Never** probe multiple unrelated providers over HTTP to guess an API key's origin: always use local key-format detection (`detect_provider_from_key`), ask minimal inline user confirmation when ambiguous (`sk-...` / bare tokens), exclude local/custom/experimental endpoints (`SUPPORTED_PROVIDER_IDS`), filter incompatible models (`filter_compatible_models`), validate structured tool calling (`nova_probe_echo`), enforce free-first selection (`allow_paid_models=False` default), and never fabricate provider dollar credits/limits (`QuotaAndUsageManager`).
- **Never** let tests overwrite live `nova_prefs.json` — keep `nb.save_prefs` stubbed in tests.
- **Never** add continuous idle redraw timers to QML waveform/cursor overlays (idle CPU must stay `< 2%` of 1 core).
- **Never** rebuild the full PyInstaller / Inno Setup installer (`packaging/build_release.py`, `NOVA-Setup-*.exe`) automatically after every fix unless the user explicitly asks to rebuild, package, or update the installer. Test from Python source (`scripts/run_tests.py` / `main.py --check`) to save tokens and time.
- **Never** create new Markdown report files in the project root. Maintain **only**: `README.md`, `AGENTS.md`, `MEMORY.md`, `BUGS.md`.

## 3. Documentation Synchronization Rules
- New feature / file / dependency → update `README.md`
- New development rule / workflow constraint → update `AGENTS.md`
- Architectural decision / user requirement / milestone → update `MEMORY.md`
- New bug / fix / regression / verification → update `BUGS.md`

## 4. Safe Modification & Testing Workflow
1. Verify the reported problem in `runs/startup.log`, `runs/voice_activity.log`, `runs/crash.log`, or Windows Event Log.
2. Make the smallest surgical edit that fixes the root cause.
3. Run:
   ```powershell
   C:\Python314\python.exe -m py_compile "d:\ai projects\sky dive\main.py" "d:\ai projects\sky dive\app\nova_engine.py" "d:\ai projects\sky dive\app\nova_backend.py" "d:\ai projects\sky dive\app\nova_browser.py" "d:\ai projects\sky dive\app\nova_ai_router.py" "d:\ai projects\sky dive\app\nova_providers.py" "d:\ai projects\sky dive\app\nova_safety.py" "d:\ai projects\sky dive\app\nova_qt.py" "d:\ai projects\sky dive\app\ui\controller.py" "d:\ai projects\sky dive\app\nova_native_host.py" "d:\ai projects\sky dive\browser_ext\register_host.py"
   C:\Python314\python.exe "d:\ai projects\sky dive\main.py" --check
   C:\Python314\python.exe "d:\ai projects\sky dive\scripts\run_tests.py"
   ```
- **Native messaging security:** Never print debug logs to `stdout` in `nova_native_host.py`; always enforce `allowed_origins` for exact 32-char extension IDs and `HKCU`-only registration.
4. For any `NovaController` queue/lifecycle test, use isolated temporary runtime dirs with `nb.save_prefs` and `WaveInRecorder` stubbed cleanly.
5. Do **not** mark physical microphone, TTS room-acoustics, or sleep/resume tests as `VERIFIED` unless actually tested on hardware.
6. Update `BUGS.md` / `MEMORY.md` / `README.md` as appropriate.
