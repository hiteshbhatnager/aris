"""Comprehensive Mocked Test Suite for NOVA Universal BYOK Providers & Credential Security.

Zero real API keys, zero network calls, zero mutation of Windows Credential Manager or user prefs.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import nova_credentials as ncred
import nova_providers as nprov
import nova_ai_router as nrouter


def assert_eq(name: str, actual, expected) -> None:
    if actual != expected:
        raise AssertionError(f"{name}: expected {expected!r}, got {actual!r}")
    print(f"PASS  {name}")


def assert_true(name: str, cond: bool, detail: str = "") -> None:
    if not cond:
        raise AssertionError(f"{name}: assertion failed {detail}")
    print(f"PASS  {name}")


def run_credential_tests() -> None:
    ncred.set_memory_backend_for_tests(True)
    try:
        # Store + strict provider/endpoint binding
        ok = ncred.store_credential("prof1", "sk-mock-secret-value-12345", "openai", "https://api.openai.com/v1")
        assert_eq("CRED_store", ok, True)
        assert_eq("CRED_load_match", ncred.load_credential("prof1", "openai", "https://api.openai.com/v1"), "sk-mock-secret-value-12345")
        assert_eq("CRED_reject_wrong_provider", ncred.load_credential("prof1", "anthropic", "https://api.openai.com/v1"), None)
        assert_eq("CRED_reject_wrong_endpoint", ncred.load_credential("prof1", "openai", "https://evil.example.com/v1"), None)
        assert_eq("CRED_has", ncred.has_credential("prof1"), True)
        assert_eq("CRED_delete", ncred.delete_credential("prof1"), True)
        assert_eq("CRED_has_after_del", ncred.has_credential("prof1"), False)
        masked = ncred.mask_secret("sk-mock-secret-value-12345")
        assert_true("CRED_mask_hides_secret", "mock-secret" not in masked and "•" in masked)
    finally:
        ncred.set_memory_backend_for_tests(False)

    # Real Windows DPAPI roundtrip (no persistent state touched)
    if os.name == "nt":
        ct = ncred.dpapi_protect(b"nova-dpapi-roundtrip-test")
        assert_true("DPAPI_encrypted", ct != b"nova-dpapi-roundtrip-test" and len(ct) > 16)
        assert_eq("DPAPI_roundtrip", ncred.dpapi_unprotect(ct), b"nova-dpapi-roundtrip-test")


def run_url_and_redirect_security_tests() -> None:
    assert_eq("URL_https_ok", nprov.validate_base_url("https://api.openai.com/v1")[0], True)
    assert_eq("URL_http_remote_blocked", nprov.validate_base_url("http://api.openai.com/v1")[0], False)
    assert_eq("URL_http_localhost_ok", nprov.validate_base_url("http://localhost:11434")[0], True)
    assert_eq("URL_http_127_ok", nprov.validate_base_url("http://127.0.0.1:1234/v1")[0], True)
    assert_eq("URL_userinfo_blocked", nprov.validate_base_url("https://user:pass@api.openai.com/v1")[0], False)

    # Cross-origin redirect must strip auth headers
    handler = nprov._NoAuthCrossOriginRedirect()
    req = urllib.request.Request(
        "https://api.example.com/v1/models",
        headers={"Authorization": "Bearer secret", "x-api-key": "k1", "x-goog-api-key": "k2", "Accept": "application/json"},
    )
    redirected = handler.redirect_request(req, None, 302, "Found", Message(), "https://other-host.example.net/models")
    hdr_keys = {k.lower() for k in redirected.headers.keys()} | {k.lower() for k in redirected.unredirected_hdrs.keys()}
    assert_true("REDIRECT_strips_all_auth", not (hdr_keys & {"authorization", "x-api-key", "x-goog-api-key"}), f"leaked={hdr_keys}")


def run_discovery_pagination_and_adapter_tests() -> None:
    # 1) Gemini pageToken pagination + x-goog-api-key header
    gem_pages = [
        {"models": [{"name": "models/gemini-alpha", "displayName": "Gemini Alpha", "supportedGenerationMethods": ["generateContent", "streamGenerateContent"], "inputTokenLimit": 1000000}], "nextPageToken": "p2"},
        {"models": [{"name": "models/gemini-beta", "displayName": "Gemini Beta", "supportedGenerationMethods": ["generateContent"]}]},
    ]
    gem_calls: list[tuple[str, dict]] = []

    def _fake_gem(url, method="GET", headers=None, payload=None, **_kw):
        gem_calls.append((url, headers or {}))
        return gem_pages[0] if "pageToken" not in url else gem_pages[1]

    with patch.object(nprov, "http_json_request", side_effect=_fake_gem):
        ad = nprov.create_adapter("gemini", api_key="mock-goog-key")
        state, models, _ = ad.verify_credentials()
        assert_eq("GEMINI_state_discovered", state, nprov.CONN_DISCOVERED)
        assert_eq("GEMINI_pagination_count", [m.id for m in models], ["gemini-alpha", "gemini-beta"])
        assert_eq("GEMINI_header_auth", gem_calls[0][1].get("x-goog-api-key"), "mock-goog-key")
        assert_eq("GEMINI_ctx_meta", models[0].capabilities.context_window, 1000000)
        assert_eq("GEMINI_unknown_tools_honest", models[0].capabilities.tools, None)
        assert_eq("GEMINI_unverified_flag", models[0].access_verified, False)

    # 2) Anthropic after_id pagination + x-api-key + anthropic-version
    anth_pages = [
        {"data": [{"id": "claude-a", "display_name": "Claude A"}], "has_more": True, "last_id": "claude-a"},
        {"data": [{"id": "claude-b", "display_name": "Claude B"}], "has_more": False},
    ]
    anth_calls: list[tuple[str, dict]] = []

    def _fake_anth(url, method="GET", headers=None, payload=None, **_kw):
        anth_calls.append((url, headers or {}))
        return anth_pages[0] if "after_id" not in url else anth_pages[1]

    with patch.object(nprov, "http_json_request", side_effect=_fake_anth):
        ad = nprov.create_adapter("anthropic", api_key="mock-anth-key")
        state, models, _ = ad.verify_credentials()
        assert_eq("ANTH_state_discovered", state, nprov.CONN_DISCOVERED)
        assert_eq("ANTH_pagination_count", [m.id for m in models], ["claude-a", "claude-b"])
        assert_eq("ANTH_x_api_key", anth_calls[0][1].get("x-api-key"), "mock-anth-key")
        assert_eq("ANTH_version_hdr", anth_calls[0][1].get("anthropic-version"), "2023-06-01")

    # 3) OpenRouter rich capability metadata
    with patch.object(nprov, "http_json_request", return_value={
        "data": [{
            "id": "or/model-1", "name": "OR Model 1", "context_length": 128000,
            "supported_parameters": ["tools", "response_format"],
            "architecture": {"modality": "text+image->text"},
        }]
    }):
        ad = nprov.create_adapter("openrouter", api_key="mock-or-key")
        state, models, _ = ad.verify_credentials()
        assert_eq("OR_state", state, nprov.CONN_DISCOVERED)
        c = models[0].capabilities
        assert_eq("OR_tools_yes", c.tools, True)
        assert_eq("OR_vision_yes", c.vision, True)
        assert_eq("OR_audio_no", c.audio_in, False)
        assert_eq("OR_ctx", c.context_window, 128000)

    # 4) Ollama local discovery (no API key required)
    with patch.object(nprov, "http_json_request", return_value={"models": [{"name": "llama3:8b"}]}):
        ad = nprov.create_adapter("ollama")
        state, models, _ = ad.verify_credentials()
        assert_eq("OLLAMA_no_key_discovered", state, nprov.CONN_DISCOVERED)
        assert_eq("OLLAMA_model", models[0].id, "llama3:8b")

    # 5) Perplexity lacks public /models listing API and is hidden from supported UI
    ad_pplx = nprov.create_adapter("perplexity", api_key="mock-pplx")
    state, models, msg = ad_pplx.verify_credentials()
    assert_eq("PPLX_unsupported_listing", state, nprov.CONN_UNSUPPORTED)
    assert_eq("PPLX_no_fabricated_models", models, [])
    assert_true("PPLX_explains_unsupported", "model-listing api" in msg.lower())

    # 5b) Supported UI list exposes strictly audited API-key-only providers (hides local/custom/experimental)
    assert_eq(
        "UI_supported_providers",
        nprov.SUPPORTED_PROVIDER_IDS,
        ("gemini", "openai", "anthropic", "deepseek", "groq", "xai", "mistral", "openrouter"),
    )
    for hidden_pid in ("ollama", "lmstudio", "custom", "perplexity", "together", "fireworks", "cerebras", "huggingface", "nvidia"):
        assert_true(f"UI_hidden_{hidden_pid}", hidden_pid not in nprov.SUPPORTED_PROVIDER_SPECS)

    # 5c) Incompatible model filter removes embedding/tts/image/live/transcription/moderation/non-tool models
    raw_mix = [
        nprov.ModelInfo("gemini-3.1-flash-lite", "3.1 Flash Lite", nprov.ModelCapabilities(text=True, context_window=1048576)),
        nprov.ModelInfo("gemini-embedding-001", "Embed", nprov.ModelCapabilities(text=False)),
        nprov.ModelInfo("gemini-2.5-flash-preview-tts", "TTS", nprov.ModelCapabilities(text=True)),
        nprov.ModelInfo("gemini-2.5-flash-image", "Image", nprov.ModelCapabilities(text=True)),
        nprov.ModelInfo("gemini-3.5-transcribe", "Transcribe", nprov.ModelCapabilities(text=True)),
        nprov.ModelInfo("gemini-2.5-flash-native-audio-latest", "Live", nprov.ModelCapabilities(text=False)),
        nprov.ModelInfo("lyria-3-clip-preview", "Lyria", nprov.ModelCapabilities(text=True)),
        nprov.ModelInfo("gemma-4-31b-it", "Gemma", nprov.ModelCapabilities(text=True)),
        nprov.ModelInfo("reasoning-text-only-no-vision", "Reasoning", nprov.ModelCapabilities(text=True, tools=True, vision=False, audio_in=False)),
    ]
    compat, skipped = nprov.filter_compatible_models("gemini", raw_mix)
    assert_eq("FILTER_keeps_tool_capable", [m.id for m in compat], ["gemini-3.1-flash-lite", "reasoning-text-only-no-vision"])
    assert_eq("FILTER_removes_incompatible_count", len(skipped), 7)

    # 5d) All discovered models filtered -> explicit CONN_NO_COMPATIBLE (never "Unsupported API")
    with patch.object(nprov, "http_json_request", return_value={"models": [{"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]}]}):
        state, compat_m, _ = nprov.create_adapter("gemini", api_key="mock-goog-key").verify_credentials()
        assert_eq("ALL_FILTERED_no_compatible", (state, compat_m), (nprov.CONN_NO_COMPATIBLE, []))

    # 6) Empty catalog returns CONN_ACCEPTED (no fabricated models)
    with patch.object(nprov, "http_json_request", return_value={"data": []}):
        ad = nprov.create_adapter("openai", api_key="mock-oai")
        state, models, _ = ad.verify_credentials()
        assert_eq("EMPTY_catalog_accepted", state, nprov.CONN_ACCEPTED)
        assert_eq("EMPTY_catalog_no_models", models, [])

    # 7) Honest error classification (Gemini HTTP 400 API_KEY_INVALID, 401/402/403/429/503, incompatible model)
    assert_eq("ERR_400_API_KEY_INVALID", nprov.classify_http_error(400, '{"error":{"message":"API key not valid."}}').state, nprov.CONN_INVALID_KEY)
    assert_eq("ERR_401", nprov.classify_http_error(401).state, nprov.CONN_INVALID_KEY)
    assert_eq("ERR_402", nprov.classify_http_error(402).state, nprov.CONN_BILLING)
    assert_eq("ERR_403", nprov.classify_http_error(403).state, nprov.CONN_FORBIDDEN)
    assert_eq("ERR_429", nprov.classify_http_error(429).state, nprov.CONN_QUOTA)
    assert_eq("ERR_429_BILLING", nprov.classify_http_error(429, "You exceeded your current quota, please check your plan and billing details.").state, nprov.CONN_BILLING)
    assert_eq("ERR_400_NO_TOOLS", nprov.classify_http_error(400, "Function calling is not enabled for this model").state, nprov.CONN_INCOMPATIBLE_MODEL)
    assert_eq("ERR_503", nprov.classify_http_error(503).state, nprov.CONN_UNAVAILABLE)
    assert_true("SCRUB_bearer", "secret" not in nprov.scrub_text("Authorization: Bearer secret1234567890"))

    # 7b) Simulated tool-call validation rejects plain-text replies, accepts real nova_probe_echo tool call
    with patch.object(nprov, "http_json_request", return_value={"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}):
        st_txt, _ = nprov.create_adapter("gemini", api_key="k").test_model("text-only-model")
        assert_eq("TOOL_PROBE_rejects_text_only", st_txt, nprov.CONN_INCOMPATIBLE_MODEL)
    with patch.object(nprov, "http_json_request", return_value={"candidates": [{"content": {"parts": [{"functionCall": {"name": "nova_probe_echo", "args": {"status": "ok"}}}]}}]}):
        st_ok, _ = nprov.create_adapter("gemini", api_key="k").test_model("tool-model")
        assert_eq("TOOL_PROBE_accepts_tool_call", st_ok, nprov.CONN_VERIFIED)

    # 8) Normalized tool calling across all 3 protocols + multi-turn execute_tool_loop
    with patch.object(nprov, "http_json_request", return_value={"candidates": [{"content": {"parts": [{"functionCall": {"name": "focus_tab", "args": {"target": "youtube"}}}]}}]}):
        res = nprov.create_adapter("gemini", api_key="k").generate_tool_calls("m", "go", [{"name": "focus_tab", "description": "d", "parameters": {}}])
        assert_eq("TOOL_GEMINI_norm", (res["mode"], res["tool"], res["args"]), ("tool", "focus_tab", {"target": "youtube"}))
    loop_turns = [
        {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": "system_info", "args": {"action": "battery"}}}]}}]},
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "Battery is at 90% and charging."}]}}]},
    ]
    seen_payloads: list[dict] = []

    def _fake_loop(url, method="POST", headers=None, payload=None, **_kw):
        seen_payloads.append(payload or {})
        return loop_turns[len(seen_payloads) - 1]

    with patch.object(nprov, "http_json_request", side_effect=_fake_loop):
        ad_g = nprov.create_adapter("gemini", api_key="k")
        out = ad_g.execute_tool_loop(
            "gemini-3.1-flash-lite",
            "Check battery",
            system="sys",
            tools=[{"name": "system_info", "description": "info", "parameters": {}}],
            tool_executor=lambda n, a: (True, "Battery: 90% AC"),
        )
        assert_eq("LOOP_GEMINI_done", out["mode"], "done")
        assert_true("LOOP_GEMINI_reply", "90%" in out["reply"])
        assert_eq("LOOP_GEMINI_step_count", len(out["steps"]), 1)
        assert_true("LOOP_GEMINI_sent_functionResponse", "functionResponse" in json.dumps(seen_payloads[1]))

    with patch.object(nprov, "http_json_request", return_value={"content": [{"type": "tool_use", "name": "focus_tab", "input": {"target": "youtube"}}]}):
        res = nprov.create_adapter("anthropic", api_key="k").generate_tool_calls("m", "go", [{"name": "focus_tab", "description": "d", "parameters": {}}])
        assert_eq("TOOL_ANTH_norm", (res["mode"], res["tool"], res["args"]), ("tool", "focus_tab", {"target": "youtube"}))
    with patch.object(nprov, "http_json_request", return_value={"choices": [{"message": {"tool_calls": [{"function": {"name": "focus_tab", "arguments": "{\"target\":\"youtube\"}"}}]}}]}):
        res = nprov.create_adapter("openai", api_key="k").generate_tool_calls("m", "go", [{"name": "focus_tab", "description": "d", "parameters": {}}])
        assert_eq("TOOL_OAI_norm", (res["mode"], res["tool"], res["args"]), ("tool", "focus_tab", {"target": "youtube"}))


def run_profiles_roles_and_fallback_tests() -> None:
    ncred.set_memory_backend_for_tests(True)
    try:
        with tempfile.TemporaryDirectory() as td:
            mgr = nprov.ProfileManager(Path(td) / "nova_profiles.json")
            p1 = mgr.upsert_profile("Primary Gem", "gemini", "", selected_model="gemini-x", api_key="AIzaSyNEVER_IN_JSON_1234567890", connection_state=nprov.CONN_DISCOVERED)
            p2 = mgr.upsert_profile("Fallback OpenAI", "openai", "", selected_model="gpt-x", api_key="sk-NEVER_IN_JSON_1234567890", connection_state=nprov.CONN_DISCOVERED)
            mgr.assign_role("intelligence", p1.profile_id)
            mgr.assign_role("stt", p1.profile_id)

            # Verify zero plaintext keys written to disk!
            disk_text = (Path(td) / "nova_profiles.json").read_text(encoding="utf-8")
            assert_true("PROFILES_no_plaintext_gem", "NEVER_IN_JSON" not in disk_text)
            assert_true("PROFILES_no_plaintext_oai", "sk-NEVER" not in disk_text)

            # Fallback is OFF by default -> primary 503 raises without calling fallback!
            assert_eq("FALLBACK_off_by_default", mgr.fallback_enabled, False)
            calls: list[str] = []

            def _mock_gen(self, model_id, prompt, system="", max_tokens=256):
                calls.append(self.spec.id)
                if self.spec.id == "gemini":
                    raise nprov.ProviderError(nprov.CONN_UNAVAILABLE, "HTTP 503", 503)
                return "FALLBACK_OK"

            with patch.object(nprov.GeminiNativeAdapter, "generate_response", _mock_gen), patch.object(nprov.OpenAICompatibleAdapter, "generate_response", _mock_gen):
                raised = False
                try:
                    mgr.generate_with_optional_fallback("intelligence", "hello")
                except nprov.ProviderError as exc:
                    raised = (exc.state == nprov.CONN_UNAVAILABLE)
                assert_eq("FALLBACK_disabled_raises_503", raised, True)
                assert_eq("FALLBACK_disabled_no_second_call", calls, ["gemini"])

                # Enable fallback explicitly -> succeeds on approved fallback provider!
                calls.clear()
                mgr.set_fallback(True, p2.profile_id)
                out, used_pid = mgr.generate_with_optional_fallback("intelligence", "hello")
                assert_eq("FALLBACK_enabled_returns_ok", out, "FALLBACK_OK")
                assert_eq("FALLBACK_enabled_used_profile", used_pid, p2.profile_id)
                assert_eq("FALLBACK_enabled_call_order", calls, ["gemini", "openai"])

            # Active execution gate refuses unvalidated profiles and hidden local/unverified providers
            gate_mgr = nprov.ProfileManager(Path(td) / "gate_profiles.json")
            gate_p = gate_mgr.upsert_profile("Gem", "gemini", "", selected_model="gemini-3.1-flash-lite", api_key="AIzaSyNEVER_IN_JSON_1234567890", connection_state=nprov.CONN_DISCOVERED)
            gate_mgr.assign_role("intelligence", gate_p.profile_id)
            refused_unval = False
            try:
                gate_mgr.execute_with_active_profile("hi", "sys", [], lambda n, a: (True, "ok"))
            except nprov.ProviderError as exc:
                refused_unval = (exc.state == nprov.CONN_INCOMPATIBLE_MODEL)
            assert_eq("GATE_rejects_unvalidated_model", refused_unval, True)

            gate_mgr.upsert_profile("Gem", "gemini", "", selected_model="gemini-3.1-flash-lite", profile_id=gate_p.profile_id, connection_state=nprov.CONN_VERIFIED)
            with patch.object(nprov.GeminiNativeAdapter, "execute_tool_loop", return_value={"mode": "done", "reply": "LOOP_PASS", "steps": []}):
                loop_res = gate_mgr.execute_with_active_profile("hi", "sys", [], lambda n, a: (True, "ok"))
                assert_eq("GATE_executes_verified_model", loop_res["reply"], "LOOP_PASS")

            # Delete profile removes credential too
            mgr.delete_profile(p2.profile_id)
            assert_eq("PROFILE_delete_clears_fallback", mgr.fallback_enabled, False)
            assert_eq("PROFILE_delete_clears_cred", ncred.has_credential(p2.profile_id), False)
    finally:
        ncred.set_memory_backend_for_tests(False)


def run_automatic_detection_and_multi_protocol_loops() -> None:
    # 1) Key-format detection (zero network requests!)
    assert_eq("DET_gemini", nrouter.detect_provider_from_key("AIzaSyDummyKeyValueForUnitTest123456").provider_id, "gemini")
    assert_eq("DET_gemini_aq", nrouter.detect_provider_from_key("AQ.Ab8R_DummyKeyValueForUnitTest1234567890").provider_id, "gemini")
    assert_eq("DET_anthropic", nrouter.detect_provider_from_key("sk-ant-api03-dummyvalue1234567890").provider_id, "anthropic")
    assert_eq("DET_openrouter", nrouter.detect_provider_from_key("sk-or-v1-dummyvalue123456789012345").provider_id, "openrouter")
    assert_eq("DET_groq", nrouter.detect_provider_from_key("gsk_dummyvalueforunittest1234567890").provider_id, "groq")
    assert_eq("DET_xai", nrouter.detect_provider_from_key("xai-dummyvalueforunittest1234567890").provider_id, "xai")
    assert_eq("DET_openai_proj", nrouter.detect_provider_from_key("sk-proj-dummyvalueforunittest123456").provider_id, "openai")

    det_ambig = nrouter.detect_provider_from_key("sk-1234567890abcdef1234567890abcdef")
    assert_eq("DET_ambiguous_sk", det_ambig.status, "ambiguous")
    assert_true("DET_ambiguous_cands", "openai" in det_ambig.candidates and "deepseek" in det_ambig.candidates)

    det_bare = nrouter.detect_provider_from_key("abcdef1234567890abcdef1234567890")
    assert_eq("DET_ambiguous_bare", det_bare.status, "ambiguous")
    assert_eq("DET_invalid_short", nrouter.detect_provider_from_key("abc").status, "invalid")
    assert_eq("DET_invalid_space", nrouter.detect_provider_from_key("AIzaSyBad Space 123456789012345678").status, "invalid")
    assert_eq("CONF_mismatch_blocked", nrouter.validate_confirmed_provider("AIzaSyDummyKeyValueForUnitTest123456", "openai")[0], False)

    # Ambiguous key MUST NOT touch network during connect_api_key_automatically!
    ncred.set_memory_backend_for_tests(True)
    try:
        with tempfile.TemporaryDirectory() as td:
            mgr = nprov.ProfileManager(Path(td) / "ambig_profiles.json")
            with patch.object(nprov, "http_json_request", side_effect=AssertionError("Must NOT probe network for ambiguous key!")):
                res = nrouter.connect_api_key_automatically("sk-1234567890abcdef1234567890abcdef", mgr)
                assert_eq("AUTO_ambig_needs_confirm_no_http", res.status, "needs_provider_confirm")
    finally:
        ncred.set_memory_backend_for_tests(False)

    # 2) Anthropic multi-turn execute_tool_loop
    anth_turns = [
        {"content": [{"type": "tool_use", "id": "tu_1", "name": "system_info", "input": {"action": "battery"}}], "usage": {"input_tokens": 12, "output_tokens": 8}},
        {"content": [{"type": "text", "text": "Battery is at 88%."}], "usage": {"input_tokens": 20, "output_tokens": 6}},
    ]
    anth_seen: list[dict] = []

    def _fake_anth_loop(url, method="POST", headers=None, payload=None, **_kw):
        anth_seen.append(payload or {})
        return anth_turns[len(anth_seen) - 1]

    with patch.object(nprov, "http_json_request", side_effect=_fake_anth_loop):
        out_a = nprov.create_adapter("anthropic", api_key="k").execute_tool_loop(
            "claude-3-5-haiku",
            "Battery?",
            system="sys",
            tools=[{"name": "system_info", "description": "info", "parameters": {}}],
            tool_executor=lambda n, a: (True, "88%"),
        )
        assert_eq("LOOP_ANTH_done", (out_a["mode"], len(out_a["steps"])), ("done", 1))
        assert_true("LOOP_ANTH_sent_tool_result", "tool_result" in json.dumps(anth_seen[1]))

    # 3) OpenAI-compatible multi-turn execute_tool_loop + safety_check gate
    oai_turns = [
        {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "function": {"name": "open_app", "arguments": "{\"target\":\"notepad\"}"}}]}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
        {"choices": [{"message": {"role": "assistant", "content": "Opened Notepad."}}], "usage": {"prompt_tokens": 18, "completion_tokens": 4}},
    ]
    oai_seen: list[dict] = []

    def _fake_oai_loop(url, method="POST", headers=None, payload=None, **_kw):
        oai_seen.append(payload or {})
        return oai_turns[len(oai_seen) - 1]

    with patch.object(nprov, "http_json_request", side_effect=_fake_oai_loop):
        out_o = nprov.create_adapter("openai", api_key="k").execute_tool_loop(
            "gpt-4o-mini",
            "Open Notepad",
            system="sys",
            tools=[{"name": "open_app", "description": "open", "parameters": {}}],
            tool_executor=lambda n, a: (True, "Opened"),
        )
        assert_eq("LOOP_OAI_done", (out_o["mode"], len(out_o["steps"])), ("done", 1))
        assert_true("LOOP_OAI_sent_tool_role", '"role": "tool"' in json.dumps(oai_seen[1]))

    with patch.object(nprov, "http_json_request", return_value=oai_turns[0]):
        out_app = nprov.create_adapter("openai", api_key="k").execute_tool_loop(
            "gpt-4o-mini",
            "Delete all",
            system="sys",
            tools=[{"name": "open_app", "description": "open", "parameters": {}}],
            tool_executor=lambda n, a: (True, "Should not run"),
            safety_check=lambda n, a: "Confirm sensitive action.",
        )
        assert_eq("LOOP_OAI_safety_blocks_before_exec", (out_app["mode"], len(out_app["steps"])), ("approval", 0))


def run_quota_routing_and_controller_tests() -> None:
    ncred.set_memory_backend_for_tests(True)
    try:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            qm = nrouter.QuotaAndUsageManager(td_p / "nova_usage.json")

            # Honest summary when provider exposes NO quota headers vs when headers ARE present
            qm.record_outcome(
                "p1", "gemini", "gemini-3.1-flash-lite",
                ok=True, usage={"promptTokenCount": 40, "candidatesTokenCount": 12}, latency_ms=320.0,
            )
            s_no_hdr = qm.format_usage_summary("p1", "gemini-3.1-flash-lite")
            assert_true("QUOTA_no_fabricated_credits", "not exposed by provider" in s_no_hdr.lower())
            assert_true("QUOTA_local_estimate_labeled", "local estimate: 1 reqs" in s_no_hdr.lower())

            qm.record_outcome(
                "p_groq", "groq", "llama-3.3-70b-versatile",
                ok=True,
                headers={"x-ratelimit-limit-requests": "30", "x-ratelimit-remaining-requests": "28", "x-ratelimit-reset-requests": "4s"},
                usage={"prompt_tokens": 50, "completion_tokens": 10}, latency_ms=180.0,
            )
            s_hdr = qm.format_usage_summary("p_groq", "llama-3.3-70b-versatile")
            assert_true("QUOTA_official_headers_shown", "28/30" in s_hdr)

            # 429 cooldown enforcement
            qm.record_outcome("p1", "gemini", "gemini-3.1-flash-lite", ok=False, error_state=nprov.CONN_QUOTA, status_code=429, retry_after_s=25.0, now_ts=1000.0)
            cool, rem = qm.is_cooling_down("p1", "gemini-3.1-flash-lite", now_ts=1010.0)
            assert_eq("QUOTA_cooldown_active", cool, True)
            assert_true("QUOTA_cooldown_remaining", 14.0 <= rem <= 16.0)
            qm.record_outcome("p1", "gemini", "gemini-3.1-flash-lite", ok=True, now_ts=1030.0)

            # Free-first gate blocks paid-only key until user authorizes
            mgr = nprov.ProfileManager(td_p / "profiles.json")
            with patch.object(nprov, "http_json_request", return_value={"data": [{"id": "gpt-4o-mini"}]}):
                res_paid = nrouter.connect_api_key_automatically("sk-proj-dummyvalueforunittest123456", mgr, qm)
                assert_eq("FREE_FIRST_blocks_paid_without_consent", res_paid.status, "needs_paid_consent")

            # After authorization -> probes tool calling and activates!
            oai_seq = [
                {"data": [{"id": "gpt-4o-mini"}]},
                {"choices": [{"message": {"tool_calls": [{"id": "c1", "function": {"name": "nova_probe_echo", "arguments": "{\"status\":\"ok\"}"}}]}}]},
            ]
            with patch.object(nprov, "http_json_request", side_effect=oai_seq):
                res_ok = nrouter.connect_api_key_automatically(
                    "sk-proj-dummyvalueforunittest123456", mgr, qm, allow_paid_models=True,
                )
                assert_eq("FREE_FIRST_allows_paid_after_consent", res_ok.status, "connected")

            # OpenRouter free-pricing model auto-connects WITHOUT paid consent
            mgr_free = nprov.ProfileManager(td_p / "free_profiles.json")
            or_seq = [
                {"data": [
                    {"id": "openai/gpt-4o", "pricing": {"prompt": "0.005", "completion": "0.015"}, "supported_parameters": ["tools"]},
                    {"id": "meta-llama/llama-3.3-70b:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"], "architecture": {"modality": "text->text"}},
                ]},
                {"choices": [{"message": {"tool_calls": [{"id": "c1", "function": {"name": "nova_probe_echo", "arguments": "{\"status\":\"ok\"}"}}]}}]},
            ]
            with patch.object(nprov, "http_json_request", side_effect=or_seq):
                res_or = nrouter.connect_api_key_automatically("sk-or-v1-dummyvalue123456789012345", mgr_free, qm)
                assert_eq("OR_autoconnect_picks_free", (res_or.status, res_or.selected_model), ("connected", "meta-llama/llama-3.3-70b:free"))
                assert_eq("OR_free_first_policy_kept", mgr_free.allow_paid_models, False)

            # Task-based routing: Groq Whisper for STT + Gemini Flash for Vision
            groq_seq = [
                {"data": [{"id": "llama-3.3-70b-versatile"}, {"id": "whisper-large-v3-turbo"}]},
                {"choices": [{"message": {"tool_calls": [{"id": "c1", "function": {"name": "nova_probe_echo", "arguments": "{\"status\":\"ok\"}"}}]}}]},
            ]
            with patch.object(nprov, "http_json_request", side_effect=groq_seq):
                res_g = nrouter.connect_api_key_automatically("gsk_dummyvalueforunittest1234567890", mgr_free, qm, force_new_profile=True)
                assert_eq("GROQ_connected_free", res_g.status, "connected")

            router = nrouter.IntelligentModelRouter()
            usable = mgr_free.get_usable_profiles(require_verified=True)
            stt_pick = router.select_best(nrouter.TASK_STT, usable, mgr_free.resolve_key, quota_mgr=qm, allow_paid_models=False)
            assert_true("ROUTER_stt_picks_whisper", stt_pick is not None and "whisper" in stt_pick.model_id)

            # Multi-key automatic switch on 429 BEFORE side effects, vs NO replay AFTER side effects
            mgr_multi = nprov.ProfileManager(td_p / "multi_profiles.json")
            p_gem = mgr_multi.upsert_profile(
                "Gemini", "gemini", "", selected_model="gemini-3.1-flash-lite",
                api_key="AIzaSyDummyKeyOneForTest1234567890", profile_id="gem_a",
                discovered_models=["gemini-3.1-flash-lite"], connection_state=nprov.CONN_VERIFIED,
                model_caps={"gemini-3.1-flash-lite": {"text": True, "tools": True, "cost_tier": "free_tier"}},
            )
            p_groq = mgr_multi.upsert_profile(
                "Groq", "groq", "", selected_model="llama-3.3-70b-versatile",
                api_key="gsk_dummyvalueforunittesttwo1234567", profile_id="groq_b",
                discovered_models=["llama-3.3-70b-versatile"], connection_state=nprov.CONN_VERIFIED,
                model_caps={"llama-3.3-70b-versatile": {"text": True, "tools": True, "cost_tier": "free_tier"}},
            )
            call_seq: list[str] = []

            def _gem_429(url, method="POST", headers=None, payload=None, **_kw):
                call_seq.append(url)
                if "googleapis" in url:
                    raise nprov.ProviderError(nprov.CONN_QUOTA, "429", 429, retry_after_s=10.0)
                return {"choices": [{"message": {"content": "Switched cleanly to Groq."}}]}

            with patch.object(nprov, "http_json_request", side_effect=_gem_429):
                r_sw = nrouter.execute_task_with_router(
                    nrouter.TASK_CONVERSATION, "hello", "sys", [], lambda n, a: (True, "ok"), mgr_multi, qm,
                )
                assert_eq("MULTI_KEY_switches_on_429", (r_sw["routed_provider"], len(call_seq)), ("groq", 2))

            # Side-effect protection: once a local tool executes, subsequent HTTP failure MUST NOT switch & replay!
            side_count = 0

            def _gem_mid_fail(url, method="POST", headers=None, payload=None, **_kw):
                if payload and any("functionResponse" in json.dumps(c) for c in payload.get("contents", [])):
                    raise nprov.ProviderError(nprov.CONN_UNAVAILABLE, "503 after tool", 503)
                return {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": "scroll", "args": {"direction": "down"}}}]}}]}

            def _count_tool(n, a):
                nonlocal side_count
                side_count += 1
                return True, "scrolled"

            # Clear gem_a cooldown first
            qm.record_outcome("gem_a", "gemini", "gemini-3.1-flash-lite", ok=True)
            with patch.object(nprov, "http_json_request", side_effect=_gem_mid_fail):
                mid_raised = False
                try:
                    nrouter.execute_task_with_router(nrouter.TASK_AUTOMATION, "scroll down", "sys", [], _count_tool, mgr_multi, qm)
                except nprov.ProviderError:
                    mid_raised = True
                assert_eq("MID_ACTION_no_replay", (mid_raised, side_count), (True, 1))

            # Legacy profile migration removes TTS from intelligence slot & preserves key
            mgr_mig = nprov.ProfileManager(td_p / "mig.json")
            mgr_mig.upsert_profile(
                "Gem", "gemini", "", selected_model="gemini-2.5-flash-preview-tts",
                api_key="AIzaSyDummyKeyOneForTest1234567890", profile_id="gemini_c04c3a61",
                discovered_models=["gemini-3.1-flash-lite", "gemini-2.5-flash-preview-tts"],
                connection_state=nprov.CONN_NOT_CONFIGURED,
            )
            changed = mgr_mig.migrate_legacy_profiles()
            assert_eq("MIGRATE_clears_tts", (changed, mgr_mig.profiles["gemini_c04c3a61"].selected_model), (True, "gemini-3.1-flash-lite"))
            assert_true("MIGRATE_keeps_cred", ncred.has_credential("gemini_c04c3a61"))

            # Qt NovaController + simplified QML page check (isolated runtime dir, zero real audio/network)
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
            from PySide6.QtWidgets import QApplication
            import nova_backend as nb
            import ui.controller as nctrl

            orig_prefs, orig_runs, orig_prof, orig_use = nb.save_prefs, nb.RUNS_DIR, nprov.PROFILES_PATH, nrouter.USAGE_PATH
            orig_mics, orig_mute = nb.list_wavein_devices, nb.get_muted_mic_prefixes
            app_qt = QApplication.instance() or QApplication([])
            try:
                nb.save_prefs = lambda _p: None
                nb.RUNS_DIR = td_p / "runs"
                nprov.PROFILES_PATH = td_p / "qt_profiles.json"
                nrouter.USAGE_PATH = td_p / "qt_usage.json"
                nb.list_wavein_devices = lambda: [(0, "Mock Mic")]
                nb.get_muted_mic_prefixes = lambda: set()

                ctrl = nctrl.NovaController()
                # Ambiguous sk- sets confirmation prompt with zero network calls!
                ctrl.byokApiKeyInput = "sk-1234567890abcdef1234567890abcdef"
                with patch.object(nprov, "http_json_request", side_effect=AssertionError("Must not call HTTP!")):
                    ctrl.connectAutomatically()
                assert_eq("QT_ambig_confirm_shown", ctrl.byokNeedsProviderConfirm, True)
                assert_true("QT_ambig_cands_populated", len(ctrl.byokConfirmCandidateNames) >= 2)

                # QML AIModelsPage & FloatingWindow & SubtitleWindow checks
                qml_txt = (Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "pages" / "AIModelsPage.qml").read_text(encoding="utf-8")
                flt_txt = (Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "FloatingWindow.qml").read_text(encoding="utf-8")
                sub_txt = (Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "SubtitleWindow.qml").read_text(encoding="utf-8")
                assert_true("QML_has_connect_auto", "Connect Automatically" in qml_txt)
                assert_true("QML_has_add_another", "Add Another API Key" in qml_txt)
                assert_true("QML_has_remove_key", "Remove Connected Key" in qml_txt)
                assert_true("QML_no_manual_provider_combo", "Supported Provider" not in qml_txt)
                assert_eq("FLT_exact_dims", "width: isActive ? 140 : 48" in flt_txt and "height: isActive ? 44 : 48" in flt_txt, True)
                assert_true("FLT_no_logo_or_title", "nova_mark" not in flt_txt and "NOVA" not in flt_txt.replace('title: "NOVA Floating"', ""))
                main_qml_txt = (Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "Main.qml").read_text(encoding="utf-8")
                assert_true("MAIN_no_child_floating", "FloatingWindow {" not in main_qml_txt and "NovaCursorWindow {" not in main_qml_txt)

                # Win32 visibility & under-widget SubtitleWindow regression:
                # minimizing/hiding main window MUST keep independent FloatingWindow & SubtitleWindow visible!
                import ctypes
                from PySide6.QtCore import QTimer, QUrl
                from PySide6.QtQml import QQmlApplicationEngine
                from PySide6.QtWidgets import QApplication
                qapp = QApplication.instance() or QApplication([])
                qeng = QQmlApplicationEngine()
                qeng.setInitialProperties({"ctrl": ctrl})
                qeng.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "Main.qml")))
                qeng.setInitialProperties({"ctrl": ctrl})
                qeng.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "FloatingWindow.qml")))
                qeng.setInitialProperties({"ctrl": ctrl})
                qeng.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "SubtitleWindow.qml")))
                top_map = {w.title(): w for w in qapp.topLevelWindows() if w.title() in ("NOVA", "NOVA Floating", "NOVA Subtitles")}
                mw, fw, sw = top_map["NOVA"], top_map["NOVA Floating"], top_map["NOVA Subtitles"]
                assert_eq("FLT_no_transient_parent", fw.transientParent(), None)
                assert_eq("SUB_no_transient_parent", sw.transientParent(), None)
                state_res = {"ok": False, "sub_hidden_idle": False, "sub_shown_transcribe": False, "sub_under_widget": False, "sub_cleared_stop": False}
                def _verify_min():
                    try:
                        mw.showMinimized()
                        qapp.processEvents()
                        vis_min = bool(ctypes.windll.user32.IsWindowVisible(int(fw.winId()))) if os.name == "nt" else fw.isVisible()
                        mw.hide()
                        qapp.processEvents()
                        vis_hide = bool(ctypes.windll.user32.IsWindowVisible(int(fw.winId()))) if os.name == "nt" else fw.isVisible()
                        state_res["ok"] = (vis_min and vis_hide)
                        state_res["sub_hidden_idle"] = (not sw.isVisible())
                        ctrl._set_widget_caption("Transcribing…")
                        qapp.processEvents()
                        state_res["sub_shown_transcribe"] = bool(sw.isVisible() and ctrl.widgetCaption == "Transcribing…")
                        # SubtitleWindow sits cleanly right below (or flipped above near bottom edge) FloatingWindow
                        state_res["sub_under_widget"] = bool(
                            sw.y() >= fw.y() + fw.height() or (sw.y() + sw.height() <= fw.y())
                        )
                        ctrl.stopAll()
                        qapp.processEvents()
                        state_res["sub_cleared_stop"] = bool((not sw.isVisible()) and ctrl.widgetCaption == "")
                    finally:
                        mw.close(); fw.close(); sw.close()
                        qapp.quit()
                QTimer.singleShot(180, _verify_min)
                qapp.exec()
                assert_eq("FLT_stays_visible_when_main_minimized_or_hidden", state_res["ok"], True)
                assert_eq("SUB_hidden_when_idle", state_res["sub_hidden_idle"], True)
                assert_eq("SUB_visible_on_transcribing", state_res["sub_shown_transcribe"], True)
                assert_eq("SUB_positioned_adjacent_to_widget", state_res["sub_under_widget"], True)
                assert_eq("SUB_cleared_on_stop", state_res["sub_cleared_stop"], True)
                assert_true("SUB_separate_window", "showSubtitleOverlay" in sub_txt and "WindowTransparentForInput" in sub_txt and "widgetCaption" in sub_txt)
                assert_eq("COMPOUND_bypasses_fast_local", nb.try_fast_local_command("open youtube and check battery"), None)
                assert_eq("DEFAULT_subtitle_overlay_off", ctrl.showSubtitleOverlay, False)
                assert_true("NO_OLD_LOCAL_HANDLER_MSG", "no direct local handler" not in Path(nctrl.__file__).read_text(encoding="utf-8").lower())

                # Dedicated blue cursor window + SVG + non-displacing smooth_move_mouse
                cur_qml = (Path(__file__).resolve().parent.parent / "app" / "ui" / "qml" / "NovaCursorWindow.qml").read_text(encoding="utf-8")
                cur_svg = (Path(__file__).resolve().parent.parent / "app" / "ui" / "icons" / "nova_cursor.svg").read_text(encoding="utf-8")
                assert_true("CUR_qml_clickthrough", "WindowTransparentForInput" in cur_qml and "ctrl.cursorActive" in cur_qml)
                assert_true("CUR_svg_blue", "#3B82F6" in cur_svg)
                assert_eq("CUR_hidden_by_default", ctrl.cursorActive, False)
                with patch.object(nb, "set_cursor_callback", wraps=nb.set_cursor_callback):
                    nb._emit_cursor("show", 320, 240, "move")
                    ctrl._drain_queue()
                    assert_eq("CUR_shown_on_command", (ctrl.cursorActive, ctrl.cursorX, ctrl.cursorY), (True, 320, 240))
                    ctrl._hide_cursor(immediate=True)
                    assert_eq("CUR_hidden_after_done", ctrl.cursorActive, False)

                # Existing minimized taskbar Chrome window MUST be restored instead of launching duplicate Chrome
                fake_chrome = {"hwnd": 998877, "title": "Google - Google Chrome", "process": "chrome", "is_minimized": True, "rect": (-32000, -32000, -31840, -31970), "position": "minimized"}
                with patch.object(nb, "observe_desktop_state", return_value={"visible_windows": [fake_chrome]}), \
                     patch.object(nb, "activate_window_hwnd", return_value=True) as m_act, \
                     patch.object(nb, "open_windows_app", side_effect=AssertionError("Must not launch new Chrome!")):
                    msg_chr = nb.try_fast_local_command("open chrome to open", automation_mode="fast")
                    assert_true("OPEN_CHROME_reuses_taskbar", msg_chr is not None and "already-open" in msg_chr.lower())
                    assert_eq("OPEN_CHROME_activated_hwnd", m_act.call_args[0][0], 998877)

                # Continuous hands-free voice session survives empty speech, errors, cmd_result & silence rotation until stopAll
                import nova_engine as ne
                orig_rec_cls = nb.WaveInRecorder
                class _FakeRec:
                    created = 0
                    def __init__(self, *a, **kw):
                        _FakeRec.created += 1
                    def start(self): return 0
                    def poll_recent_peak(self): return 150
                    def stop_and_save(self, p): return 1000
                    def abort(self): pass
                nb.WaveInRecorder = _FakeRec
                try:
                    ctrl.toggleVoice()
                    assert_eq("VOICE_session_started", (ctrl._voice_session_active, ctrl.micActive), (True, True))
                    g = ctrl.fsm.session_gen

                    # Simulate empty speech transcript -> auto-resumes listening
                    ctrl._mic_active = False
                    ctrl._is_busy = False
                    ctrl._handle_event("voice_stt_done", {"gen": g, "heard": "", "commands": [], "reply": ""})
                    ctrl._on_resume_timer()
                    assert_eq("VOICE_resumes_after_empty", (ctrl._voice_session_active, ctrl.micActive), (True, True))

                    # Simulate STT error -> auto-resumes listening
                    ctrl._mic_active = False
                    ctrl._is_busy = False
                    ctrl._handle_event("voice_stt_done", {"gen": g, "error": "Temporary error"})
                    ctrl._on_resume_timer()
                    assert_eq("VOICE_resumes_after_err", (ctrl._voice_session_active, ctrl.micActive), (True, True))

                    # Simulate cmd_result ok -> auto-resumes listening
                    ctrl._mic_active = False
                    ctrl._is_busy = False
                    ctrl._handle_event("cmd_result", {"gen": g, "cmd": "scroll down", "msg": "Scrolled down.", "ok": True})
                    ctrl._on_resume_timer()
                    assert_eq("VOICE_resumes_after_cmd", (ctrl._voice_session_active, ctrl.micActive), (True, True))

                    # Simulate silent rotation -> session stays active!
                    ctrl._rotate_silent_listener()
                    assert_eq("VOICE_silent_rotate_stays_active", (ctrl._voice_session_active, ctrl.micActive), (True, True))

                    # Simulate Voice Agent TTS active -> echo guard blocks immediate resume, resumes once clear!
                    ctrl._mic_active = False
                    ctrl.tts._speaking = True
                    ctrl._schedule_voice_resume(100)
                    ctrl._on_resume_timer()
                    assert_eq("VOICE_tts_echo_guard_blocks_mic", ctrl.micActive, False)
                    ctrl.tts._speaking = False
                    ctrl.tts._last_finished_at = 0.0
                    ctrl._on_resume_timer()
                    assert_eq("VOICE_tts_done_resumes_mic", ctrl.micActive, True)

                    # Manual stop shuts down continuous session cleanly
                    ctrl.toggleVoice()
                    assert_eq("VOICE_manual_stop_ends_session", (ctrl._voice_session_active, ctrl.micActive, ctrl.fsm.state), (False, False, ne.VoiceState.IDLE))

                    # Strict wake-word gating (require_wake=True default):
                    # 1) Speech without "Hey NOVA" / "NOVA" is ignored cleanly without running commands or polluting memory
                    ctrl.toggleVoice()
                    assert_eq("WAKE_default_required", ctrl.getPrefBool("require_wake", True), True)
                    with patch.object(ctrl, "_run_command_bg", side_effect=AssertionError("Must ignore speech without Hey NOVA!")):
                        ctrl._mic_active = False
                        ctrl._is_busy = False
                        ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "open YouTube right now", "commands": ["open YouTube"], "reply": ""})
                    assert_eq("WAKE_no_prefix_ignored_busy", ctrl.isBusy, False)
                    assert_eq("WAKE_no_prefix_logged_ignored", ctrl._activity[0]["status"], "ignored")
                    ctrl._on_resume_timer()
                    assert_eq("WAKE_ignored_keeps_listening", ctrl.micActive, True)

                    # 2) Saying "Hey NOVA" arms a conversational follow-up window (~6.5s) across multiple chained commands,
                    #    refreshing after each completed command, then expires back to wake-word standby after silence!
                    ctrl._mic_active = False
                    ctrl._is_busy = False
                    ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "Hey NOVA", "commands": [], "reply": ""})
                    assert_true("WAKE_bare_arms_window", ctrl._wake_armed_until > time.monotonic())
                    ctrl._on_resume_timer()
                    assert_eq("WAKE_bare_resumes_mic", ctrl.micActive, True)
                    with patch.object(nb, "try_fast_local_command", return_value="Opened TestApp") as m_arm_run:
                        ctrl._mic_active = False
                        ctrl._is_busy = False
                        ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "open TestApp", "commands": ["open TestApp"], "reply": "", "armed_at_capture": True})
                        deadline = time.monotonic() + 1.5
                        while time.monotonic() < deadline and (not m_arm_run.called or ctrl.isBusy):
                            ctrl._drain_queue(); QApplication.processEvents(); time.sleep(0.02)
                        ctrl._drain_queue()
                        assert_eq("WAKE_armed_executes_followup", m_arm_run.called, True)
                    assert_true("WAKE_stays_armed_after_cmd1", ctrl._wake_armed_until > time.monotonic() + 4.0)

                    # Chained Command 2 & Command 3 execute without repeating "Hey NOVA"
                    ctrl._on_resume_timer()
                    assert_eq("WAKE_resumes_mic_for_cmd2", ctrl.micActive, True)
                    with patch.object(nb, "try_fast_local_command", return_value="Scrolled down") as m_cmd2:
                        ctrl._mic_active = False
                        ctrl._is_busy = False
                        ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "scroll down", "commands": ["scroll down"], "reply": "", "armed_at_capture": True})
                        deadline = time.monotonic() + 1.5
                        while time.monotonic() < deadline and (not m_cmd2.called or ctrl.isBusy):
                            ctrl._drain_queue(); QApplication.processEvents(); time.sleep(0.02)
                        ctrl._drain_queue()
                        assert_eq("WAKE_chains_cmd2_without_prefix", m_cmd2.called, True)
                    assert_true("WAKE_refreshed_after_cmd2", ctrl._wake_armed_until > time.monotonic() + 4.0)

                    # Slow STT survival: command started inside window still executes even if STT finishes slightly later
                    ctrl._wake_armed_until = time.monotonic() - 0.5
                    with patch.object(nb, "try_fast_local_command", return_value="Opened Cmd3") as m_cmd3:
                        ctrl._mic_active = False
                        ctrl._is_busy = False
                        ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "open calculator", "commands": ["open calculator"], "reply": "", "armed_at_capture": True})
                        deadline = time.monotonic() + 1.5
                        while time.monotonic() < deadline and (not m_cmd3.called or ctrl.isBusy):
                            ctrl._drain_queue(); QApplication.processEvents(); time.sleep(0.02)
                        ctrl._drain_queue()
                        assert_eq("WAKE_slow_stt_survives", m_cmd3.called, True)

                    # After quiet wait > window (~6.5s), _poll_vad automatically disarms back to Wake Standby
                    ctrl._on_resume_timer()
                    ctrl._vad_heard_speech = False
                    ctrl._wake_armed_until = time.monotonic() - 0.2
                    nb.WaveInRecorder.poll_recent_peak = lambda self: 90
                    ctrl._poll_vad()
                    assert_eq("WAKE_expires_after_quiet_window", (ctrl._wake_armed_until, ctrl._armed_for_followup), (0.0, False))
                    with patch.object(ctrl, "_run_command_bg", side_effect=AssertionError("Must require Hey NOVA again after 6.5s silence!")):
                        ctrl._mic_active = False
                        ctrl._is_busy = False
                        ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "open youtube", "commands": ["open youtube"], "reply": "", "armed_at_capture": False})
                    assert_eq("WAKE_standby_ignores_after_expiry", ctrl.isBusy, False)

                    # Speaking immediately during first 150ms calibration ticks keeps low threshold (never inflates to 620)
                    ctrl._vad_cal_peaks.clear()
                    ctrl._vad_threshold = 220
                    ctrl._vad_heard_speech = False
                    ctrl._vad_started_at = time.monotonic()
                    ctrl._vad_gen = ctrl.fsm.session_gen
                    ctrl._mic_active = True
                    nb.WaveInRecorder.poll_recent_peak = lambda self: 900
                    for _ in range(3):
                        ctrl._poll_vad()
                    assert_true("VAD_immediate_speech_detected_low_thresh", ctrl._vad_heard_speech and ctrl._vad_threshold <= 240)
                    ctrl.toggleVoice()

                    # Duplicate stutter collapse + rapid echo suppression + repeatable scroll preserved
                    assert_eq("DEDUPE_same_turn_open_youtube", ctrl._normalize_command_steps(["open YouTube", "open YouTube"], ""), ["open YouTube"])
                    assert_eq("DEDUPE_preserves_scroll_repeat", ctrl._normalize_command_steps(["scroll down", "scroll down"], ""), ["scroll down", "scroll down"])

                    # Multi-step fast commands run cleanly without redundant 2nd LLM round-trip
                    seen_fast = []
                    def _fake_fast(cmd_txt, **kw):
                        seen_fast.append(cmd_txt)
                        return f"Ran {cmd_txt}"
                    ctrl.toggleVoice()
                    g_multi = ctrl.fsm.session_gen
                    ctrl._mic_active = False
                    ctrl._is_busy = False
                    with patch.object(nb, "try_fast_local_command", side_effect=_fake_fast), \
                         patch.object(nrouter, "execute_task_with_router", side_effect=AssertionError("Must not call 2nd LLM for fast steps!")):
                        ctrl._handle_event("voice_stt_done", {"gen": g_multi, "heard": "Hey NOVA, open YouTube and scroll down", "commands": ["open YouTube", "open YouTube", "scroll down"], "reply": ""})
                        deadline = time.monotonic() + 2.0
                        while time.monotonic() < deadline and (ctrl.isBusy or len(seen_fast) < 2):
                            ctrl._drain_queue()
                            QApplication.processEvents()
                            time.sleep(0.02)
                        ctrl._drain_queue()
                    assert_eq("MULTI_fast_deduped_and_ran_both", seen_fast, ["open YouTube", "scroll down"])
                    assert_eq("CAPTION_reflects_last_step", ctrl.widgetCaption, "scroll down")

                    # Rapid repeat of "open YouTube" within dedupe window is safely skipped without sticking
                    with patch.object(ctrl, "_run_command_bg", side_effect=AssertionError("Must skip rapid echo duplicate!")):
                        ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "Hey NOVA, open YouTube", "commands": ["open YouTube"], "reply": ""})
                    assert_eq("ECHO_skip_not_busy", ctrl.isBusy, False)
                    ctrl._on_resume_timer()
                    assert_eq("ECHO_skip_resumes_mic", ctrl.micActive, True)

                    # Busy watchdog timeout cleanly recovers stuck execution & resumes listening
                    ctrl._mic_active = False
                    ctrl._is_busy = True
                    ctrl._byok_exec_cancel = threading.Event()
                    cancel_ref = ctrl._byok_exec_cancel
                    ctrl._busy_watchdog_gen = ctrl.fsm.session_gen
                    ctrl._on_busy_watchdog_timeout()
                    assert_eq("WATCHDOG_cancels_and_unlocks", (cancel_ref.is_set(), ctrl.isBusy, ctrl.widgetCaption), (True, False, ""))
                    ctrl._on_resume_timer()
                    assert_eq("WATCHDOG_resumes_listening", ctrl.micActive, True)

                    # Shell command block on voice session must NOT leave _is_busy stuck True
                    ctrl._mic_active = False
                    ctrl._is_busy = True
                    ctrl._handle_event("voice_stt_done", {"gen": ctrl.fsm.session_gen, "heard": "NOVA powershell whoami", "commands": ["powershell whoami"], "reply": ""})
                    assert_eq("SHELL_block_unlocks_busy", ctrl.isBusy, False)

                    # Full keyboard control: press_key declared, Start menu & hotkeys send real VK codes
                    tool_names = {d["name"] for d in nb.build_nova_tool_declarations()}
                    assert_true("TOOL_has_press_key", "press_key" in tool_names)
                    sent_vks = []
                    with patch.object(nb, "win32_send_vks", side_effect=lambda vks: sent_vks.append(list(vks))):
                        res_start = nb.try_fast_local_command("open Start menu", automation_mode="fast")
                        assert_true("KEY_open_start_menu", res_start is not None and "start menu" in res_start.lower())
                        res_hotkey = nb.try_fast_local_command("press Alt+Tab", automation_mode="fast")
                        assert_true("KEY_hotkey_alt_tab", res_hotkey is not None and "pressed" in res_hotkey.lower())
                        ok_tool, msg_tool = nb.execute_registered_tool("press_key", {"keys": "win+r"})
                        assert_eq("KEY_tool_press_win_r", ok_tool, True)
                    assert_eq("KEY_sent_vk_sequences", sent_vks, [[0x5B], [0x12, 0x09], [0x5B, ord("R")]])

                    # Native Start Menu / Store apps (Instagram & WhatsApp) beat browser URLs unless browser requested
                    orig_loaded = nb._APP_INDEX_LOADED
                    orig_sm = dict(nb._START_MENU_APPS)
                    orig_uwp = dict(nb._UWP_APPS)
                    try:
                        nb._APP_INDEX_LOADED = True
                        nb._START_MENU_APPS.clear()
                        nb._UWP_APPS.clear()
                        nb._UWP_APPS.update({
                            "instagram": "Facebook.InstagramBeta_8xx8rvfyw5nnt!App",
                            "whatsapp": "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App",
                        })
                        launched = []
                        fake_wins = [{"hwnd": 111, "title": "Instagram - Google Chrome", "process": "chrome", "is_minimized": False, "rect": (0, 0, 800, 600), "position": "main"}]
                        with patch.object(nb, "observe_desktop_state", return_value={"visible_windows": fake_wins}), \
                             patch.object(nb.subprocess, "Popen", side_effect=lambda cmd, **kw: launched.append(list(cmd))), \
                             patch.object(nb, "open_url", side_effect=AssertionError("Must not open browser URL when Store app requested!")), \
                             patch.object(nb, "navigate_in_existing_tab_or_open", side_effect=AssertionError("Must not reuse browser tab for Start Menu app!")):
                            r_ig = nb.try_fast_local_command("open Instagram from the Start menu, not in the browser", automation_mode="fast")
                            r_wa = nb.try_fast_local_command("open WhatsApp from the Start menu", automation_mode="fast")
                            r_wa2 = nb.try_fast_local_command("open WhatsApp", automation_mode="fast")
                        assert_true("START_IG_launched_uwp", r_ig is not None and "instagram" in r_ig.lower())
                        assert_true("START_WA_launched_uwp", r_wa is not None and "whatsapp" in r_wa.lower() and r_wa2 is not None)
                        assert_eq("START_popen_args", launched, [
                            ["explorer.exe", r"shell:AppsFolder\Facebook.InstagramBeta_8xx8rvfyw5nnt!App"],
                            ["explorer.exe", r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"],
                            ["explorer.exe", r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"],
                        ])
                        # Browser-explicit request still opens web URL cleanly
                        with patch.object(nb, "navigate_in_existing_tab_or_open", return_value=(False, "new")) as m_nav:
                            r_ig_web = nb.try_fast_local_command("open Instagram in Chrome", automation_mode="fast", reuse_tab=True)
                            assert_true("BROWSER_explicit_ig", r_ig_web is not None and m_nav.called)
                        # Non-indexed Start menu explicit request uses Win+type+Enter fallback (never browser)
                        sm_keys, sm_typed = [], []
                        with patch.object(nb, "win32_send_vks", side_effect=lambda vks: sm_keys.append(list(vks))), \
                             patch.object(nb, "win32_type_unicode", side_effect=lambda tx: sm_typed.append(tx)), \
                             patch.object(nb, "open_url", side_effect=AssertionError("Must not fallback to browser!")):
                            r_sm_fb = nb.try_fast_local_command("open MyCustomApp from the Start menu, not in the browser", automation_mode="fast")
                            assert_true("START_MENU_search_fallback_ok", r_sm_fb is not None and "start menu" in r_sm_fb.lower())
                            assert_eq("START_MENU_fallback_keys_and_type", (sm_keys, sm_typed), ([[0x5B], [0x0D]], ["mycustomapp"]))
                    finally:
                        nb._START_MENU_APPS.clear(); nb._START_MENU_APPS.update(orig_sm)
                        nb._UWP_APPS.clear(); nb._UWP_APPS.update(orig_uwp)
                        nb._APP_INDEX_LOADED = orig_loaded

                    # Natural VAD pause grace + wake boundary recovery:
                    # 1) "1, 2, hey NOVA, open Instagram" recovers wake command after filler while plain talk stays ignored
                    assert_eq("WAKE_boundary_after_filler", ne.extract_after_wake_word("1, 2, hey NOVA, open Instagram"), (True, "open Instagram"))
                    assert_eq("WAKE_ignores_random_nova_scotia", ne.extract_after_wake_word("tell me about Nova Scotia"), (False, ""))

                    # 2) Short utterance (<1.15s) does NOT chop off at 0.62s pause (gives user breath grace after "Hey NOVA");
                    #    normal completed speech (>=1.2s) + 0.85s silence stops smoothly.
                    ctrl._vad_cal_peaks = [100, 100, 100]
                    ctrl._vad_threshold = 180
                    ctrl._vad_started_at = time.monotonic() - 3.0
                    ctrl._vad_last_voice_at = time.monotonic() - 0.1
                    ctrl._vad_speech_first_at = 0.0
                    ctrl._vad_heard_speech = False
                    ctrl._mic_active = True
                    ctrl._vad_gen = ctrl.fsm.session_gen
                    nb.WaveInRecorder.poll_recent_peak = lambda self: 1800
                    ctrl._poll_vad()
                    first_ts = ctrl._vad_speech_first_at
                    assert_true("VAD_tracks_first_speech_ts", ctrl._vad_heard_speech and first_ts > 0.0)
                    ctrl._vad_speech_first_at = time.monotonic() - 0.85
                    ctrl._vad_last_voice_at = time.monotonic() - 0.62
                    nb.WaveInRecorder.poll_recent_peak = lambda self: 90
                    with patch.object(ctrl, "_finish_voice_capture") as m_fin:
                        ctrl._poll_vad()
                        assert_eq("VAD_preserves_short_breath_pause", m_fin.called, False)
                    ctrl._vad_speech_first_at = time.monotonic() - 1.50
                    ctrl._vad_last_voice_at = time.monotonic() - 0.88
                    with patch.object(ctrl, "_finish_voice_capture") as m_fin2:
                        ctrl._poll_vad()
                        assert_eq("VAD_stops_cleanly_after_speech", m_fin2.called, True)

                    # Screen-first intelligence: plain "search ..." goes to Screen-First AI rather than hijacking Chrome;
                    # explicit "search google for ..." still works directly.
                    assert_eq("SEARCH_plain_delegates_to_ai", nb.try_fast_local_command("search laptops"), None)
                    with patch.object(nb, "navigate_in_existing_tab_or_open", return_value=(False, "new")) as m_nav_g:
                        res_g = nb.try_fast_local_command("search google for python", reuse_tab=True)
                        assert_true("SEARCH_explicit_google_works", res_g is not None and m_nav_g.called)

                    # Turn-1 multimodal image attachment + normalized (x,y) grounding skips redundant 2nd vision API call
                    turn1_payloads = []
                    fake_gemini = nprov.create_adapter("gemini", "https://generativelanguage.googleapis.com/v1beta", "AIzaSyFakeKey")
                    def _fake_http(url, method="GET", headers=None, payload=None, **kw):
                        turn1_payloads.append(payload)
                        if len(turn1_payloads) == 1:
                            return {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": "click_element", "args": {"target": "Messages", "x": 120, "y": 400}}}]}}]}
                        return {"candidates": [{"content": {"role": "model", "parts": [{"text": "Opened Messages."}]}}]}
                    t1_clicks = []
                    with patch.object(nprov, "http_json_request", side_effect=_fake_http), \
                         patch.object(nb, "get_foreground_rect", return_value=(555, 0, 0, 1000, 1000)), \
                         patch.object(nb, "get_foreground_window_title", return_value="Instagram"), \
                         patch.object(nb, "observe_ui_elements", return_value=[]), \
                         patch.object(nrouter, "locate_screen_target_with_router", side_effect=AssertionError("Must use Turn-1 coords without 2nd vision call!")), \
                         patch.object(nb, "win32_click_point", side_effect=lambda x, y, **kw: t1_clicks.append((x, y))):
                        loop_res = fake_gemini.execute_tool_loop(
                            "gemini-3.1-flash-lite",
                            "User instruction: open message",
                            system="sys",
                            tools=nb.build_nova_tool_declarations(),
                            tool_executor=lambda tn, ta: nb.execute_registered_tool(tn, ta, screen_rect=(0, 0, 1000, 1000)),
                            image_b64="AAAA",
                            mime_type="image/png",
                        )
                    assert_eq("TURN1_attached_inline_image", turn1_payloads[0]["contents"][0]["parts"][1]["inline_data"]["data"], "AAAA")
                    assert_eq("TURN1_direct_xy_click", t1_clicks, [(120, 400)])
                    assert_eq("TURN1_completed_reply", loop_res["reply"], "Opened Messages.")

                    # Visible credential window side-by-side blocks full desktop screenshot cleanly (PNG & JPEG)
                    with patch.object(nb, "get_foreground_window_title", return_value="Instagram"), \
                         patch.object(nb, "observe_desktop_state", return_value={"visible_windows": [{"title": "Bitwarden - Vault", "is_minimized": False}]}):
                        sb64, _, serr = nb.capture_desktop_context_png_b64()
                        assert_true("CRED_side_by_side_blocks_desktop_cap", sb64 == "" and "credential" in serr.lower())
                        sb64_j, smime_j, _, serr_j = nb.capture_desktop_context_image_b64()
                        assert_true("CRED_side_by_side_blocks_desktop_jpeg", sb64_j == "" and smime_j == "" and "credential" in serr_j.lower())

                    # Screen & UI intelligence: click_element + inspect_screen tools, context exposure, UIA & vision fallback
                    tool_names_vis = {d["name"] for d in nb.build_nova_tool_declarations()}
                    assert_true("TOOL_has_click_and_inspect", "click_element" in tool_names_vis and "inspect_screen" in tool_names_vis)
                    fmt_ctx = nb.format_unified_context_for_ai({
                        "desktop": {"active_title": "Instagram", "visible_windows": []},
                        "browser_tabs": [{"title": "Google"}],
                        "ui_elements": [{"control_type": "Button", "name": "Direct Messages"}],
                        "memory": {},
                    })
                    assert_true("CTX_includes_ui_and_tabs", "Active UI controls: [Button] Direct Messages" in fmt_ctx and "Browser tabs: Google" in fmt_ctx)

                    # 1) UIA match path clicks element center directly without screenshot call
                    clicks_xy = []
                    with patch.object(nb, "get_foreground_rect", return_value=(555, 100, 50, 1100, 850)), \
                         patch.object(nb, "get_foreground_window_title", return_value="Instagram"), \
                         patch.object(nb, "observe_ui_elements", return_value=[
                             {"name": "Home", "control_type": "Button", "rect": [110, 100, 180, 140]},
                             {"name": "Direct Messages", "control_type": "Button", "rect": [10, 200, 90, 240]},
                         ]), \
                         patch.object(nb, "capture_window_image_b64", side_effect=AssertionError("Should not need screenshot when UIA matched!")), \
                         patch.object(nb, "win32_click_point", side_effect=lambda x, y, **kw: clicks_xy.append((x, y))):
                        ok_uia, msg_uia = nb.execute_registered_tool("click_element", {"target": "message"})
                        assert_true("UIA_click_message_ok", ok_uia and "Direct Messages" in msg_uia and clicks_xy == [(50, 220)])

                    # 2) Icon-only window (UIA empty) uses multimodal screenshot vision grounding + clicks pixel coords
                    clicks_xy.clear()
                    with patch.object(nb, "get_foreground_rect", return_value=(555, 100, 50, 1100, 850)), \
                         patch.object(nb, "get_foreground_window_title", return_value="Instagram"), \
                         patch.object(nb, "observe_ui_elements", return_value=[]), \
                         patch.object(nb, "capture_window_image_b64", return_value=("AAAA", "image/jpeg", (100, 50, 1100, 850), "Instagram")), \
                         patch.object(nrouter, "locate_screen_target_with_router", return_value={"found": True, "x": 60, "y": 450, "label": "Messages", "reason": "paper airplane icon"}), \
                         patch.object(nb, "win32_click_point", side_effect=lambda x, y, **kw: clicks_xy.append((x, y))):
                        ok_vis, msg_vis = nb.execute_registered_tool("click_element", {"target": "message"}, profile_mgr=object())
                        assert_true("VISION_click_message_ok", ok_vis and "Messages" in msg_vis and clicks_xy == [(160, 410)])

                    # 3) Safety: vision discovery of destructive button still blocked when confirm_destructive=True
                    with patch.object(nb, "get_foreground_rect", return_value=(555, 100, 50, 1100, 850)), \
                         patch.object(nb, "get_foreground_window_title", return_value="WhatsApp"), \
                         patch.object(nb, "observe_ui_elements", return_value=[]), \
                         patch.object(nb, "capture_window_image_b64", return_value=("AAAA", "image/jpeg", (100, 50, 1100, 850), "WhatsApp")), \
                         patch.object(nrouter, "locate_screen_target_with_router", return_value={"found": True, "x": 500, "y": 500, "label": "Send", "reason": "send btn"}), \
                         patch.object(nb, "win32_click_point", side_effect=AssertionError("Must block unconfirmed Send!")):
                        ok_blk, msg_blk = nb.execute_registered_tool("click_element", {"target": "Send"}, profile_mgr=object(), confirm_destructive=True)
                        assert_true("VISION_click_blocks_unconfirmed_send", (not ok_blk) and "confirmation required" in msg_blk.lower())

                    # 4) Credential window blocks UI capture & inspection completely
                    with patch.object(nb, "get_foreground_rect", return_value=(555, 0, 0, 800, 600)), \
                         patch.object(nb, "get_foreground_window_title", return_value="Bitwarden - Vault"):
                        b64_blk, _, err_blk = nb.capture_window_png_b64()
                        assert_true("CRED_capture_blocked", b64_blk == "" and "credential" in err_blk.lower())
                        ok_ic, msg_ic = nb.inspect_active_screen("what is here", profile_mgr=object())
                        assert_true("CRED_inspect_blocked", (not ok_ic) and "credential" in msg_ic.lower())

                    # 5) Pure Win32 GDI screen capture returns valid PNG bytes and much smaller JPEG desktop capture
                    import base64 as _b64
                    with patch.object(nb, "get_foreground_window_title", return_value="Desktop"), \
                         patch.object(nb, "observe_desktop_state", return_value={"visible_windows": []}):
                        b64_ok, rect_ok, _ = nb.capture_window_png_b64(max_dim=640)
                        assert_true("GDI_capture_valid_png", bool(b64_ok) and _b64.b64decode(b64_ok).startswith(b"\x89PNG\r\n\x1a\n") and rect_ok[2] > rect_ok[0])
                        b64_j, mime_j, rect_j, _ = nb.capture_desktop_context_image_b64(max_dim=640, quality=72)
                        assert_true("GDI_capture_valid_jpeg", bool(b64_j) and mime_j == "image/jpeg" and _b64.b64decode(b64_j).startswith(b"\xff\xd8\xff") and rect_j[2] > rect_j[0])
                        assert_true("GDI_jpeg_smaller_than_png", len(b64_j) < len(b64_ok))

                    # browser reconnect calls existing list_tabs without AttributeError
                    import nova_browser as nbrowser
                    with patch.object(nbrowser, "list_tabs", return_value=[]) as m_tabs:
                        ctrl.reconnectBrowser()
                        assert_true("RECONNECT_calls_list_tabs", m_tabs.called)

                    ctrl.stopAll()
                finally:
                    nb.WaveInRecorder = orig_rec_cls
                ctrl.stopAll()
            finally:
                nb.save_prefs, nb.RUNS_DIR, nprov.PROFILES_PATH, nrouter.USAGE_PATH = orig_prefs, orig_runs, orig_prof, orig_use
                nb.list_wavein_devices, nb.get_muted_mic_prefixes = orig_mics, orig_mute
    finally:
        ncred.set_memory_backend_for_tests(False)


if __name__ == "__main__":
    run_credential_tests()
    run_url_and_redirect_security_tests()
    run_discovery_pagination_and_adapter_tests()
    run_profiles_roles_and_fallback_tests()
    run_automatic_detection_and_multi_protocol_loops()
    run_quota_routing_and_controller_tests()
    print("\nALL NOVA PROVIDER & BYOK TESTS PASSED!")
