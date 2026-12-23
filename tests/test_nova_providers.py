"""Comprehensive Mocked Test Suite for NOVA Universal BYOK Providers & Credential Security.

Zero real API keys, zero network calls, zero mutation of Windows Credential Manager or user prefs.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import nova_credentials as ncred
import nova_providers as nprov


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

    # 5) Perplexity lacks public /models listing API
    ad_pplx = nprov.create_adapter("perplexity", api_key="mock-pplx")
    state, models, msg = ad_pplx.verify_credentials()
    assert_eq("PPLX_unsupported_listing", state, nprov.CONN_UNSUPPORTED)
    assert_eq("PPLX_no_fabricated_models", models, [])
    assert_true("PPLX_explains_manual", "manual" in msg.lower())

    # 6) Empty catalog returns CONN_ACCEPTED (no fabricated models)
    with patch.object(nprov, "http_json_request", return_value={"data": []}):
        ad = nprov.create_adapter("openai", api_key="mock-oai")
        state, models, _ = ad.verify_credentials()
        assert_eq("EMPTY_catalog_accepted", state, nprov.CONN_ACCEPTED)
        assert_eq("EMPTY_catalog_no_models", models, [])

    # 7) Error normalization (401 / 402 / 403 / 429 / 503) & key scrubbing
    assert_eq("ERR_401", nprov.classify_http_error(401).state, nprov.CONN_INVALID_KEY)
    assert_eq("ERR_402", nprov.classify_http_error(402).state, nprov.CONN_BILLING)
    assert_eq("ERR_403", nprov.classify_http_error(403).state, nprov.CONN_FORBIDDEN)
    assert_eq("ERR_429", nprov.classify_http_error(429).state, nprov.CONN_QUOTA)
    assert_eq("ERR_503", nprov.classify_http_error(503).state, nprov.CONN_UNAVAILABLE)
    assert_true("SCRUB_bearer", "secret" not in nprov.scrub_text("Authorization: Bearer secret1234567890"))

    # 8) Normalized tool calling across all 3 protocols
    with patch.object(nprov, "http_json_request", return_value={"candidates": [{"content": {"parts": [{"functionCall": {"name": "focus_tab", "args": {"target": "youtube"}}}]}}]}):
        res = nprov.create_adapter("gemini", api_key="k").generate_tool_calls("m", "go", [{"name": "focus_tab", "description": "d", "parameters": {}}])
        assert_eq("TOOL_GEMINI_norm", (res["mode"], res["tool"], res["args"]), ("tool", "focus_tab", {"target": "youtube"}))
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

            # Delete profile removes credential too
            mgr.delete_profile(p2.profile_id)
            assert_eq("PROFILE_delete_clears_fallback", mgr.fallback_enabled, False)
            assert_eq("PROFILE_delete_clears_cred", ncred.has_credential(p2.profile_id), False)
    finally:
        ncred.set_memory_backend_for_tests(False)


if __name__ == "__main__":
    run_credential_tests()
    run_url_and_redirect_security_tests()
    run_discovery_pagination_and_adapter_tests()
    run_profiles_roles_and_fallback_tests()
    print("\nALL NOVA PROVIDER & BYOK TESTS PASSED!")
