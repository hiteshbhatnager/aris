"""Core Backend, Security & Qt Controller Regression Suite for NOVA.

Zero Tkinter / legacy UI dependencies, zero real mic activation, zero live network calls,
and zero writes to user preferences or live profile stores.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import nova_ai_router as nrouter
import nova_backend as nb
import nova_credentials as ncred
import nova_engine as ne
import nova_providers as nprov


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
    assert_true("APPROVAL_policy_search_send_confirm", nb.is_destructive_command("search google for how to send a message") is not None)
    assert_true("APPROVAL_policy_search_yt_email_confirm", nb.is_destructive_command("search youtube for send email tutorial") is not None)
    assert_true("APPROVAL_policy_search_hi_tutorial_confirm", nb.is_destructive_command("search youtube for whatsapp message bhejne ka tutorial") is not None)
    assert_true("APPROVAL_search_en_ambiguous_confirm", nb.is_destructive_command("search for Alex to send a message to Alex") is not None)
    assert_true("APPROVAL_search_hi_ambiguous_confirm", nb.is_destructive_command("search Alex ko message bhej do") is not None)
    assert_true("APPROVAL_open_whatsapp_benign", nb.is_destructive_command("open whatsapp") is None)
    assert_true("APPROVAL_close_tab_benign", nb.is_destructive_command("close tab") is None)
    assert_true("APPROVAL_close_notepad_guarded", nb.is_destructive_command("close notepad") is not None)

    # Obsolete Tkinter UI files stay removed
    root_app = Path(__file__).resolve().parent.parent / "app"
    assert_eq("NO_LEGACY_TK_APP", (root_app / "nova_app.py").exists(), False)
    assert_eq("NO_LEGACY_TK_ICONS", (root_app / "nova_icons.py").exists(), False)
    assert_eq("NO_LEGACY_TK_TRAY", (root_app / "nova_tray.py").exists(), False)


def run_controller_regression_tests() -> None:
    """Isolated Qt NovaController lifecycle, approval guard, planner error & stop/exit tests."""
    from PySide6.QtWidgets import QApplication
    import ui.controller as nctrl

    ncred.set_memory_backend_for_tests(True)
    orig_prefs, orig_runs, orig_prof, orig_use = nb.save_prefs, nb.RUNS_DIR, nprov.PROFILES_PATH, nrouter.USAGE_PATH
    orig_mics, orig_mute = nb.list_wavein_devices, nb.get_muted_mic_prefixes
    qapp = QApplication.instance() or QApplication([])
    try:
        with tempfile.TemporaryDirectory(prefix="nova_qt_reg_") as td:
            td_p = Path(td)
            nb.save_prefs = lambda _p: None
            nb.RUNS_DIR = td_p / "runs"
            nprov.PROFILES_PATH = td_p / "profiles.json"
            nrouter.USAGE_PATH = td_p / "usage.json"
            nb.list_wavein_devices = lambda: [(0, "Mock Mic")]
            nb.get_muted_mic_prefixes = lambda: set()

            ctrl = nctrl.NovaController()
            try:
                # 1) End-to-end approval guard on English, Hinglish & ambiguous send phrases
                for tag, phrase in (
                    ("en", "send a message to Alex"),
                    ("hi", "Alex ko message bhej do"),
                    ("ambig", "search the tutorial to send a message to Alex"),
                ):
                    with patch.object(nb, "try_fast_local_command", side_effect=AssertionError("Must not execute before confirmation!")), \
                         patch.object(nrouter, "execute_task_with_router", side_effect=AssertionError("Must not invoke planner before confirmation!")):
                        ctrl.submitCommand(phrase)
                    assert_true(f"APPROVAL_e2e_{tag}_pending", ctrl._approval_pending is not None)
                    assert_eq(f"APPROVAL_e2e_{tag}_state", ctrl.fsm.state, ne.VoiceState.WAITING_FOR_APPROVAL)
                    ctrl.resolveApproval(False)
                    assert_eq(f"APPROVAL_e2e_{tag}_denied_clears", (ctrl._approval_pending, ctrl.fsm.state), (None, ne.VoiceState.IDLE))

                # 2) Planner failure (e.g. 503) fails visibly with sanitized text, no fallback execution
                fake_prof = nprov.ProviderProfile(
                    profile_id="gemini_test", name="Gemini", provider_id="gemini",
                    base_url="https://generativelanguage.googleapis.com/v1beta",
                    selected_model="gemini-3.1-flash-lite", connection_state=nprov.CONN_VERIFIED,
                    last_verified_at="2026-12-25",
                )
                with patch.object(ctrl.profile_mgr, "get_usable_profiles", return_value=[fake_prof]), \
                     patch.object(nb, "build_unified_context", return_value={"desktop": {"active_title": "Desktop"}, "memory": {}}), \
                     patch.object(nb, "try_fast_local_command", return_value=None), \
                     patch.object(nrouter, "execute_task_with_router", side_effect=nprov.ProviderError(nprov.CONN_UNAVAILABLE, "HTTP 503 AIzaSyFakeKey123456789012345")):
                    ctrl.submitCommand("do complex task")
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline and ctrl.isBusy:
                        ctrl._drain_queue()
                        qapp.processEvents()
                        time.sleep(0.02)
                    ctrl._drain_queue()
                assert_eq("PLAN_503_not_busy", ctrl.isBusy, False)
                assert_eq("PLAN_503_error_state", ctrl.fsm.state, ne.VoiceState.ERROR)
                assert_true("PLAN_503_sanitized", "AIzaSy" not in ctrl.statusDetail)

                # 3) Partial batch: fast step 1 succeeds, remaining step planner fails -> no error claim erasing step 1
                seen = []
                def _step1_then_none(c, **kw):
                    if c == "open youtube":
                        seen.append(c)
                        return "Opened YouTube."
                    return None
                with patch.object(ctrl.profile_mgr, "get_usable_profiles", return_value=[fake_prof]), \
                     patch.object(nb, "build_unified_context", return_value={"desktop": {"active_title": "YouTube"}, "memory": {}}), \
                     patch.object(nb, "try_fast_local_command", side_effect=_step1_then_none), \
                     patch.object(nrouter, "execute_task_with_router", side_effect=nprov.ProviderError(nprov.CONN_UNAVAILABLE, "Service unavailable")):
                    ctrl._run_command_bg("open youtube and unknown task", command_steps=["open youtube", "unknown task"])
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline and ctrl.isBusy:
                        ctrl._drain_queue()
                        qapp.processEvents()
                        time.sleep(0.02)
                    ctrl._drain_queue()
                assert_eq("PLAN_PARTIAL_fast_ran_once", seen, ["open youtube"])
                assert_eq("PLAN_PARTIAL_unlocked", ctrl.isBusy, False)

                # 4) Stale session event is rejected after stopAll() bump
                stale_gen = ctrl.fsm.session_gen
                ctrl.stopAll()
                ctrl._handle_event("cmd_result", {"gen": stale_gen, "cmd": "old", "msg": "Stale msg", "ok": True})
                assert_eq("STOP_RACE_stale_ignored", ctrl.statusDetail, "Stopped.")
                assert_eq("STOP_RACE_stop_clears_caption", ctrl.widgetCaption, "")

                # 5) Freefall-parity Qt controller & QML compilation tests
                assert_eq("NO_DEAD_FREEFALL_CONFIG", hasattr(nb, "CONFIG_PATH") or hasattr(nb, "FREEFALL_PYTHON"), False)
                ctrl.setExecutionMode("guide")
                assert_eq("MODE_set_guide", ctrl.executionMode, "guide")
                ctrl.setExecutionMode("dry_run")
                assert_eq("MODE_set_dry_run", ctrl.executionMode, "dry_run")
                ctrl.setExecutionMode("drive")

                with patch.object(nb, "win32_scroll", side_effect=AssertionError("Demo dry-run must not scroll")):
                    ctrl.runQuickDryRunDemo()
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline and ctrl.isBusy:
                        ctrl._drain_queue()
                        qapp.processEvents()
                        time.sleep(0.02)
                    ctrl._drain_queue()
                assert_eq("DRYRUN_quick_demo_done", ctrl.isBusy, False)
                assert_true("DRYRUN_quick_demo_annot", len(ctrl.screenAnnotations) >= 1)
                ctrl.clearAnnotations()
                assert_eq("ANNOT_cleared", len(ctrl.screenAnnotations), 0)

                with patch.object(nb, "win32_scroll", side_effect=AssertionError("Replay dry-run must not scroll")):
                    ctrl.replayInDryRun("scroll up")
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline and ctrl.isBusy:
                        ctrl._drain_queue()
                        qapp.processEvents()
                        time.sleep(0.02)
                    ctrl._drain_queue()
                assert_true("REPLAY_dry_run_annot", len(ctrl.screenAnnotations) >= 1)
                ctrl.clearAnnotations()

                # Countdown approval expiry auto-cancels (never auto-approves!)
                ctrl._start_approval_prompt({"cmd": "delete file"}, "Confirm?")
                assert_true("APPROVAL_countdown_active", ctrl._approval_pending is not None)
                ctrl._approval_remaining_s = 1
                ctrl._on_approval_countdown_tick()
                assert_eq("APPROVAL_countdown_auto_cancels", (ctrl._approval_pending, ctrl.fsm.state), (None, ne.VoiceState.IDLE))

                # Per-app notes via controller
                ctrl.addAppNote("Slack", "Keep replies brief")
                assert_eq("CTRL_appnotes_added", len(ctrl.appNotesItems), 1)
                ctrl.removeAppNote("Slack")
                assert_eq("CTRL_appnotes_removed", len(ctrl.appNotesItems), 0)

                # Verify updated QML files load cleanly with zero QML warnings/errors
                from PySide6.QtCore import QUrl
                from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
                qml_dir = Path(__file__).resolve().parent.parent / "app" / "ui" / "qml"
                eng = QQmlApplicationEngine()
                eng.rootContext().setContextProperty("nova", ctrl)
                for qml_rel in (
                    "Main.qml",
                    "ConfirmPillWindow.qml",
                    "AnnotationOverlayWindow.qml",
                    "pages/HomePage.qml",
                    "pages/ActivityPage.qml",
                    "pages/SettingsPage.qml",
                ):
                    comp = QQmlComponent(eng, QUrl.fromLocalFile(str(qml_dir / qml_rel)))
                    errs = [e.toString() for e in comp.errors()] if comp.isError() else []
                    assert_eq(f"QML_clean_{qml_rel.replace('/', '_')}", errs, [])

                # Verify cross-thread wake signal stays queued onto GUI thread (BUG-A36 / 0x8001010d)
                import threading as _th
                from PySide6.QtCore import QObject, Qt, Slot
                seen_tids: list[int] = []
                gui_tid = _th.get_ident()
                class _WakeProbe(QObject):
                    @Slot()
                    def on_wake(self) -> None:
                        seen_tids.append(_th.get_ident())
                probe = _WakeProbe()
                ctrl.showMainRequested.connect(probe.on_wake, Qt.ConnectionType.QueuedConnection)
                t_wake = _th.Thread(target=lambda: ctrl.showMainRequested.emit(), daemon=True)
                t_wake.start()
                t_wake.join(timeout=1.5)
                deadline_w = time.monotonic() + 1.5
                while time.monotonic() < deadline_w and not seen_tids:
                    qapp.processEvents()
                    time.sleep(0.01)
                assert_eq("WAKE_SIGNAL_runs_on_gui_thread", seen_tids, [gui_tid])

                # 6) Clean exitApp stops timers and marks forceExit
                ctrl.exitApp()
                assert_eq("EXIT_sets_force_exit", ctrl.forceExit, True)
                assert_eq("EXIT_stops_drain_timer", ctrl._drain_timer.isActive(), False)
                assert_eq("EXIT_stops_watchdog_timer", ctrl._busy_watchdog_timer.isActive(), False)
            finally:
                ctrl.stopAll()
    finally:
        nb.save_prefs, nb.RUNS_DIR, nprov.PROFILES_PATH, nrouter.USAGE_PATH = orig_prefs, orig_runs, orig_prof, orig_use
        nb.list_wavein_devices, nb.get_muted_mic_prefixes = orig_mics, orig_mute
        ncred.set_memory_backend_for_tests(False)


if __name__ == "__main__":
    run_static_tests()
    run_controller_regression_tests()
    print("\nALL NOVA REGRESSION TESTS PASSED!")
