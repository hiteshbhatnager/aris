"""Real Tkinter root.after() + mainloop() Regression Suite for NOVA (BUG-A1..A13).

CRITICAL: Never calls _drain_queue() manually! All queue events are consumed by
the REAL Tkinter event loop timer.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import nova_app as na
import nova_backend as nb
import nova_engine as ne


def assert_eq(name: str, actual, expected) -> None:
    if actual != expected:
        raise AssertionError(f"{name}: expected {expected!r}, got {actual!r}")
    print(f"PASS  {name}")


def assert_true(name: str, cond: bool, detail: str = "") -> None:
    if not cond:
        raise AssertionError(f"{name}: assertion failed {detail}")
    print(f"PASS  {name}")


def run_static_tests() -> None:
    # BUG-A2: Centralized NOVA wake word (prefix-only, no old aliases)
    assert_eq("BUG-A2_nova_prefix", ne.extract_after_wake_word("Hey Nova open Chrome"), (True, "open Chrome"))
    assert_eq("BUG-A2_hello_nova", ne.extract_after_wake_word("Hello Nova, scroll down"), (True, "scroll down"))
    assert_eq("BUG-A2_ok_nova", ne.extract_after_wake_word("OK Nova"), (True, ""))
    assert_eq("BUG-A2_hindi_nova", ne.extract_after_wake_word("हे नोवा क्रोम खोलो"), (True, "क्रोम खोलो"))
    assert_eq("BUG-A2_strip_only_prefix", ne.strip_wake_prefix("Hey Nova search for Nova launcher"), "search for Nova launcher")
    assert_eq("BUG-A2_reject_alice", ne.extract_after_wake_word("Hey Alice open Chrome"), (False, ""))
    assert_eq("BUG-A2_reject_ares", ne.extract_after_wake_word("Hey Ares open Chrome"), (False, ""))
    assert_eq("BUG-A2_reject_jarvis", ne.extract_after_wake_word("Jarvis open Chrome"), (False, ""))
    assert_eq("BUG-A2_reject_chatter", ne.extract_after_wake_word("random talk with friends"), (False, ""))

    # BUG-A6: Verify header auth and no ?key= in URL
    src_backend = (Path(__file__).resolve().parent.parent / "app" / "nova_backend.py").read_text(encoding="utf-8")
    assert_true("BUG-A6_header_auth", '"x-goog-api-key": api_key' in src_backend)
    assert_true("BUG-A6_no_url_key", "?key=" not in src_backend)

    # BUG-A9: Tool validation rejects shell commands & unsafe targets
    ok, _ = ne.validate_tool_call("shell_command", {"command": "rm -rf /"})
    assert_eq("BUG-A9_block_shell", ok, False)
    ok2, _ = ne.validate_tool_call("open_app", {"target": "notepad; powershell -enc abc"})
    assert_eq("BUG-A9_block_injection", ok2, False)
    ok3, _ = ne.validate_tool_call("open_app", {"target": "chrome"})
    assert_eq("BUG-A9_allow_chrome", ok3, True)
    tool_s, _ = ne.classify_command_to_tool("cmd /c dir")
    assert_eq("BUG-A9_classify_shell", tool_s, "shell_command")

    # BUG-A12: WinMM error handling for invalid device id
    rec = nb.WaveInRecorder(9999, max_seconds=1)
    rc = rec.start()
    assert_true("BUG-A12_invalid_mic_rc", rc != 0 and bool(rec.last_error), f"rc={rc} err={rec.last_error}")

    # BUG-A13: No PowerShell string interpolation in close_any_windows_app
    assert_true("BUG-A13_env_var_ps", "$env:NOVA_CLOSE_TARGET" in src_backend and "$env:NOVA_CLOSE_CANDS" in src_backend)

    # Prefs migration defaults
    assert_eq("DEFAULTS_silence", nb.DEFAULT_PREFS["end_of_speech_silence_s"], 0.8)
    assert_eq("DEFAULTS_followup", nb.DEFAULT_PREFS["follow_up_window_s"], 20.0)
    assert_eq("DEFAULTS_init_timeout", nb.DEFAULT_PREFS["initial_speech_timeout_s"], 10.0)
    assert_eq("DEFAULTS_auto_followup", nb.DEFAULT_PREFS["auto_follow_up"], True)
    assert_eq("DEFAULTS_auto_run_voice", nb.DEFAULT_PREFS["auto_run_voice"], True)
    assert_eq("DEFAULTS_automation_mode", nb.DEFAULT_PREFS["automation_mode"], "visual")
    assert_eq("DEFAULTS_cursor_speed", nb.DEFAULT_PREFS["cursor_speed"], "fast")

    # Rebrand check
    assert_eq("REBRAND_APP_NAME", ne.APP_NAME, "NOVA")
    assert_eq("REBRAND_TAGLINE", ne.APP_TAGLINE, "Intelligence in motion.")

    # Secret scrubbing in logger
    logger = ne.StructuredLogger(Path(__file__).resolve().parent.parent / "runs")
    assert_eq("LOG_SCRUB", logger.scrub("key=AIzaSyFakeKey123456789012345"), "key=[REDACTED_KEY]")

    # Approval classifier: English & Hinglish send variants must request confirmation;
    # benign searches and app opens must not be falsely blocked; existing guards preserved.
    assert_true("APPROVAL_send_a_message", nb.is_destructive_command("send a message to Alex") is not None)
    assert_true("APPROVAL_send_this_email", nb.is_destructive_command("send this email to Alex") is not None)
    assert_true("APPROVAL_send_msg_polite", nb.is_destructive_command("please send my message to Alex") is not None)
    assert_true("APPROVAL_send_hinglish_ko", nb.is_destructive_command("Alex ko message bhej do") is not None)
    assert_true("APPROVAL_send_hinglish_email", nb.is_destructive_command("Alex ko email bhejo") is not None)
    assert_true("APPROVAL_send_hinglish_ek_msg", nb.is_destructive_command("Alex ko ek msg bhej dena") is not None)
    assert_true("APPROVAL_compound_en_search_then_send", nb.is_destructive_command("search for Alex and then send a message to Alex") is not None)
    assert_true("APPROVAL_compound_hi_search_aur_send", nb.is_destructive_command("search for Alex aur Alex ko message bhej do") is not None)
    assert_true("APPROVAL_compound_open_and_send", nb.is_destructive_command("open whatsapp and send a message to Alex") is not None)
    assert_true("APPROVAL_delete_preserved", nb.is_destructive_command("delete old files") is not None)
    assert_true("APPROVAL_tutorial_send_ambiguous_confirm", nb.is_destructive_command("search the tutorial to send a message to Alex") is not None)
    # Conservative false-positive policy: no search/tutorial exemption for recognized send phrases
    assert_true("APPROVAL_policy_search_send_confirm", nb.is_destructive_command("search google for how to send a message") is not None)
    assert_true("APPROVAL_policy_search_yt_email_confirm", nb.is_destructive_command("search youtube for send email tutorial") is not None)
    assert_true("APPROVAL_policy_search_hi_tutorial_confirm", nb.is_destructive_command("search youtube for whatsapp message bhejne ka tutorial") is not None)
    assert_true("APPROVAL_search_en_ambiguous_confirm", nb.is_destructive_command("search for Alex to send a message to Alex") is not None)
    assert_true("APPROVAL_search_hi_ambiguous_confirm", nb.is_destructive_command("search Alex ko message bhej do") is not None)
    assert_true("APPROVAL_open_whatsapp_benign", nb.is_destructive_command("open whatsapp") is None)
    assert_true("APPROVAL_close_tab_benign", nb.is_destructive_command("close tab") is None)
    assert_true("APPROVAL_close_notepad_guarded", nb.is_destructive_command("close notepad") is not None)


def run_mainloop_tests() -> None:
    """REAL Tkinter mainloop() test — events are ONLY processed by root.after() timer!"""
    orig_save_prefs = nb.save_prefs
    orig_runs_dir = nb.RUNS_DIR
    orig_list_mics = nb.list_wavein_devices
    orig_muted = nb.get_muted_mic_prefixes
    orig_rec_start = nb.WaveInRecorder.start
    orig_stt = nb.transcribe_wav_with_gemini
    orig_show_sub = na.ScreenOverlay.show_subtitle

    def _forbid(*_a, **_kw):
        raise AssertionError("Voice/mic/network entry point must NEVER be called during UI regression tests!")

    nb.save_prefs = lambda _p: None  # Never overwrite the user's live nova_prefs.json!
    nb.list_wavein_devices = lambda: [(0, "Mock Mic (Test)")]
    nb.get_muted_mic_prefixes = lambda: set()
    nb.WaveInRecorder.start = _forbid
    nb.transcribe_wav_with_gemini = _forbid
    na.ScreenOverlay.show_subtitle = lambda *_a, **_kw: None  # Do not flash overlays on screen during tests

    with tempfile.TemporaryDirectory(prefix="nova_test_") as tmpdir:
        nb.RUNS_DIR = Path(tmpdir)  # Never write test events into real user logs/sqlite!
        root = tk.Tk()
        root.withdraw()
        app = na.NovaApp(root)
        try:
            _run_mainloop_assertions(root, app)
        finally:
            nb.save_prefs = orig_save_prefs
            nb.RUNS_DIR = orig_runs_dir
            nb.list_wavein_devices = orig_list_mics
            nb.get_muted_mic_prefixes = orig_muted
            nb.WaveInRecorder.start = orig_rec_start
            nb.transcribe_wav_with_gemini = orig_stt
            na.ScreenOverlay.show_subtitle = orig_show_sub


def _run_mainloop_assertions(root: tk.Tk, app: na.NovaApp) -> None:
    app.auto_run_var.set(False)  # Prevent launching real OS apps during regression test
    app.tts_var.set(False)

    # Check initial compact Home welcome view & live readiness strip BEFORE feed messages replace hero
    root.geometry("820x560")
    root.update_idletasks()
    assert_true("UI_hero_logo_compact", app.hero_logo is not None and app.hero_logo.winfo_exists() and app.hero_logo.size <= 52)
    assert_true("UI_strip_initial_mic_off", app._home_mic_lbl.cget("text").startswith("Mic: Off"))

    # Live state & settings transitions must update readiness strip (no mic hardware opened!)
    orig_mode = app.interaction_mode_var.get()
    orig_wake = app.require_wake_var.get()
    orig_guard = app.confirm_destructive_var.get()
    try:
        app.interaction_mode_var.set("voice_agent")
        assert_eq("UI_strip_mode_voice_agent", app._home_mode_lbl.cget("text"), "Mode: Voice Agent")
        app.require_wake_var.set(False)
        assert_eq("UI_strip_mic_direct", app._home_mic_lbl.cget("text"), "Mic: Off (direct mic)")
        app.confirm_destructive_var.set(False)
        assert_eq("UI_strip_guard_off", app._home_guard_lbl.cget("text"), "Safety confirm off")

        app.wake_mode = True
        app._set_status("standby", "Standby test")
        assert_eq("UI_strip_mic_standby", app._home_mic_lbl.cget("text"), "Mic: Standby (direct mic)")
        app.listening = True
        app._set_status("listening", "Listening test")
        assert_eq("UI_strip_mic_listening", app._home_mic_lbl.cget("text"), "Mic: Listening (direct mic)")
        app.listening = False
        app._transcribing = True
        app._set_status("transcribing", "Processing test")
        assert_eq("UI_strip_mic_processing", app._home_mic_lbl.cget("text"), "Mic: Processing")
        app._transcribing = False
        app.wake_mode = False
        app._set_status("paused", "Paused test")
        assert_eq("UI_strip_mic_paused", app._home_mic_lbl.cget("text"), "Mic: Paused")
        app._set_status("ready", "Ready test")
        assert_eq("UI_strip_mic_off_again", app._home_mic_lbl.cget("text"), "Mic: Off (direct mic)")
    finally:
        app.listening = False
        app._transcribing = False
        app.wake_mode = False
        app.interaction_mode_var.set(orig_mode)
        app.require_wake_var.set(orig_wake)
        app.confirm_destructive_var.set(orig_guard)
        app._set_status("ready", "Click the mic or type a command to begin.")

    # Helper: run mainloop for `ms` milliseconds
    def pump(ms: int) -> None:
        done = tk.BooleanVar(value=False)
        root.after(ms, lambda: done.set(True))
        root.wait_variable(done)

    # Test BUG-A1: Sequence of HEARD_IGNORED -> WAKE_ONLY -> CONVERSATIONAL_REPLY -> EXCEPTION -> VALID CMD
    start_events = app._queue_events_processed
    gen = app.fsm.session_gen

    app.log_queue.put(("voice_ok", {"gen": gen, "rid": "r1", "heard": "hello random talk", "commands": [], "reply": "", "awaiting": False, "ms": 50}))
    pump(180)
    assert_true("BUG-A1_drain_alive_after_HEARD_IGNORED", app._drain_job is not None)

    app.log_queue.put(("voice_ok", {"gen": gen, "rid": "r2", "heard": "Hey Nova", "commands": [], "reply": "", "awaiting": False, "ms": 50}))
    pump(180)
    assert_true("BUG-A1_drain_alive_after_WAKE_ONLY", app._drain_job is not None)

    app.log_queue.put(("voice_ok", {"gen": gen, "rid": "r3", "heard": "thank you", "commands": [], "reply": "You're welcome!", "awaiting": True, "ms": 50}))
    pump(180)
    assert_true("BUG-A1_drain_alive_after_REPLY", app._drain_job is not None)

    # Inject malformed event that triggers an exception inside _process_single_event
    app.log_queue.put(("log_ev", "NO_PIPE_SEPARATOR"))
    pump(180)
    assert_true("BUG-A1_drain_alive_after_EVENT_EXCEPTION", app._drain_job is not None and app._queue_errors >= 1)

    # Final valid event MUST STILL be processed automatically by root.after()!
    app.log_queue.put(("voice_ok", {"gen": gen, "rid": "r4", "heard": "open calculator", "commands": ["open calculator"], "reply": "", "awaiting": True, "ms": 50}))
    pump(220)
    assert_eq("BUG-A1_final_valid_cmd_consumed", app._last_transcript, "open calculator")
    assert_true("BUG-A1_events_count_grew", app._queue_events_processed >= start_events + 5)

    # BUG-A3: Stale wake_resume dict must be ignored
    stale_gen = app.fsm.session_gen - 5
    app.wake_mode = False
    app.log_queue.put(("wake_resume", {"gen": stale_gen, "rid": "s1", "mode": "followup", "type": "wake_resume", "ts": time.monotonic()}))
    pump(160)
    assert_eq("BUG-A3_stale_wake_resume_ignored", app.listening, False)

    # BUG-A4: reset_voice_engine preserves unrelated events & drops stale voice events
    app.log_queue.put(("voice_ok", {"gen": app.fsm.session_gen, "rid": "old", "heard": "stale cmd", "commands": [], "reply": "", "awaiting": True, "ms": 10}))
    app.log_queue.put(("doctor_done", {"gen": app.fsm.session_gen + 1, "text": "Screen capture    ok\nfound in $GEMINI_API_KEY"}))
    app.reset_voice_engine()
    pump(220)
    assert_true("BUG-A4_reset_kept_drain_alive", app._drain_job is not None)
    assert_true("BUG-A4_reset_dropped_stale_voice", app._last_transcript != "stale cmd")
    assert_true("BUG-A4_reset_preserved_unrelated", any(r == "Health Check" for r, _, _ in app.session_items))

    # BUG-A5: stop_all bumps session_gen, clears _transcribing & pending_approval
    g_before = app.fsm.session_gen
    app._transcribing = True
    app.pending_approval = {"commands": ["close chrome"], "provider": "fake:demo"}
    app.stop_all()
    assert_true("BUG-A5_stop_bumps_gen", app.fsm.session_gen > g_before)
    assert_eq("BUG-A5_stop_clears_transcribing", app._transcribing, False)
    assert_eq("BUG-A5_stop_clears_approval", app.pending_approval, None)

    # UI cleanup checks at compact minimum window size (820x560)
    assert_eq("UI_diag_tiles_present", set(app._diag_tiles.keys()), {"state", "queue", "health", "audio"})
    # Composer mic/send settled actual geometry check at compact (820x560) & wider (1120x740) sizes
    app._show_page("home")
    comp = app.mic_btn.master.master
    actions = app.mic_btn.master
    assert_true("UI_composer_text_shrinkable", app.task_input.winfo_reqwidth() < 100, f"reqw={app.task_input.winfo_reqwidth()}")
    comp_pack_order = [str(w) for w in comp.pack_slaves()]
    assert_eq("UI_composer_actions_packed_first", comp_pack_order[0], str(actions))

    root.deiconify()
    try:
        for tw, th in ((820, 560), (1120, 740)):
            root.geometry(f"{tw}x{th}+40+40")
            pump(100)
            root.update_idletasks()
            root.update()
            rw, rh = root.winfo_width(), root.winfo_height()
            assert_true(f"UI_root_reached_{tw}x{th}", abs(rw - tw) <= 12 and abs(rh - th) <= 12, f"got={rw}x{rh}")
            assert_true(f"UI_actions_mapped_{tw}x{th}", actions.winfo_ismapped() == 1)
            assert_true(f"UI_mic_mapped_{tw}x{th}", app.mic_btn.winfo_ismapped() == 1)
            assert_true(f"UI_send_mapped_{tw}x{th}", app.send_btn.winfo_ismapped() == 1)
            assert_true(f"UI_mic_size_{tw}x{th}", app.mic_btn.winfo_width() >= 32 and app.mic_btn.winfo_height() >= 32, f"{app.mic_btn.winfo_width()}x{app.mic_btn.winfo_height()}")
            assert_true(f"UI_send_size_{tw}x{th}", app.send_btn.winfo_width() >= 32 and app.send_btn.winfo_height() >= 32, f"{app.send_btn.winfo_width()}x{app.send_btn.winfo_height()}")
            cw = comp.winfo_width()
            aw = actions.winfo_width()
            ax = actions.winfo_x()
            assert_true(f"UI_actions_inside_comp_{tw}x{th}", ax >= 0 and ax + aw <= cw, f"ax={ax} aw={aw} cw={cw}")
            mx, mw = app.mic_btn.winfo_x(), app.mic_btn.winfo_width()
            sx, sw = app.send_btn.winfo_x(), app.send_btn.winfo_width()
            assert_true(f"UI_buttons_inside_actions_{tw}x{th}", mx >= 0 and mx + mw <= sx and sx + sw <= aw, f"m=({mx},{mw}) s=({sx},{sw}) aw={aw}")
    finally:
        root.withdraw()
    app._show_page("history")
    root.update_idletasks()
    assert_true("UI_diag_state_populated", "g" in app._diag_tiles["state"].cget("text"))
    app._show_page("settings")
    root.update_idletasks()
    assert_true("UI_settings_canvas_present", "settings" in app._page_canvases)
    app._toggle_sidebar()
    assert_eq("UI_sidebar_collapsed_width", int(app.sidebar.cget("width")), 60)
    app._toggle_sidebar()
    assert_eq("UI_sidebar_expanded_width", int(app.sidebar.cget("width")), 204)
    app._show_page("home")

    # BUG-A8: No global bind_all on feed_canvas
    assert_eq("BUG-A8_page_wheel_dict", set(app._page_canvases.keys()), {"home", "settings"})

    # BUG-A11: Floating window visibility sync
    app._hide_floating()
    assert_eq("BUG-A11_hide_syncs_var", app.show_floating_var.get(), False)
    app._show_floating()
    assert_eq("BUG-A11_show_syncs_var", app.show_floating_var.get(), True)

    # Phase H.1: voice_ok with auto_run_var=True & wake_mode=True must NOT raise TypeError on tts.is_speaking
    orig_exec = app._execute_commands
    orig_sched = app._schedule_wake_restart
    orig_fast = nb.try_fast_local_command
    exec_calls: list[list[str]] = []
    sched_calls: list[int] = []
    try:
        def _stub_sched(delay_ms=180) -> None:
            sched_calls.append(int(delay_ms))
            app._pending_restart = True

        app._execute_commands = lambda cmds, _prov, **kw: exec_calls.append(list(cmds))
        app._schedule_wake_restart = _stub_sched
        app.auto_run_var.set(True)
        app.wake_mode = True
        app.running = False
        app.listening = False
        app._pending_restart = False
        app._last_chunk_at = time.monotonic()
        errs_before = app._queue_errors
        gen_ar = app.fsm.session_gen
        app.log_queue.put(("voice_ok", {"gen": gen_ar, "rid": "ar1", "heard": "scroll down", "commands": ["scroll down"], "reply": "", "awaiting": True, "ms": 40}))
        pump(200)
        assert_eq("BUG-A20_autorun_no_queue_error", app._queue_errors, errs_before)
        assert_eq("BUG-A20_autorun_executed_cmd", exec_calls, [["scroll down"]])
        assert_true("BUG-A20_autorun_scheduled_wake_restart", len(sched_calls) == 1, f"sched={sched_calls}")

        # Fast command completion with wake_mode=False must exit EXECUTING -> IDLE
        app._execute_commands = orig_exec
        nb.try_fast_local_command = lambda cmd, **kw: "Scrolled down."
        app.wake_mode = False
        app.auto_follow_up_var.set(False)
        app.fsm.transition(ne.VoiceState.EXECUTING, "test_exec", force=True)
        app._execute_commands(["scroll down"], "local:test", bypass_guard=True)
        assert_eq("BUG-A21_fast_done_exits_executing", app.fsm.state, ne.VoiceState.IDLE)

        # Watchdog timeout from EXECUTING with wake_mode=False settles in IDLE (no timeout loop)
        app.fsm.transition(ne.VoiceState.EXECUTING, "test_stuck", force=True)
        app.fsm._entered_at = time.monotonic() - 120.0
        app.wake_mode = False
        app._wake_watchdog()
        assert_eq("BUG-A21_watchdog_exec_to_idle", app.fsm.state, ne.VoiceState.IDLE)
        assert_eq("BUG-A21_watchdog_exec_not_timed_out", app.fsm.is_timed_out(), False)

        # Watchdog timeout from RECOVERING resets out of RECOVERING instead of no-op looping
        sched_calls.clear()
        app.wake_mode = True
        app._consecutive_recoveries = 0
        app.fsm.transition(ne.VoiceState.RECOVERING, "test_stuck_rec", force=True)
        app.fsm._entered_at = time.monotonic() - 20.0
        app._wake_watchdog()
        assert_eq("BUG-A21_watchdog_rec_resets_to_idle", app.fsm.state, ne.VoiceState.IDLE)
        assert_eq("BUG-A21_watchdog_rec_not_timed_out", app.fsm.is_timed_out(), False)
        assert_eq("BUG-A21_watchdog_rec_count", app._consecutive_recoveries, 1)
        assert_true("BUG-A21_watchdog_rec_restarts", len(sched_calls) == 1, f"sched={sched_calls}")

        # Watchdog timeout after MAX_CONSECUTIVE_RECOVERIES pauses wake_mode cleanly
        sched_calls.clear()
        app.wake_mode = True
        app._consecutive_recoveries = na.MAX_CONSECUTIVE_RECOVERIES
        app.fsm.transition(ne.VoiceState.RECOVERING, "test_max_rec", force=True)
        app.fsm._entered_at = time.monotonic() - 20.0
        app._wake_watchdog()
        assert_eq("BUG-A21_watchdog_max_stops_wake", app.wake_mode, False)
        assert_eq("BUG-A21_watchdog_max_idle", app.fsm.state, ne.VoiceState.IDLE)
        assert_eq("BUG-A21_watchdog_max_no_restart", len(sched_calls), 0)

        # Mocked end-to-end approval guard: English & Hinglish send commands must stop at
        # confirmation in BOTH submit_command_text() and _execute_commands() (no real send!).
        orig_fast_called = []
        nb.try_fast_local_command = lambda cmd, **kw: (orig_fast_called.append(cmd), "SENT")[1]
        app.confirm_destructive_var.set(True)
        app.running = False
        app.pending_approval = None
        app.submit_command_text("send a message to Alex")
        assert_true("APPROVAL_e2e_submit_en_pending", app.pending_approval is not None and app.pending_approval["commands"] == ["send a message to Alex"])
        assert_eq("APPROVAL_e2e_submit_en_state", app.fsm.state, ne.VoiceState.WAITING_FOR_APPROVAL)
        assert_eq("APPROVAL_e2e_submit_en_not_executed", orig_fast_called, [])
        app._resolve_approval(False)
        assert_eq("APPROVAL_e2e_submit_en_denied_clears", app.pending_approval, None)

        app._execute_commands(["Alex ko message bhej do"], "local:test")
        assert_true("APPROVAL_e2e_exec_hi_pending", app.pending_approval is not None and app.pending_approval["commands"] == ["Alex ko message bhej do"])
        assert_eq("APPROVAL_e2e_exec_hi_state", app.fsm.state, ne.VoiceState.WAITING_FOR_APPROVAL)
        assert_eq("APPROVAL_e2e_exec_hi_not_executed", orig_fast_called, [])
        app._resolve_approval(False)
        assert_eq("APPROVAL_e2e_exec_hi_denied_clears", app.pending_approval, None)

        app.submit_command_text("search for Alex to send a message to Alex")
        assert_true("APPROVAL_e2e_ambiguous_en_pending", app.pending_approval is not None and app.pending_approval["commands"] == ["search for Alex to send a message to Alex"])
        assert_eq("APPROVAL_e2e_ambiguous_en_state", app.fsm.state, ne.VoiceState.WAITING_FOR_APPROVAL)
        assert_eq("APPROVAL_e2e_ambiguous_en_not_executed", orig_fast_called, [])
        app._resolve_approval(False)
        assert_eq("APPROVAL_e2e_ambiguous_en_denied_clears", app.pending_approval, None)

        # Planner failure safety: 503 / general exception must FAIL VISIBLY without calling Freefall CLI
        # or executor, must sanitize secrets, ignore stale sessions, and preserve genuine vision plans.
        orig_plan_fn = nb.plan_with_gemini
        orig_read_env = nb.read_user_env_var
        orig_cli = app._run_freefall_cli
        orig_uctx = nb.build_unified_context
        cli_calls: list[tuple[str, str]] = []
        try:
            nb.read_user_env_var = lambda name: "AIzaSyFakeSecretKey1234567890" if name == "GEMINI_API_KEY" else None
            nb.build_unified_context = lambda **_kw: {}
            nb.try_fast_local_command = lambda cmd, **kw: None
            app._run_freefall_cli = lambda goal, prov: cli_calls.append((goal, prov))

            # 1) HTTP 503 planner failure -> visible sanitized error, NO CLI call, FSM -> IDLE
            def _raise_503(*_a, **_kw):
                raise RuntimeError("HTTP 503 Service Unavailable key=AIzaSyFakeSecretKey1234567890")
            nb.plan_with_gemini = _raise_503
            app._execute_commands(["unfamiliar complex goal"], "gemini:test")
            pump(250)
            assert_eq("PLAN_503_no_cli", cli_calls, [])
            assert_eq("PLAN_503_fsm_idle", app.fsm.state, ne.VoiceState.IDLE)
            assert_true("PLAN_503_visible_error", "503" in app._last_error and "AIzaSy" not in app._last_error, f"err={app._last_error!r}")

            # 2) General exception -> sanitized message (no raw exception / secret leakage), NO CLI call
            def _raise_gen(*_a, **_kw):
                raise ValueError("raw internal detail sk-SecretShouldNeverLeak12345")
            nb.plan_with_gemini = _raise_gen
            app._execute_commands(["another complex goal"], "gemini:test")
            pump(250)
            assert_eq("PLAN_ERR_no_cli", cli_calls, [])
            assert_eq("PLAN_ERR_fsm_idle", app.fsm.state, ne.VoiceState.IDLE)
            assert_true("PLAN_ERR_sanitized", "SecretShouldNeverLeak" not in app._last_error and "raw internal" not in app._last_error, f"err={app._last_error!r}")

            # 3) Stale session plan_result is ignored (no CLI call, no state overwrite)
            stale_gen = app.fsm.session_gen - 2
            app.log_queue.put(("plan_result", {"gen": stale_gen, "goal": "stale", "provider": "gemini:test", "plan": {"mode": "vision", "vision_goal": "stale goal"}}))
            pump(180)
            assert_eq("PLAN_STALE_ignored", cli_calls, [])

            # 4) Genuine successful vision plan still routes to _run_freefall_cli
            cur_gen = app.fsm.session_gen
            app.log_queue.put(("plan_result", {"gen": cur_gen, "goal": "click submit", "provider": "gemini:test", "plan": {"mode": "vision", "vision_goal": "click submit button"}}))
            pump(180)
            assert_eq("PLAN_VISION_routes_cli", cli_calls, [("click submit button", "gemini:test")])

            # 5) Invalid tools plan fails visibly without falling back to Freefall CLI
            cli_calls.clear()
            app.log_queue.put(("plan_result", {"gen": cur_gen, "goal": "bad", "provider": "gemini:test", "plan": {"mode": "tools", "steps": [{"tool": "shell_command", "args": {"command": "dir"}}]}}))
            pump(180)
            assert_eq("PLAN_INVALID_TOOLS_no_cli", cli_calls, [])
            assert_eq("PLAN_INVALID_TOOLS_fsm_idle", app.fsm.state, ne.VoiceState.IDLE)
            assert_true("PLAN_INVALID_TOOLS_truthful_msg", "remaining goal was not executed" in app._last_error.lower() and "no action was executed" not in app._last_error.lower(), f"err={app._last_error!r}")

            # 6) Partial batch: fast action succeeds, remaining goal hits 503 -> no replay, no fallback, truthful message
            cli_calls.clear()
            partial_fast_calls: list[str] = []
            def _partial_fast(cmd: str, **_kw):
                if cmd == "scroll down":
                    partial_fast_calls.append(cmd)
                    return "Scrolled down."
                return None
            nb.try_fast_local_command = _partial_fast
            nb.plan_with_gemini = _raise_503
            app._execute_commands(["scroll down", "unfamiliar complex goal"], "gemini:test", bypass_guard=True)
            pump(250)
            assert_eq("PLAN_PARTIAL_fast_ran_once", partial_fast_calls, ["scroll down"])
            assert_eq("PLAN_PARTIAL_no_cli_fallback", cli_calls, [])
            assert_eq("PLAN_PARTIAL_fsm_idle", app.fsm.state, ne.VoiceState.IDLE)
            assert_true(
                "PLAN_PARTIAL_truthful_error",
                "remaining goal was not executed" in app._last_error.lower()
                and "no automatic fallback" in app._last_error.lower()
                and "no action was executed" not in app._last_error.lower(),
                f"err={app._last_error!r}",
            )
            assert_true("PLAN_PARTIAL_truthful_status", "remaining goal not executed" in app.status_detail_var.get().lower(), f"status={app.status_detail_var.get()!r}")

            # 7) Stop/subprocess race guards (deterministic mocked Popen, no real subprocesses!)
            import threading as _th
            orig_popen = na.subprocess.Popen
            orig_handle_line = app._handle_cli_line
            handled_lines: list[str] = []
            app._handle_cli_line = lambda s: handled_lines.append(s)

            class _FakeProc:
                def __init__(self, lines, enter_ev=None, gate_ev=None, rc=0):
                    self.stdout = self._iter(lines)
                    self.terminated = False
                    self._rc = rc
                    self._enter_ev = enter_ev
                    self._gate_ev = gate_ev
                    if enter_ev is not None:
                        enter_ev.set()

                def _iter(self, lines):
                    if self._gate_ev is not None:
                        self._gate_ev.wait(timeout=2.0)
                    for ln in lines:
                        yield ln

                def poll(self):
                    return 0 if self.terminated else None

                def terminate(self):
                    self.terminated = True

                def wait(self, timeout=None):
                    return self._rc

            try:
                # 7a) Stale AND untagged legacy cli_line / cli_done / cli_err / doctor_done must FAIL CLOSED
                stale_g = app.fsm.session_gen
                app.fsm.bump_session()
                app.running = True
                app._set_screen_viewing(True)
                app.status_detail_var.set("New task running")
                items_before = len(app.session_items)
                app.log_queue.put(("cli_line", {"gen": stale_g, "line": "OLD_LINE\n"}))
                app.log_queue.put(("doctor_done", {"gen": stale_g, "text": "Screen capture    ok\nfound in $GEMINI_API_KEY"}))
                app.log_queue.put(("cli_err", {"gen": stale_g, "error": "OLD_ERR"}))
                app.log_queue.put(("cli_done", {"gen": stale_g, "code": 1}))
                # Untagged legacy strings & dicts missing 'gen' must also be rejected!
                app.log_queue.put(("cli_line", "UNTAGGED_LINE\n"))
                app.log_queue.put(("cli_line", {"line": "NO_GEN_LINE\n"}))
                app.log_queue.put(("doctor_done", "Screen capture    ok\nfound in $GEMINI_API_KEY"))
                app.log_queue.put(("cli_err", "UNTAGGED_ERR"))
                app.log_queue.put(("cli_done", "0"))
                pump(260)
                assert_eq("STOP_RACE_stale_cli_line_ignored", handled_lines, [])
                assert_eq("STOP_RACE_stale_doctor_ignored", len(app.session_items), items_before)
                assert_eq("STOP_RACE_stale_done_keeps_running", app.running, True)
                assert_eq("STOP_RACE_stale_done_keeps_screen", app.viewing_screen, True)
                assert_eq("STOP_RACE_stale_done_keeps_status", app.status_detail_var.get(), "New task running")

                # 7b) Stop during pre-Popen / in-Popen window: stale launch is immediately terminated & never owned
                popen_entered = _th.Event()
                popen_release = _th.Event()
                created_procs: list[_FakeProc] = []

                def _slow_popen(*_a, **_kw):
                    popen_entered.set()
                    popen_release.wait(timeout=2.0)
                    p = _FakeProc(["should not emit\n"])
                    created_procs.append(p)
                    return p

                na.subprocess.Popen = _slow_popen
                app.running = False
                app._spawn_proc(["mock-cli"], is_vision=True)
                assert_true("STOP_RACE_popen_started", popen_entered.wait(timeout=1.5))
                app.stop_all()
                popen_release.set()
                pump(220)
                assert_eq("STOP_RACE_stale_proc_terminated", created_procs[0].terminated, True)
                assert_eq("STOP_RACE_no_stale_handle", app.process, None)
                assert_eq("STOP_RACE_no_stale_lines_emitted", handled_lines, [])

                # 7c) Older worker finally-block must NOT clear a newer task's self.process handle
                old_enter = _th.Event()
                old_gate = _th.Event()
                old_proc_holder: list[_FakeProc] = []

                def _old_popen(*_a, **_kw):
                    p = _FakeProc(["old"], enter_ev=old_enter, gate_ev=old_gate)
                    old_proc_holder.append(p)
                    return p

                na.subprocess.Popen = _old_popen
                app._spawn_proc(["old-cli"])
                assert_true("STOP_RACE_old_proc_started", old_enter.wait(timeout=1.5))
                app.fsm.bump_session()
                newer_proc = _FakeProc(["new"])
                with app._proc_lock:
                    app.process = newer_proc
                old_gate.set()
                pump(220)
                assert_true("STOP_RACE_newer_handle_preserved", app.process is newer_proc)
                with app._proc_lock:
                    app.process = None

                # 7d) Normal completion still emits cli_line, doctor_done & cli_done for current session
                handled_lines.clear()
                items_before = len(app.session_items)
                na.subprocess.Popen = lambda *_a, **_kw: _FakeProc(["NORMAL_LINE\n", "Screen capture    ok\n", "found in $GEMINI_API_KEY\n"], rc=0)
                app._spawn_proc(["mock-doctor"], is_doctor=True)
                pump(260)
                assert_true("STOP_RACE_normal_cli_line", any("NORMAL_LINE" in ln for ln in handled_lines), f"lines={handled_lines}")
                assert_true("STOP_RACE_normal_doctor_done", len(app.session_items) == items_before + 1)
                assert_eq("STOP_RACE_normal_cli_done_clears_running", app.running, False)
                assert_eq("STOP_RACE_normal_handle_cleared", app.process, None)
            finally:
                na.subprocess.Popen = orig_popen
                app._handle_cli_line = orig_handle_line
        finally:
            nb.plan_with_gemini = orig_plan_fn
            nb.read_user_env_var = orig_read_env
            nb.build_unified_context = orig_uctx
            app._run_freefall_cli = orig_cli
    finally:
        app._execute_commands = orig_exec
        app._schedule_wake_restart = orig_sched
        nb.try_fast_local_command = orig_fast
        app.auto_run_var.set(False)
        app.wake_mode = False

    # BUG-A7: Clean shutdown sets _closing and clears all timer handles
    app._on_close()
    assert_eq("BUG-A7_closing_flag", app._closing, True)
    assert_eq("BUG-A7_drain_timer_cleared", app._drain_job, None)
    assert_eq("BUG-A7_watchdog_timer_cleared", app._watchdog_job, None)


if __name__ == "__main__":
    run_static_tests()
    run_mainloop_tests()
    print("\nALL NOVA REGRESSION TESTS PASSED!")
