"""Real Tkinter root.after() + mainloop() Regression Suite for NOVA (BUG-A1..A13).

CRITICAL: Never calls _drain_queue() manually! All queue events are consumed by
the REAL Tkinter event loop timer.
"""

from __future__ import annotations

import json
import sys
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


def run_mainloop_tests() -> None:
    """REAL Tkinter mainloop() test — events are ONLY processed by root.after() timer!"""
    orig_save_prefs = nb.save_prefs
    nb.save_prefs = lambda _p: None  # Never overwrite the user's live nova_prefs.json!
    root = tk.Tk()
    root.withdraw()
    app = na.NovaApp(root)
    try:
        _run_mainloop_assertions(root, app)
    finally:
        nb.save_prefs = orig_save_prefs


def _run_mainloop_assertions(root: tk.Tk, app: na.NovaApp) -> None:
    app.auto_run_var.set(False)  # Prevent launching real OS apps during regression test
    app.tts_var.set(False)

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
    app.log_queue.put(("doctor_done", "Screen capture    ok\nfound in $GEMINI_API_KEY"))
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

    # BUG-A8: No global bind_all on feed_canvas
    assert_eq("BUG-A8_page_wheel_dict", set(app._page_canvases.keys()), {"home", "settings"})

    # BUG-A11: Floating window visibility sync
    app._hide_floating()
    assert_eq("BUG-A11_hide_syncs_var", app.show_floating_var.get(), False)
    app._show_floating()
    assert_eq("BUG-A11_show_syncs_var", app.show_floating_var.get(), True)

    # BUG-A7: Clean shutdown sets _closing and clears all timer handles
    app._on_close()
    assert_eq("BUG-A7_closing_flag", app._closing, True)
    assert_eq("BUG-A7_drain_timer_cleared", app._drain_job, None)
    assert_eq("BUG-A7_watchdog_timer_cleared", app._watchdog_job, None)


if __name__ == "__main__":
    run_static_tests()
    run_mainloop_tests()
    print("\nALL NOVA REGRESSION TESTS PASSED!")
