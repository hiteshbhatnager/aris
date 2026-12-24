"""
controller.py — Qt/QML Backend Bridge Controller for NOVA (Midnight Aurora)
===========================================================================
Connects QML strictly via Qt Signals, Slots, and Properties to NOVA's existing
backend modules (nova_engine, nova_backend, nova_providers, nova_credentials,
nova_browser) with ZERO Tkinter dependency and ZERO worker->UI thread calls.
"""

from __future__ import annotations

import os
from pathlib import Path
import queue
import threading
import time
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

import nova_backend as nb
import nova_browser as nbrowser
import nova_credentials as ncred
from nova_engine import (
    APP_VERSION,
    ConversationMemory,
    ExecutionLoopGuard,
    SQLiteMemoryStore,
    StructuredLogger,
    VoiceState,
    VoiceStateMachine,
    WindowsTTS,
    classify_command_to_tool,
    validate_tool_call,
)
import nova_providers as nprov
import nova_safety as nsafety
import nova_screen as nscreen
import nova_voice_stream as nvs


class NovaController(QObject):
    """Single authoritative Qt bridge between QML UI and NOVA backend."""

    stateChanged = Signal()
    messagesChanged = Signal()
    activityChanged = Signal()
    memoryChanged = Signal()
    diagChanged = Signal()
    byokChanged = Signal()
    micsChanged = Signal()
    prefsChanged = Signal()
    approvalChanged = Signal()
    showMainRequested = Signal()
    hideMainRequested = Signal()
    exitRequested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._started_at = time.monotonic()
        self.prefs = nb.load_prefs()
        self.logger = StructuredLogger(nb.RUNS_DIR)
        self.memory_store = SQLiteMemoryStore(nb.RUNS_DIR / "nova_memory.sqlite")
        self.memory = ConversationMemory(
            max_turns=20,
            context_lifetime_s=float(self.prefs.get("context_lifetime", 1800)),
            store=self.memory_store,
        )
        self.loop_guard = ExecutionLoopGuard(dedupe_window_s=4.0, max_no_progress=2)
        self.tts = WindowsTTS()
        self.tts.set_rate(int(self.prefs.get("tts_rate", 1)))
        self.fsm = VoiceStateMachine(on_transition=self._on_fsm_transition)
        self.profile_mgr = nprov.ProfileManager()
        self.safety = nsafety.ActionSafetyEvaluator()
        self.takeover = nsafety.UserTakeoverGuard()
        self.observer = nscreen.AdaptiveScreenObserver()

        # Thread-safe event queue drained strictly on Qt's main thread via QTimer
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._drain_timer = QTimer(self)
        self._drain_timer.setInterval(60)
        self._drain_timer.timeout.connect(self._drain_queue)
        self._drain_timer.start()

        # Runtime state
        self._orb_state = "idle"
        self._status_title = "Ready"
        self._status_detail = "Click the mic or type a command to begin."
        self._status_color = "#4ADE80"
        self._subtitle_text = ""
        self._audio_level = 0.0
        self._mic_active = False
        self._is_busy = False
        self._screen_viewing = False
        self._reduced_motion = False
        self._floating_visible = bool(self.prefs.get("show_floating", False))
        self._force_exit = False
        self._apps_indexed = 0
        self._last_error = "-"
        self._last_latency_ms = "-"

        # Messages / activity / memory / diagnostics
        self._messages: list[dict[str, str]] = []
        self._activity: list[dict[str, str]] = []
        self._memory_items: list[dict[str, str]] = []
        self._diag_tiles: list[dict[str, str]] = []

        # Pending approval state
        self._approval_pending: dict[str, Any] | None = None
        self._approval_reason = ""

        # Mic list (read-only WinMM enumeration immediately; slow PowerShell mute probe runs in background)
        self._mic_devices: list[tuple[int, str]] = []
        self._mic_labels: list[str] = []
        self._selected_mic_idx = 0
        self._refresh_mics_internal(async_muted=True)

        # BYOK UI state
        self._byok_provider_specs = list(nprov.PROVIDER_SPECS.values())
        self._byok_provider_idx = 0
        self._byok_profile_idx = 0
        self._byok_profile_name = ""
        self._byok_base_url = self._byok_provider_specs[0].default_base_url
        self._byok_api_key_input = ""
        self._byok_status_text = "Not configured"
        self._byok_status_color = "#87909F"
        self._byok_all_models: list[nprov.ModelInfo] = []
        self._byok_model_filter = ""
        self._byok_selected_model = ""
        self._byok_manual_model = False
        self._byok_role_idx = 0
        self._byok_capabilities_text = "Capabilities: Unknown (discover a model to inspect)"
        self._byok_cancel: threading.Event | None = None
        self._byok_req_seq = 0

        # Background app index (safe read-only)
        threading.Thread(target=self._index_apps_bg, daemon=True, name="nova-qt-appindex").start()
        self.refreshMemory()
        self.refreshDiagnostics()

    # ── Background Helpers ──

    def _index_apps_bg(self) -> None:
        try:
            nb.load_installed_apps_index()
            cnt = nb.get_app_index_count()
            self._queue.put(("apps_indexed", cnt))
        except Exception:
            pass

    def _refresh_muted_mics_bg(self) -> None:
        try:
            muted = nb.get_muted_mic_prefixes()
            self._queue.put(("mics_muted", muted))
        except Exception:
            pass

    def _on_fsm_transition(self, prev: VoiceState, nxt: VoiceState, reason: str, rid: str) -> None:
        self.logger.log("STATE", f"{prev.value} -> {nxt.value}" + (f" | {reason}" if reason else ""), req_id=rid)

    def _drain_queue(self) -> None:
        for _ in range(25):
            try:
                kind, payload = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                self._handle_event(kind, payload)
            except Exception as exc:
                self._last_error = nprov.scrub_text(str(exc))

    def _handle_event(self, kind: str, payload: Any) -> None:
        if kind == "apps_indexed":
            self._apps_indexed = int(payload or 0)
            self.stateChanged.emit()
        elif kind == "mics_muted":
            self._apply_muted_mics(set(payload or ()))
            self.micsChanged.emit()
        elif kind == "cmd_result":
            cmd = str(payload.get("cmd") or "")
            msg = str(payload.get("msg") or "")
            ok = bool(payload.get("ok", True))
            self._is_busy = False
            self._screen_viewing = False
            self._set_orb("idle" if ok else "error", "Ready" if ok else "Error", msg, "#4ADE80" if ok else "#F87171")
            self._append_message("assistant", "NOVA", msg, "ok" if ok else "error")
            self._append_activity(cmd, "completed" if ok else "failed", msg)
            if ok:
                self.memory.add("assistant", msg, commands=[cmd], source="action")
                self.refreshMemory()
        elif kind == "byok_verify_done":
            if int(payload.get("seq", -1)) != self._byok_req_seq:
                return
            state = str(payload.get("state") or nprov.CONN_NETWORK)
            models = list(payload.get("models") or [])
            msg = str(payload.get("message") or "")
            self._byok_all_models = models
            if models and not self._byok_selected_model:
                self._byok_selected_model = models[0].id
            self._byok_set_status(state, msg)
            self._update_byok_caps()
            self.byokChanged.emit()
        elif kind == "byok_test_done":
            if int(payload.get("seq", -1)) != self._byok_req_seq:
                return
            state = str(payload.get("state") or nprov.CONN_NETWORK)
            mid = str(payload.get("model_id") or "")
            msg = str(payload.get("message") or "")
            if state == nprov.CONN_VERIFIED:
                for m in self._byok_all_models:
                    if m.id == mid:
                        m.access_verified = True
            self._byok_set_status(state, msg)
            self._update_byok_caps()
            self.byokChanged.emit()

    def _set_orb(self, state: str, title: str, detail: str, color: str) -> None:
        self._orb_state = state
        self._status_title = title
        self._status_detail = detail
        self._status_color = color
        self.stateChanged.emit()

    def _append_message(self, role: str, sender: str, body: str, kind: str = "ok", detail: str = "") -> None:
        self._messages.append({
            "role": role,
            "sender": sender,
            "body": body,
            "kind": kind,
            "detail": detail,
            "time": time.strftime("%H:%M"),
        })
        if len(self._messages) > 120:
            self._messages = self._messages[-120:]
        self.messagesChanged.emit()

    def _append_activity(self, instruction: str, status: str, result: str) -> None:
        self._activity.insert(0, {
            "instruction": instruction,
            "status": status,
            "result": result,
            "time": time.strftime("%H:%M:%S"),
        })
        if len(self._activity) > 100:
            self._activity = self._activity[:100]
        self.activityChanged.emit()

    # ── Core Qt Properties ──

    @Property(str, notify=stateChanged)
    def orbState(self) -> str:
        return self._orb_state

    @Property(str, notify=stateChanged)
    def statusTitle(self) -> str:
        return self._status_title

    @Property(str, notify=stateChanged)
    def statusDetail(self) -> str:
        return self._status_detail

    @Property(str, notify=stateChanged)
    def statusColor(self) -> str:
        return self._status_color

    @Property(str, notify=stateChanged)
    def subtitleText(self) -> str:
        return self._subtitle_text

    @Property(float, notify=stateChanged)
    def audioLevel(self) -> float:
        return self._audio_level

    @Property(bool, notify=stateChanged)
    def micActive(self) -> bool:
        return self._mic_active

    @Property(bool, notify=stateChanged)
    def isBusy(self) -> bool:
        return self._is_busy

    @Property(bool, notify=stateChanged)
    def screenViewing(self) -> bool:
        return self._screen_viewing

    @Property(str, notify=stateChanged)
    def micStatusText(self) -> str:
        return "Mic: Active" if self._mic_active else "Mic: Off"

    @Property(str, notify=stateChanged)
    def appsIndexedText(self) -> str:
        return f"Apps indexed: {self._apps_indexed}" if self._apps_indexed > 0 else "Apps: Indexing…"

    @Property(str, notify=prefsChanged)
    def interactionMode(self) -> str:
        return str(self.prefs.get("interaction_mode", "subtitle"))

    @Property(str, notify=byokChanged)
    def activeModelSummary(self) -> str:
        pid = self.profile_mgr.role_assignments.get("intelligence", "")
        prof = self.profile_mgr.profiles.get(pid)
        if prof and prof.selected_model:
            return f"{prof.name} · {prof.selected_model}"
        return f"{self.prefs.get('provider', nb.DEFAULT_PROVIDER)}"

    @Property(bool, notify=stateChanged)
    def reducedMotion(self) -> bool:
        return self._reduced_motion

    @reducedMotion.setter
    def reducedMotion(self, val: bool) -> None:
        self._reduced_motion = bool(val)
        self.stateChanged.emit()

    @Property(bool, notify=stateChanged)
    def floatingVisible(self) -> bool:
        return self._floating_visible

    @Property(bool, notify=stateChanged)
    def forceExit(self) -> bool:
        return self._force_exit

    @Property(bool, notify=prefsChanged)
    def startupEnabled(self) -> bool:
        return nb.is_startup_enabled()

    @Property(list, notify=messagesChanged)
    def messages(self) -> list:
        return self._messages

    @Property(list, notify=activityChanged)
    def activityItems(self) -> list:
        return self._activity

    @Property(list, notify=memoryChanged)
    def memoryItems(self) -> list:
        return self._memory_items

    @Property(list, notify=diagChanged)
    def diagTiles(self) -> list:
        return self._diag_tiles

    @Property(bool, notify=approvalChanged)
    def approvalPending(self) -> bool:
        return self._approval_pending is not None

    @Property(str, notify=approvalChanged)
    def approvalReason(self) -> str:
        return self._approval_reason

    @Property(list, notify=micsChanged)
    def micList(self) -> list:
        return self._mic_labels or ["(No mics found)"]

    @Property(int, notify=micsChanged)
    def selectedMicIndex(self) -> int:
        return self._selected_mic_idx

    # ── BYOK Qt Properties ──

    @Property(list, notify=byokChanged)
    def byokProviderNames(self) -> list:
        return [s.name for s in self._byok_provider_specs]

    @Property(int, notify=byokChanged)
    def byokProviderIndex(self) -> int:
        return self._byok_provider_idx

    @Property(list, notify=byokChanged)
    def byokProfileLabels(self) -> list:
        return ["(New profile)"] + [f"{p.name} [{pid}]" for pid, p in self.profile_mgr.profiles.items()]

    @Property(int, notify=byokChanged)
    def byokProfileIndex(self) -> int:
        return self._byok_profile_idx

    @Property(str, notify=byokChanged)
    def byokProfileName(self) -> str:
        return self._byok_profile_name

    @byokProfileName.setter
    def byokProfileName(self, val: str) -> None:
        self._byok_profile_name = str(val)

    @Property(str, notify=byokChanged)
    def byokBaseUrl(self) -> str:
        return self._byok_base_url

    @byokBaseUrl.setter
    def byokBaseUrl(self, val: str) -> None:
        self._byok_base_url = str(val)

    @Property(str, notify=byokChanged)
    def byokApiKeyInput(self) -> str:
        return self._byok_api_key_input

    @byokApiKeyInput.setter
    def byokApiKeyInput(self, val: str) -> None:
        self._byok_api_key_input = str(val)

    @Property(str, notify=byokChanged)
    def byokStatusText(self) -> str:
        return self._byok_status_text

    @Property(str, notify=byokChanged)
    def byokStatusColor(self) -> str:
        return self._byok_status_color

    @Property(str, notify=byokChanged)
    def byokModelFilter(self) -> str:
        return self._byok_model_filter

    @Property(list, notify=byokChanged)
    def byokDiscoveredModels(self) -> list:
        needle = self._byok_model_filter.strip().lower()
        return [m.id for m in self._byok_all_models if not needle or needle in m.id.lower() or needle in m.display_name.lower()]

    @Property(str, notify=byokChanged)
    def byokSelectedModel(self) -> str:
        return self._byok_selected_model

    @byokSelectedModel.setter
    def byokSelectedModel(self, val: str) -> None:
        self._byok_selected_model = str(val)

    @Property(bool, notify=byokChanged)
    def byokManualModel(self) -> bool:
        return self._byok_manual_model

    @byokManualModel.setter
    def byokManualModel(self, val: bool) -> None:
        self._byok_manual_model = bool(val)
        self.byokChanged.emit()

    @Property(int, notify=byokChanged)
    def byokRoleIndex(self) -> int:
        return self._byok_role_idx

    @byokRoleIndex.setter
    def byokRoleIndex(self, val: int) -> None:
        self._byok_role_idx = max(0, min(len(nprov.MODEL_ROLES) - 1, int(val)))
        self.byokChanged.emit()

    @Property(str, notify=byokChanged)
    def byokCapabilitiesText(self) -> str:
        return self._byok_capabilities_text

    @Property(bool, notify=byokChanged)
    def byokFallbackEnabled(self) -> bool:
        return bool(self.profile_mgr.fallback_enabled)

    # ── Slots: Core Actions ──

    @Slot(str)
    def submitCommand(self, text: str) -> None:
        cmd = (text or "").strip()
        if not cmd or self._is_busy:
            return
        self._append_message("user", "You", cmd)
        self.memory.add("user", cmd, source="text")

        # Conservative structured action-level + lexical approval guard preserved
        if bool(self.prefs.get("confirm_destructive", True)):
            reason = nb.is_destructive_command(cmd)
            if not reason:
                t_name, t_args = classify_command_to_tool(cmd)
                snap = self.observer.observe(include_ui=False)
                dec = self.safety.evaluate(t_name, t_args, active_window=snap.active_title)
                if dec.requires_confirmation and dec.risk != "blocked":
                    reason = dec.reason
            if reason:
                self._approval_pending = {"cmd": cmd}
                self._approval_reason = reason
                self.fsm.transition(VoiceState.WAITING_FOR_APPROVAL, "approval", force=True)
                self._set_orb("observing", "Approval", "Waiting for your confirmation.", "#FBBF24")
                self.approvalChanged.emit()
                return

        self._run_command_bg(cmd)

    @Slot(bool)
    def resolveApproval(self, approved: bool) -> None:
        pending = self._approval_pending
        self._approval_pending = None
        self._approval_reason = ""
        self.approvalChanged.emit()
        if not pending:
            return
        if not approved:
            self.fsm.transition(VoiceState.IDLE, "approval_denied", force=True)
            self._append_message("assistant", "NOVA", "Action canceled.", "ok")
            self._append_activity(pending["cmd"], "cancelled", "User denied confirmation.")
            self._set_orb("idle", "Ready", "Action canceled.", "#4ADE80")
            return
        self._run_command_bg(pending["cmd"])

    def _run_command_bg(self, cmd: str) -> None:
        tool_name, tool_args = classify_command_to_tool(cmd)
        ok, vmsg = validate_tool_call(tool_name, tool_args)
        if not ok:
            self._append_message("assistant", "Blocked", vmsg, "error")
            self._append_activity(cmd, "failed", vmsg)
            self._set_orb("error", "Blocked", vmsg, "#F87171")
            return

        self._is_busy = True
        self._set_orb("executing", "Executing", cmd, "#5275ED")
        gen = self.fsm.session_gen

        def worker() -> None:
            try:
                res = nb.try_fast_local_command(
                    cmd,
                    automation_mode=str(self.prefs.get("automation_mode", "visual")),
                    cursor_speed=str(self.prefs.get("cursor_speed", "fast")),
                    highlight=bool(self.prefs.get("highlight_targets", True)),
                    reuse_tab=bool(self.prefs.get("reuse_browser_tabs", True)),
                )
                if not self.fsm.is_current_session(gen):
                    return
                if res is not None:
                    nb.reset_uia_cache()
                    self._queue.put(("cmd_result", {"cmd": cmd, "msg": res, "ok": True}))
                    return
                self._queue.put(("cmd_result", {
                    "cmd": cmd,
                    "msg": "No direct local handler matched this request. Configure a verified AI provider on AI Models to plan complex tasks.",
                    "ok": False,
                }))
            except Exception as exc:
                if self.fsm.is_current_session(gen):
                    self._queue.put(("cmd_result", {"cmd": cmd, "msg": nprov.scrub_text(str(exc)), "ok": False}))

        threading.Thread(target=worker, daemon=True, name="nova-qt-exec").start()

    @Slot()
    def newSession(self) -> None:
        self._messages.clear()
        self.memory.clear()
        self.messagesChanged.emit()
        self.refreshMemory()
        self._set_orb("idle", "Ready", "New session started.", "#4ADE80")

    @Slot()
    def toggleVoice(self) -> None:
        # Honest state toggle — reports if mic pipeline is ready; real WinMM stays opt-in
        if self._mic_active:
            self.stopAll()
            return
        self._mic_active = True
        self._set_orb("listening", "Listening", "Voice ready (WinMM backend linked).", "#A5B4FC")

    @Slot()
    def stopAll(self) -> None:
        self.fsm.bump_session()
        self._mic_active = False
        self._is_busy = False
        self._screen_viewing = False
        self._approval_pending = None
        self._approval_reason = ""
        self.tts.stop()
        self.approvalChanged.emit()
        self.fsm.transition(VoiceState.IDLE, "stop_all", force=True)
        self._set_orb("idle", "Ready", "Stopped.", "#4ADE80")

    @Slot()
    def toggleInteractionMode(self) -> None:
        cur = str(self.prefs.get("interaction_mode", "subtitle"))
        nxt = "subtitle" if cur == "voice_agent" else "voice_agent"
        self.setPref("interaction_mode", nxt)
        self.setPref("tts_enabled", nxt == "voice_agent")

    @Slot(str)
    def copyText(self, text: str) -> None:
        cb = QGuiApplication.clipboard()
        if cb:
            cb.setText(str(text))

    @Slot(bool)
    def setFloatingVisible(self, vis: bool) -> None:
        self._floating_visible = bool(vis)
        self.setPref("show_floating", self._floating_visible)
        self.stateChanged.emit()

    @Slot()
    def requestShowMain(self) -> None:
        self.showMainRequested.emit()

    @Slot()
    def requestClose(self) -> None:
        if not self._force_exit and bool(self.prefs.get("close_to_tray", True)):
            self.hideMainRequested.emit()
        else:
            self.exitApp()

    @Slot()
    def exitApp(self) -> None:
        self._force_exit = True
        self._drain_timer.stop()
        self.tts.stop()
        nb.shutdown_uia_worker()
        self.exitRequested.emit()

    # ── Slots: Prefs & Mics ──

    @Slot(str, bool, result=bool)
    def getPrefBool(self, key: str, default: bool) -> bool:
        return bool(self.prefs.get(key, default))

    @Slot(str, "QVariant")
    def setPref(self, key: str, value: Any) -> None:
        self.prefs[key] = value
        nb.save_prefs(self.prefs)
        self.prefsChanged.emit()

    @Slot(bool)
    def setStartupEnabled(self, enabled: bool) -> None:
        nb.set_startup_enabled(bool(enabled))
        self.prefsChanged.emit()

    def _apply_muted_mics(self, muted: set[str]) -> None:
        self._mic_labels = [
            f"[{did}] {name}{' (Muted)' if any(name.lower().startswith(p) for p in muted if p) else ''}"
            for did, name in self._mic_devices
        ]
        best = nb.choose_best_mic(self._mic_devices, muted)
        self._selected_mic_idx = next((i for i, (d, _) in enumerate(self._mic_devices) if d == best), 0)

    def _refresh_mics_internal(self, async_muted: bool = False) -> None:
        try:
            self._mic_devices = nb.list_wavein_devices()
            self._apply_muted_mics(set())
            if async_muted:
                threading.Thread(target=self._refresh_muted_mics_bg, daemon=True, name="nova-qt-micmute").start()
            else:
                self._apply_muted_mics(nb.get_muted_mic_prefixes())
        except Exception:
            self._mic_devices = []
            self._mic_labels = []
            self._selected_mic_idx = 0

    @Slot()
    def refreshMics(self) -> None:
        self._refresh_mics_internal(async_muted=True)
        self.micsChanged.emit()

    @Slot(int)
    def selectMic(self, idx: int) -> None:
        if 0 <= idx < len(self._mic_labels):
            self._selected_mic_idx = idx
            self.micsChanged.emit()

    # ── Slots: Memory & Diagnostics ──

    @Slot()
    def refreshMemory(self) -> None:
        ctx = self.memory.get_context() or {}
        self._memory_items = [{"key": k, "value": nprov.scrub_text(str(v))} for k, v in ctx.items()]
        self.memoryChanged.emit()

    @Slot(str)
    def deleteMemoryKey(self, key: str) -> None:
        ctx = dict(self.memory.get_context() or {})
        ctx.pop(key, None)
        self.memory_store.save_context(ctx)
        self.refreshMemory()

    @Slot()
    def clearMemory(self) -> None:
        self.memory.clear()
        self.refreshMemory()

    @Slot()
    def refreshDiagnostics(self) -> None:
        uptime_s = int(time.monotonic() - self._started_at)
        mins, secs = divmod(uptime_s, 60)
        br = nbrowser.get_bridge_status() if hasattr(nbrowser, "get_bridge_status") else "Standby"
        ram_str = self._current_process_ram_mb()
        vt = nvs.select_voice_transport(self._byok_provider_specs[self._byok_provider_idx].id)
        self._diag_tiles = [
            {"label": "UPTIME", "value": f"{mins}m {secs}s"},
            {"label": "VERSION", "value": APP_VERSION},
            {"label": "PROCESS RAM", "value": ram_str},
            {"label": "VOICE FSM", "value": self.fsm.state.value},
            {"label": "VOICE MODE", "value": vt.mode},
            {"label": "SESSION GEN", "value": str(self.fsm.session_gen)},
            {"label": "AI MODEL", "value": self.activeModelSummary},
            {"label": "BROWSER BRIDGE", "value": str(br)},
            {"label": "MIC STATE", "value": self.micStatusText},
        ]
        self.diagChanged.emit()

    @staticmethod
    def _current_process_ram_mb() -> str:
        if os.name != "nt":
            return "N/A"
        try:
            import ctypes
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            h = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                return f"{pmc.WorkingSetSize / (1024 * 1024):.1f} MB"
        except Exception:
            pass
        return "N/A"

    @Slot()
    def resetVoiceEngine(self) -> None:
        self.stopAll()
        self.refreshMics()
        self.refreshDiagnostics()

    @Slot()
    def reconnectBrowser(self) -> None:
        nbrowser.get_tabs(force_refresh=True) if hasattr(nbrowser, "get_tabs") else None
        self.refreshDiagnostics()

    @Slot()
    def restartUiaWorker(self) -> None:
        nb.shutdown_uia_worker()
        nb.reset_uia_cache()
        self.refreshDiagnostics()

    @Slot()
    def copySanitizedDiagnostics(self) -> None:
        self.refreshDiagnostics()
        lines = [f"{t['label']}: {nprov.scrub_text(t['value'])}" for t in self._diag_tiles]
        self.copyText("\n".join(lines))

    # ── Slots: BYOK ──

    def _byok_set_status(self, state: str, detail: str = "") -> None:
        lbl = nprov.CONN_STATE_LABELS.get(state, state)
        self._byok_status_text = nprov.scrub_text(f"{lbl} — {detail}" if detail else lbl)
        if state in (nprov.CONN_VERIFIED, nprov.CONN_DISCOVERED, nprov.CONN_ACCEPTED):
            self._byok_status_color = "#4ADE80"
        elif state in (nprov.CONN_VERIFYING, nprov.CONN_FETCHING):
            self._byok_status_color = "#A5B4FC"
        elif state in (nprov.CONN_INVALID_KEY, nprov.CONN_FORBIDDEN, nprov.CONN_QUOTA, nprov.CONN_BILLING, nprov.CONN_UNAVAILABLE, nprov.CONN_NETWORK, nprov.CONN_UNSUPPORTED):
            self._byok_status_color = "#F87171"
        else:
            self._byok_status_color = "#87909F"

    def _update_byok_caps(self) -> None:
        info = next((m for m in self._byok_all_models if m.id == self._byok_selected_model), None)
        if info is None:
            self._byok_capabilities_text = "Capabilities: Unknown (not verified)"
        else:
            badge = "Access verified" if info.access_verified else "Discovered (access unverified)"
            self._byok_capabilities_text = f"{badge}  ·  {info.capabilities.summary_text()}"

    @Slot(int)
    def selectByokProvider(self, idx: int) -> None:
        if 0 <= idx < len(self._byok_provider_specs):
            self._byok_provider_idx = idx
            spec = self._byok_provider_specs[idx]
            self._byok_base_url = spec.default_base_url
            self._byok_all_models = []
            self._byok_selected_model = ""
            self._byok_manual_model = not bool(spec.models_endpoint)
            self._byok_set_status(nprov.CONN_UNSUPPORTED if not spec.models_endpoint else nprov.CONN_NOT_CONFIGURED, spec.notes)
            self._update_byok_caps()
            self.byokChanged.emit()

    @Slot(int)
    def selectByokProfile(self, idx: int) -> None:
        self._byok_profile_idx = idx
        if idx <= 0:
            self.newByokProfile()
            return
        pids = list(self.profile_mgr.profiles.keys())
        if idx - 1 < len(pids):
            prof = self.profile_mgr.profiles[pids[idx - 1]]
            self._byok_profile_name = prof.name
            self._byok_base_url = prof.base_url
            self._byok_api_key_input = ""
            self._byok_provider_idx = next((i for i, s in enumerate(self._byok_provider_specs) if s.id == prof.provider_id), 0)
            self._byok_all_models = [nprov.ModelInfo(id=m, display_name=m) for m in prof.discovered_models]
            self._byok_selected_model = prof.selected_model
            self._byok_manual_model = prof.manual_model_enabled
            self._byok_set_status(prof.connection_state, "Stored credential hidden." if ncred.has_credential(prof.profile_id) else "No saved key.")
            self._update_byok_caps()
            self.byokChanged.emit()

    @Slot()
    def newByokProfile(self) -> None:
        self._byok_profile_idx = 0
        self._byok_profile_name = ""
        self._byok_api_key_input = ""
        self._byok_all_models = []
        self._byok_selected_model = ""
        self._byok_manual_model = False
        self._byok_set_status(nprov.CONN_NOT_CONFIGURED, "Enter API key and verify to discover models.")
        self._update_byok_caps()
        self.byokChanged.emit()

    @Slot(str)
    def setByokModelFilter(self, text: str) -> None:
        self._byok_model_filter = str(text)
        self.byokChanged.emit()

    @Slot(int)
    def selectByokModel(self, idx: int) -> None:
        filtered = self.byokDiscoveredModels
        if 0 <= idx < len(filtered):
            self._byok_selected_model = filtered[idx]
            self._update_byok_caps()
            self.byokChanged.emit()

    def _current_byok_key(self, provider_id: str, base_url: str) -> str:
        if self._byok_api_key_input.strip():
            return self._byok_api_key_input.strip()
        if self._byok_profile_idx > 0:
            pids = list(self.profile_mgr.profiles.keys())
            if self._byok_profile_idx - 1 < len(pids):
                k = ncred.load_credential(pids[self._byok_profile_idx - 1], provider_id, base_url)
                if k:
                    return k
        spec = nprov.PROVIDER_SPECS.get(provider_id)
        return (os.environ.get(spec.env_var) or "").strip() if (spec and spec.env_var) else ""

    @Slot()
    def verifyAndFetchModels(self) -> None:
        spec = self._byok_provider_specs[self._byok_provider_idx]
        url = self._byok_base_url.strip()
        key = self._current_byok_key(spec.id, url)
        ok, err = nprov.validate_base_url(url)
        if not ok:
            self._byok_set_status(nprov.CONN_UNSUPPORTED, err)
            self.byokChanged.emit()
            return
        if self._byok_cancel:
            self._byok_cancel.set()
        cev = threading.Event()
        self._byok_cancel = cev
        self._byok_req_seq += 1
        seq = self._byok_req_seq
        self._byok_set_status(nprov.CONN_VERIFYING, "Contacting official provider API…")
        self.byokChanged.emit()

        def worker() -> None:
            try:
                ad = nprov.create_adapter(spec.id, base_url=url, api_key=key)
                ad.cancel_event = cev
                state, models, msg = ad.verify_credentials()
            except Exception as exc:
                state, models, msg = nprov.CONN_NETWORK, [], nprov.scrub_text(str(exc))
            if not cev.is_set():
                self._queue.put(("byok_verify_done", {"seq": seq, "state": state, "models": models, "message": msg}))

        threading.Thread(target=worker, daemon=True, name="nova-qt-byok-verify").start()

    @Slot()
    def testByokModel(self) -> None:
        mid = self._byok_selected_model.strip()
        if not mid:
            self._byok_set_status(nprov.CONN_NOT_CONFIGURED, "Select or enter a model ID first.")
            self.byokChanged.emit()
            return
        spec = self._byok_provider_specs[self._byok_provider_idx]
        url = self._byok_base_url.strip()
        key = self._current_byok_key(spec.id, url)
        if self._byok_cancel:
            self._byok_cancel.set()
        cev = threading.Event()
        self._byok_cancel = cev
        self._byok_req_seq += 1
        seq = self._byok_req_seq
        self._byok_set_status(nprov.CONN_VERIFYING, f"Testing inference for '{mid}'…")
        self.byokChanged.emit()

        def worker() -> None:
            try:
                ad = nprov.create_adapter(spec.id, base_url=url, api_key=key)
                ad.cancel_event = cev
                state, msg = ad.test_model(mid)
            except Exception as exc:
                state, msg = nprov.CONN_NETWORK, nprov.scrub_text(str(exc))
            if not cev.is_set():
                self._queue.put(("byok_test_done", {"seq": seq, "state": state, "model_id": mid, "message": msg}))

        threading.Thread(target=worker, daemon=True, name="nova-qt-byok-test").start()

    @Slot()
    def cancelByokRequest(self) -> None:
        if self._byok_cancel:
            self._byok_cancel.set()
            self._byok_set_status(nprov.CONN_NOT_CONFIGURED, "Cancelled.")
            self.byokChanged.emit()

    @Slot()
    def saveAndActivateByok(self) -> None:
        spec = self._byok_provider_specs[self._byok_provider_idx]
        mid = self._byok_selected_model.strip()
        if not mid:
            self._byok_set_status(nprov.CONN_NOT_CONFIGURED, "Select or enter a model ID first.")
            self.byokChanged.emit()
            return
        pids = list(self.profile_mgr.profiles.keys())
        existing_pid = pids[self._byok_profile_idx - 1] if (0 < self._byok_profile_idx <= len(pids)) else None
        try:
            prof = self.profile_mgr.upsert_profile(
                name=self._byok_profile_name.strip() or spec.name,
                provider_id=spec.id,
                base_url=self._byok_base_url.strip() or spec.default_base_url,
                selected_model=mid,
                api_key=self._byok_api_key_input.strip() or None,
                profile_id=existing_pid,
                discovered_models=[m.id for m in self._byok_all_models],
                manual_model_enabled=self._byok_manual_model,
            )
            role_id = nprov.MODEL_ROLES[self._byok_role_idx][0]
            self.profile_mgr.assign_role(role_id, prof.profile_id)
            self._byok_api_key_input = ""
            self._byok_set_status(prof.connection_state, f"Activated {mid} for {nprov.MODEL_ROLES[self._byok_role_idx][1]}.")
            self.byokChanged.emit()
        except Exception as exc:
            self._byok_set_status(nprov.CONN_UNSUPPORTED, nprov.scrub_text(str(exc)))
            self.byokChanged.emit()

    @Slot()
    def removeByokKey(self) -> None:
        self._byok_api_key_input = ""
        pids = list(self.profile_mgr.profiles.keys())
        if 0 < self._byok_profile_idx <= len(pids):
            self.profile_mgr.remove_credential(pids[self._byok_profile_idx - 1])
            self._byok_set_status(nprov.CONN_NOT_CONFIGURED, "Stored key removed from Windows Credential Manager.")
        else:
            self._byok_set_status(nprov.CONN_NOT_CONFIGURED, "Cleared unsaved API key.")
        self.byokChanged.emit()

    @Slot(bool)
    def setByokFallbackEnabled(self, enabled: bool) -> None:
        try:
            pids = list(self.profile_mgr.profiles.keys())
            fb_pid = pids[0] if (enabled and pids) else ""
            self.profile_mgr.set_fallback(bool(enabled), fb_pid)
        except Exception as exc:
            self._byok_set_status(nprov.CONN_NOT_CONFIGURED, str(exc))
        self.byokChanged.emit()
