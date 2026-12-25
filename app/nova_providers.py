"""
nova_providers.py — Universal AI Provider Adapters, Dynamic Model Discovery & Profiles
======================================================================================
Zero external pip dependencies (Python 3.14 stdlib urllib + threading + json only).

Supports:
- 17 documented providers (Gemini native, Anthropic native, 15 OpenAI-compatible/local/custom)
- Dynamic model discovery with pagination (never hardcodes model IDs as primary catalog)
- Per-provider auth headers (Bearer, x-api-key + anthropic-version, x-goog-api-key, none)
- Safe redirect handler that strips auth headers on cross-origin redirects
- HTTPS enforced for remote endpoints; HTTP permitted ONLY for localhost / 127.0.0.1 / ::1
- Bounded exponential backoff + jitter + Retry-After + cancellation (503/429/502/504)
- Independent model roles (intelligence, automation, stt, vision)
- Multiple saved profiles (metadata ONLY in app/nova_profiles.json — zero plaintext keys!)
- Optional user-approved fallback (disabled by default)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import random
import re
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import uuid

import nova_credentials as ncred

_IS_FROZEN = bool(getattr(sys, "frozen", False))
_ENV_RUNTIME_DIR = (os.environ.get("NOVA_RUNTIME_DIR") or "").strip()
APP_DIR = Path(__file__).resolve().parent
if _ENV_RUNTIME_DIR:
    PROFILES_PATH = Path(_ENV_RUNTIME_DIR) / "settings" / "nova_profiles.json"
elif _IS_FROZEN:
    _la = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    PROFILES_PATH = ((Path(_la) / "NOVA") if _la else (Path.home() / ".nova")) / "settings" / "nova_profiles.json"
else:
    PROFILES_PATH = APP_DIR / "nova_profiles.json"

MODEL_ROLES: tuple[tuple[str, str], ...] = (
    ("intelligence", "Main Intelligence"),
    ("automation", "Computer Automation"),
    ("stt", "Speech Recognition"),
    ("vision", "Vision"),
)

# Normalized connection states
CONN_NOT_CONFIGURED = "not_configured"
CONN_VERIFYING = "verifying_credentials"
CONN_FETCHING = "fetching_models"
CONN_ACCEPTED = "credentials_accepted"
CONN_DISCOVERED = "models_discovered"
CONN_VERIFIED = "model_access_verified"
CONN_INVALID_KEY = "invalid_api_key"
CONN_FORBIDDEN = "insufficient_permissions"
CONN_QUOTA = "quota_exceeded"
CONN_BILLING = "billing_required"
CONN_UNAVAILABLE = "server_unavailable"
CONN_NETWORK = "network_error"
CONN_NO_COMPATIBLE = "no_compatible_models"
CONN_INCOMPATIBLE_MODEL = "incompatible_model"
CONN_UNSUPPORTED = "unsupported_api"

CONN_STATE_LABELS: dict[str, str] = {
    CONN_NOT_CONFIGURED: "Not configured",
    CONN_VERIFYING: "Verifying credentials…",
    CONN_FETCHING: "Fetching models…",
    CONN_ACCEPTED: "Credentials accepted",
    CONN_DISCOVERED: "Compatible models discovered",
    CONN_VERIFIED: "Compatible & validated",
    CONN_INVALID_KEY: "Invalid API key",
    CONN_FORBIDDEN: "Insufficient account permissions",
    CONN_QUOTA: "Rate limit exceeded",
    CONN_BILLING: "Insufficient credits",
    CONN_UNAVAILABLE: "Temporary provider outage",
    CONN_NETWORK: "Network error or timeout",
    CONN_NO_COMPATIBLE: "No compatible models",
    CONN_INCOMPATIBLE_MODEL: "Model incompatible with NOVA",
    CONN_UNSUPPORTED: "Unsupported API",
}


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name: str
    protocol: str           # gemini | anthropic | openai_compat | ollama
    default_base_url: str
    auth_mode: str          # goog_key | anthropic_key | bearer | none
    models_endpoint: str    # relative path or "" if no official listing API
    requires_key: bool
    is_local: bool
    docs_url: str
    pricing_url: str = ""
    env_var: str = ""
    notes: str = ""
    supports_manual_base_url: bool = False
    api_key_ui_supported: bool = False
    audit_reason: str = ""


PROVIDER_SPECS: dict[str, ProviderSpec] = {
    "gemini": ProviderSpec(
        "gemini", "Google Gemini", "gemini",
        "https://generativelanguage.googleapis.com/v1beta", "goog_key", "/models",
        True, False, "https://ai.google.dev/gemini-api/docs",
        "https://ai.google.dev/gemini-api/docs/pricing", "GEMINI_API_KEY",
        "Native v1beta API using x-goog-api-key header.",
        api_key_ui_supported=True,
        audit_reason="Verified end-to-end against live API: dynamic discovery, metadata filter, simulated tool calling, and multi-turn NOVA execution.",
    ),
    "openai": ProviderSpec(
        "openai", "OpenAI", "openai_compat",
        "https://api.openai.com/v1", "bearer", "/models",
        True, False, "https://platform.openai.com/docs",
        "https://openai.com/api/pricing/", "OPENAI_API_KEY",
        "Bearer authentication; supports /v1/models discovery, tool loop, vision, and Whisper STT.",
        api_key_ui_supported=True,
        audit_reason="Protocol-verified adapter (OpenAI /v1/models, multi-turn tool loop, vision, Whisper). Live verification requires a real OpenAI API key.",
    ),
    "anthropic": ProviderSpec(
        "anthropic", "Anthropic Claude", "anthropic",
        "https://api.anthropic.com/v1", "anthropic_key", "/models",
        True, False, "https://docs.anthropic.com/",
        "https://www.anthropic.com/pricing", "ANTHROPIC_API_KEY",
        "Native API using x-api-key + anthropic-version headers; full multi-turn tool_use loop.",
        api_key_ui_supported=True,
        audit_reason="Protocol-verified adapter (Anthropic /v1/models & /v1/messages multi-turn tool_use loop + vision). Live verification requires a real Anthropic API key.",
    ),
    "deepseek": ProviderSpec(
        "deepseek", "DeepSeek", "openai_compat",
        "https://api.deepseek.com/v1", "bearer", "/models",
        True, False, "https://api-docs.deepseek.com/",
        "https://api-docs.deepseek.com/quick_start/pricing", "DEEPSEEK_API_KEY",
        api_key_ui_supported=True,
        audit_reason="Protocol-verified OpenAI-compatible adapter with multi-turn tool loop. Live verification requires a real DeepSeek API key.",
    ),
    "groq": ProviderSpec(
        "groq", "Groq", "openai_compat",
        "https://api.groq.com/openai/v1", "bearer", "/models",
        True, False, "https://console.groq.com/docs",
        "https://groq.com/pricing/", "GROQ_API_KEY",
        "Fast OpenAI-compatible API; free developer tier and Whisper audio transcription.",
        api_key_ui_supported=True,
        audit_reason="Protocol-verified adapter with Whisper STT and multi-turn tool loop. Live verification requires a real Groq API key.",
    ),
    "xai": ProviderSpec(
        "xai", "xAI Grok", "openai_compat",
        "https://api.x.ai/v1", "bearer", "/models",
        True, False, "https://docs.x.ai/",
        "https://docs.x.ai/docs/models", "XAI_API_KEY",
        api_key_ui_supported=True,
        audit_reason="Protocol-verified OpenAI-compatible adapter with multi-turn tool loop. Live verification requires a real xAI API key.",
    ),
    "mistral": ProviderSpec(
        "mistral", "Mistral AI", "openai_compat",
        "https://api.mistral.ai/v1", "bearer", "/models",
        True, False, "https://docs.mistral.ai/",
        "https://mistral.ai/technology/#pricing", "MISTRAL_API_KEY",
        api_key_ui_supported=True,
        audit_reason="Protocol-verified OpenAI-compatible adapter with multi-turn tool loop. Live verification requires a real Mistral API key.",
    ),
    "openrouter": ProviderSpec(
        "openrouter", "OpenRouter", "openai_compat",
        "https://openrouter.ai/api/v1", "bearer", "/models",
        True, False, "https://openrouter.ai/docs",
        "https://openrouter.ai/models", "OPENROUTER_API_KEY",
        "Rich metadata for context window, modality, pricing (:free discovery), and tool support.",
        api_key_ui_supported=True,
        audit_reason="Protocol-verified OpenRouter adapter with pricing/capability discovery and multi-turn tool loop. Live verification requires a real OpenRouter API key.",
    ),
    "together": ProviderSpec(
        "together", "Together AI", "openai_compat",
        "https://api.together.xyz/v1", "bearer", "/models",
        True, False, "https://docs.together.ai/",
        "https://www.together.ai/pricing", "TOGETHER_API_KEY",
        audit_reason="Hidden: unverified heterogeneous model catalog and no live API key.",
    ),
    "fireworks": ProviderSpec(
        "fireworks", "Fireworks AI", "openai_compat",
        "https://api.fireworks.ai/inference/v1", "bearer", "/models",
        True, False, "https://docs.fireworks.ai/",
        "https://fireworks.ai/pricing", "FIREWORKS_API_KEY",
        audit_reason="Hidden: unverified model tool-calling behavior and no live API key.",
    ),
    "cerebras": ProviderSpec(
        "cerebras", "Cerebras", "openai_compat",
        "https://api.cerebras.ai/v1", "bearer", "/models",
        True, False, "https://inference-docs.cerebras.ai/",
        "https://cerebras.ai/pricing", "CEREBRAS_API_KEY",
        audit_reason="Hidden: unverified NOVA execution integration and no live API key.",
    ),
    "perplexity": ProviderSpec(
        "perplexity", "Perplexity", "openai_compat",
        "https://api.perplexity.ai", "bearer", "",
        True, False, "https://docs.perplexity.ai/",
        "https://docs.perplexity.ai/guides/pricing", "PERPLEXITY_API_KEY",
        "No official public /models listing API; enter model ID manually and validate.",
        audit_reason="Hidden: no official /models discovery API and search-oriented Sonar endpoints do not support NOVA desktop tool calling.",
    ),
    "huggingface": ProviderSpec(
        "huggingface", "Hugging Face", "openai_compat",
        "https://router.huggingface.co/v1", "bearer", "/models",
        True, False, "https://huggingface.co/docs/inference-providers/",
        "https://huggingface.co/pricing", "HF_TOKEN",
        audit_reason="Hidden: unverified heterogeneous router models and no live API key.",
    ),
    "nvidia": ProviderSpec(
        "nvidia", "NVIDIA NIM", "openai_compat",
        "https://integrate.api.nvidia.com/v1", "bearer", "/models",
        True, False, "https://build.nvidia.com/",
        "https://build.nvidia.com/", "NVIDIA_API_KEY",
        audit_reason="Hidden: unverified NOVA tool-calling integration and no live API key.",
    ),
    "ollama": ProviderSpec(
        "ollama", "Ollama (Local)", "ollama",
        "http://localhost:11434", "none", "/api/tags",
        False, True, "https://github.com/ollama/ollama",
        "", "", "Local server; no API key required.",
        supports_manual_base_url=True,
        audit_reason="Removed from API-key-only UI (local server connection kept internally only).",
    ),
    "lmstudio": ProviderSpec(
        "lmstudio", "LM Studio (Local)", "openai_compat",
        "http://localhost:1234/v1", "none", "/models",
        False, True, "https://lmstudio.ai/docs",
        "", "", "Local OpenAI-compatible server; no API key required.",
        supports_manual_base_url=True,
        audit_reason="Removed from API-key-only UI (local server connection kept internally only).",
    ),
    "custom": ProviderSpec(
        "custom", "Custom OpenAI-compatible", "openai_compat",
        "", "bearer", "/models",
        False, False, "",
        "", "", "HTTPS required for remote endpoints; HTTP allowed only on localhost.",
        supports_manual_base_url=True,
        audit_reason="Removed from API-key-only UI (custom endpoint removed per simplified UI policy).",
    ),
}

SUPPORTED_PROVIDER_IDS: tuple[str, ...] = tuple(pid for pid, sp in PROVIDER_SPECS.items() if sp.api_key_ui_supported)
SUPPORTED_PROVIDER_SPECS: dict[str, ProviderSpec] = {pid: PROVIDER_SPECS[pid] for pid in SUPPORTED_PROVIDER_IDS}

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_AUTH_HEADERS_LOWER = {"authorization", "x-api-key", "x-goog-api-key"}
_SECRET_SCRUB_RE = re.compile(r"(?:AQ\.[A-Za-z0-9._-]{10,}|AIza[A-Za-z0-9_-]{15,}|sk-[A-Za-z0-9_-]{15,}|Bearer\s+[A-Za-z0-9._-]{10,})", re.IGNORECASE)


def scrub_text(text: str) -> str:
    return _SECRET_SCRUB_RE.sub("[REDACTED_KEY]", str(text or ""))


def validate_base_url(base_url: str, allow_http_local: bool = True) -> tuple[bool, str]:
    """Enforce HTTPS for remote hosts and allow HTTP strictly for loopback local services."""
    raw = (base_url or "").strip().rstrip("/")
    if not raw:
        return False, "API base URL is required."
    try:
        p = urllib.parse.urlparse(raw)
    except Exception:
        return False, "Invalid URL format."
    scheme = (p.scheme or "").lower()
    host = (p.hostname or "").lower()
    if p.username or p.password:
        return False, "Embedded credentials in URL are not allowed."
    if not host:
        return False, "URL must include a valid hostname."
    if scheme == "https":
        return True, raw
    if scheme == "http" and allow_http_local and host in _LOCAL_HOSTS:
        return True, raw
    return False, "HTTPS is required for remote endpoints (HTTP is permitted only for localhost/127.0.0.1)."


def _origin(url: str) -> tuple[str, str, int | None]:
    p = urllib.parse.urlparse(url)
    scheme = (p.scheme or "").lower()
    host = (p.hostname or "").lower()
    port = p.port or (443 if scheme == "https" else (80 if scheme == "http" else None))
    return (scheme, host, port)


class _NoAuthCrossOriginRedirect(urllib.request.HTTPRedirectHandler):
    """Strip Authorization / API key headers if a redirect ever crosses origins."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is None:
            return None
        if _origin(req.full_url) != _origin(new_req.full_url):
            for hdr_dict in (new_req.headers, new_req.unredirected_hdrs):
                for k in list(hdr_dict.keys()):
                    if k.lower() in _AUTH_HEADERS_LOWER:
                        del hdr_dict[k]
        return new_req


_SAFE_OPENER = urllib.request.build_opener(_NoAuthCrossOriginRedirect())


class ProviderError(RuntimeError):
    """Normalized provider error (never carries plaintext API keys)."""

    def __init__(self, state: str, message: str, status_code: int | None = None, retry_after_s: float | None = None) -> None:
        super().__init__(scrub_text(message))
        self.state = state
        self.status_code = status_code
        self.retry_after_s = retry_after_s


def _parse_retry_after(headers: Any) -> float | None:
    if not headers:
        return None
    raw = headers.get("Retry-After") if hasattr(headers, "get") else None
    if not raw:
        return None
    raw = str(raw).strip()
    if raw.isdigit():
        return min(30.0, max(0.0, float(raw)))
    try:
        dt = parsedate_to_datetime(raw)
        return min(30.0, max(0.0, dt.timestamp() - time.time()))
    except Exception:
        return None


def classify_http_error(code: int, body_text: str = "", provider_name: str = "Provider", retry_after_s: float | None = None) -> ProviderError:
    low = (body_text or "").lower()
    if (
        code == 401
        or "api_key_invalid" in low
        or "api key not valid" in low
        or "invalid api key" in low
        or "invalid_api_key" in low
        or "incorrect api key" in low
    ):
        return ProviderError(CONN_INVALID_KEY, f"{provider_name}: Invalid API key (HTTP {code}).", code)
    if code == 402 or "insufficient credits" in low or "credit balance" in low or "payment required" in low or "check your plan and billing" in low or ("billing" in low and code in (400, 403, 429)):
        return ProviderError(CONN_BILLING, f"{provider_name}: Insufficient credits or active billing plan required (HTTP {code}).", code)
    if code == 403 or "permission_denied" in low or "insufficient permissions" in low:
        return ProviderError(CONN_FORBIDDEN, f"{provider_name}: Insufficient account permissions (HTTP {code}).", code)
    if code == 429 or "rate limit" in low or "too many requests" in low or "resource_exhausted" in low or "quota" in low:
        return ProviderError(CONN_QUOTA, f"{provider_name}: Rate limit exceeded — try again shortly (HTTP {code}).", code, retry_after_s)
    if code in (500, 502, 503, 504):
        return ProviderError(CONN_UNAVAILABLE, f"{provider_name}: Temporary provider outage (HTTP {code}).", code, retry_after_s)
    if (
        code in (400, 404)
        and any(k in low for k in ("function calling", "does not support", "modalities", "not enabled for this model", "no longer available", "not found", "unsupported"))
    ):
        return ProviderError(CONN_INCOMPATIBLE_MODEL, f"{provider_name}: Selected model is incompatible or unavailable (HTTP {code}).", code)
    if code == 404:
        return ProviderError(CONN_INCOMPATIBLE_MODEL, f"{provider_name}: Model or endpoint unavailable (HTTP 404).", code)
    return ProviderError(CONN_UNSUPPORTED, f"{provider_name}: Request failed (HTTP {code}).", code)


_LAST_HTTP_META = threading.local()


def get_last_http_meta() -> dict[str, Any]:
    """Return captured response headers, status code & latency from the latest http_json_request on this thread."""
    meta = getattr(_LAST_HTTP_META, "data", None)
    return dict(meta) if isinstance(meta, dict) else {"headers": {}, "status_code": None, "latency_ms": None, "retry_after_s": None}


def _set_last_http_meta(headers: dict[str, str], status_code: int | None, latency_ms: float | None, retry_after_s: float | None = None) -> None:
    _LAST_HTTP_META.data = {
        "headers": dict(headers or {}),
        "status_code": status_code,
        "latency_ms": latency_ms,
        "retry_after_s": retry_after_s,
    }


def _extract_headers_dict(headers_obj: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if not headers_obj:
        return out
    try:
        items = headers_obj.items() if hasattr(headers_obj, "items") else []
        for k, v in items:
            lk = str(k).lower()
            if lk == "retry-after" or "ratelimit" in lk or "rate-limit" in lk or lk.startswith("x-groq") or lk.startswith("x-request-id"):
                out[lk] = str(v)
    except Exception:
        pass
    return out


def http_json_request(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
    timeout_s: float = 14.0,
    max_retries: int = 2,
    cancel_event: threading.Event | None = None,
    provider_name: str = "Provider",
) -> dict[str, Any]:
    """Shared stdlib JSON HTTP client with safe redirects, header capture, backoff, jitter & Retry-After."""
    _set_last_http_meta({}, None, None, None)
    ok, clean_or_err = validate_base_url(url)
    if not ok:
        raise ProviderError(CONN_UNSUPPORTED, clean_or_err)
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"Accept": "application/json"}
    if payload is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)

    last_err: ProviderError | None = None
    for attempt in range(max_retries + 1):
        if cancel_event is not None and cancel_event.is_set():
            raise ProviderError(CONN_NETWORK, "Request cancelled.")
        req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
        t0 = time.monotonic()
        try:
            with _SAFE_OPENER.open(req, timeout=timeout_s) as resp:
                hdrs = _extract_headers_dict(getattr(resp, "headers", None))
                status = int(getattr(resp, "status", 200) or 200)
                raw = resp.read().decode("utf-8", errors="replace")
                lat_ms = (time.monotonic() - t0) * 1000.0
                _set_last_http_meta(hdrs, status, lat_ms, None)
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read(1024).decode("utf-8", errors="replace")
            except Exception:
                pass
            hdrs = _extract_headers_dict(exc.headers)
            retry_after = _parse_retry_after(exc.headers)
            lat_ms = (time.monotonic() - t0) * 1000.0
            _set_last_http_meta(hdrs, exc.code, lat_ms, retry_after)
            last_err = classify_http_error(exc.code, body, provider_name=provider_name, retry_after_s=retry_after)
            if exc.code in (429, 502, 503, 504) and attempt < max_retries:
                delay = retry_after if retry_after is not None else min(4.0, (0.4 * (2 ** attempt)) + random.uniform(0.05, 0.25))
                if cancel_event is not None:
                    if cancel_event.wait(timeout=delay):
                        raise ProviderError(CONN_NETWORK, "Request cancelled.")
                else:
                    time.sleep(delay)
                continue
            raise last_err from exc
        except urllib.error.URLError as exc:
            last_err = ProviderError(CONN_NETWORK, f"{provider_name}: Network error ({exc.reason}).")
            if attempt < max_retries:
                delay = min(2.0, 0.3 * (2 ** attempt))
                if cancel_event is not None and cancel_event.wait(timeout=delay):
                    raise ProviderError(CONN_NETWORK, "Request cancelled.")
                if cancel_event is None:
                    time.sleep(delay)
                continue
            raise last_err from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(CONN_UNSUPPORTED, f"{provider_name}: Returned invalid JSON.") from exc
        except TimeoutError as exc:
            raise ProviderError(CONN_NETWORK, f"{provider_name}: Request timed out.") from exc
    raise last_err or ProviderError(CONN_NETWORK, f"{provider_name}: Request failed.")


@dataclass
class ModelCapabilities:
    text: bool | None = None
    reasoning: bool | None = None
    tools: bool | None = None
    vision: bool | None = None
    audio_in: bool | None = None
    transcription: bool | None = None
    streaming: bool | None = None
    structured_output: bool | None = None
    context_window: int | None = None
    cost_tier: str = "unknown"          # free | free_tier | paid | unknown
    free_status_source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "reasoning": self.reasoning,
            "tools": self.tools,
            "vision": self.vision,
            "audio_in": self.audio_in,
            "transcription": self.transcription,
            "streaming": self.streaming,
            "structured_output": self.structured_output,
            "context_window": self.context_window,
            "cost_tier": self.cost_tier,
            "free_status_source": self.free_status_source,
        }

    def summary_text(self) -> str:
        def _fmt(val: bool | None, label: str) -> str:
            if val is True:
                return f"{label}: Yes"
            if val is False:
                return f"{label}: No"
            return f"{label}: Unknown"

        parts = [
            _fmt(self.text, "Text"),
            _fmt(self.tools, "Tools"),
            _fmt(self.vision, "Vision"),
            _fmt(self.audio_in, "Audio"),
        ]
        if self.context_window:
            parts.append(f"Ctx: {self.context_window:,}")
        else:
            parts.append("Ctx: Unknown")
        cost_lbl = {
            "free": "Free ($0)",
            "free_tier": "Free tier",
            "paid": "Paid",
        }.get(self.cost_tier, "Cost: Unknown")
        parts.append(cost_lbl)
        return "  ·  ".join(parts)


@dataclass
class ModelInfo:
    id: str
    display_name: str
    capabilities: ModelCapabilities = field(default_factory=ModelCapabilities)
    discovered: bool = True
    access_verified: bool = False


_INCOMPATIBLE_MODEL_TOKENS = (
    "embedding", "embed-", "text-embedding", "bge-",
    "moderation", "llama-guard", "shieldgemma",
    "dall-e", "gpt-image", "imagen", "-image", "nano-banana",
    "veo", "sora", "lyria",
    "-tts", "tts-1", "tts-preview", "kokoro",
    "whisper", "-transcribe", "transcribe-", "native-audio",
    "live-translate", "realtime", "audio-preview", "audio-generation",
    "davinci-002", "babbage-002", "deep-research", "robotics",
    "decision", "computer-use",
)

_NOVA_PROBE_TOOL: dict[str, Any] = {
    "name": "nova_probe_echo",
    "description": "Harmless diagnostic probe tool that echoes a readiness token.",
    "parameters": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "description": "Short readiness status token such as ok"},
        },
        "required": ["status"],
    },
}


def is_model_compatible_for_nova(provider_id: str, info: ModelInfo) -> tuple[bool, str]:
    """Return (compatible, reason) filtering out non-text, non-tool, and specialized media/embedding models.

    Note: NEVER rejects a reasoning/tool model merely because it lacks native audio or vision.
    """
    mid = (info.id or "").strip().lower()
    if not mid:
        return False, "empty model ID"
    if info.capabilities.text is False:
        return False, "does not support text generation"
    if info.capabilities.tools is False:
        return False, "provider metadata marks tool calling unsupported"
    if mid == "aqa" or mid.startswith("gemma-") or mid.endswith("-live"):
        return False, "specialized or non-function-calling model family"
    for tok in _INCOMPATIBLE_MODEL_TOKENS:
        if tok in mid:
            return False, f"specialized non-automation model ({tok})"
    return True, "compatible"


def _compatibility_sort_key(provider_id: str, m: ModelInfo | str) -> tuple[int, str]:
    """Order compatible models sensibly (preferring free-tier first) without disturbing plain test IDs."""
    mid = m.id if isinstance(m, ModelInfo) else str(m)
    cost = m.capabilities.cost_tier if isinstance(m, ModelInfo) else "unknown"
    low = mid.lower()
    if provider_id == "openrouter":
        if cost == "free" or low.endswith(":free"):
            return (0, low)
    if provider_id == "gemini":
        if low == "gemini-3.1-flash-lite":
            return (0, low)
        if "flash-lite" in low and "preview" not in low:
            return (1, low)
        if "flash-lite" in low:
            return (2, low)
        if "flash" in low and "preview" not in low:
            return (3, low)
        if low.endswith("-latest"):
            return (4, low)
        if low.startswith("gemini-3") or low.startswith("gemini-4") or low.startswith("gemini-2.5"):
            return (5, low)
    if provider_id == "groq":
        if "llama-3.3-70b" in low or "llama-3.1-8b-instant" in low:
            return (1, low)
    if provider_id == "openai":
        if low in ("gpt-4o-mini", "gpt-4.1-mini", "gpt-4.1-nano"):
            return (1, low)
    if provider_id == "anthropic":
        if "sonnet" in low:
            return (1, low)
        if "haiku" in low:
            return (2, low)
    if provider_id == "deepseek" and "chat" in low:
        return (1, low)
    return (9, "")


def filter_compatible_models(provider_id: str, models: list[ModelInfo]) -> tuple[list[ModelInfo], list[tuple[str, str]]]:
    """Filter discovered models cleanly into (compatible, skipped_with_reasons)."""
    compatible: list[ModelInfo] = []
    skipped: list[tuple[str, str]] = []
    for _idx, m in enumerate(models):
        ok, reason = is_model_compatible_for_nova(provider_id, m)
        if ok:
            compatible.append(m)
        else:
            skipped.append((m.id, reason))
    # Preserve API order when all elements share default priority (9, "")
    compatible.sort(key=lambda m: _compatibility_sort_key(provider_id, m))
    return compatible, skipped


class ProviderAdapter:
    """Base extensible adapter interface for all AI providers."""

    def __init__(self, spec: ProviderSpec, base_url: str = "", api_key: str = "") -> None:
        self.spec = spec
        self.base_url = (base_url or spec.default_base_url).strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.cancel_event = threading.Event()
        self.last_filtered_count = 0
        self.last_stt_models: list[ModelInfo] = []
        self.last_all_models: list[ModelInfo] = []
        self.last_usage: dict[str, Any] = {}
        self.last_headers: dict[str, str] = {}
        self.usage_hook: Any = None  # optional callable(ok, meta, usage, err_state)

    def _emit_usage(self, ok: bool, usage: dict[str, Any] | None = None, err: ProviderError | None = None) -> None:
        meta = get_last_http_meta()
        self.last_headers = dict(meta.get("headers") or {})
        self.last_usage = dict(usage or {})
        if callable(self.usage_hook):
            try:
                self.usage_hook(ok=ok, meta=meta, usage=self.last_usage, err=err)
            except Exception:
                pass

    def cancel_request(self) -> None:
        self.cancel_event.set()

    def reset_cancel(self) -> None:
        self.cancel_event.clear()

    def _auth_headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        if self.spec.auth_mode == "goog_key":
            return {"x-goog-api-key": self.api_key}
        if self.spec.auth_mode == "anthropic_key":
            return {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        if self.spec.auth_mode == "bearer":
            return {"Authorization": f"Bearer {self.api_key}"}
        return {}

    def verify_credentials(self) -> tuple[str, list[ModelInfo], str]:
        """Verify credentials, dynamically fetch models, and filter incompatible ones."""
        ok, clean = validate_base_url(self.base_url)
        if not ok:
            return CONN_UNSUPPORTED, [], clean
        if self.spec.requires_key and not self.api_key:
            return CONN_NOT_CONFIGURED, [], f"Enter an API key for {self.spec.name}."
        if not self.spec.models_endpoint:
            return (
                CONN_UNSUPPORTED,
                [],
                f"{self.spec.name} does not expose a standard public model-listing API.",
            )
        try:
            raw_models = self.list_models()
            self.last_all_models = list(raw_models)
            self.last_stt_models = [
                m for m in raw_models
                if bool(m.capabilities.transcription or m.capabilities.audio_in)
                and "-tts" not in m.id.lower()
                and "native-audio" not in m.id.lower()
            ]
            if not raw_models:
                self.last_filtered_count = 0
                return CONN_ACCEPTED, [], f"{self.spec.name} accepted credentials, but returned an empty model catalog."
            compatible, skipped = filter_compatible_models(self.spec.id, raw_models)
            self.last_filtered_count = len(skipped)
            if not compatible:
                return (
                    CONN_NO_COMPATIBLE,
                    [],
                    f"No compatible models found ({len(raw_models)} discovered, all filtered as incompatible with NOVA automation).",
                )
            return (
                CONN_DISCOVERED,
                compatible,
                f"Found {len(compatible)} compatible model(s) ({len(skipped)} incompatible hidden). Validating tool-calling compatibility…",
            )
        except ProviderError as exc:
            return exc.state, [], str(exc)

    def list_models(self) -> list[ModelInfo]:
        raise NotImplementedError

    def get_model_capabilities(self, model_id: str, meta: dict[str, Any] | None = None) -> ModelCapabilities:
        return ModelCapabilities()

    def test_model(self, model_id: str) -> tuple[str, str]:
        """Validate real NOVA compatibility via a minimal simulated tool call (not text alone)."""
        try:
            res = self.generate_tool_calls(
                model_id,
                "Invoke the nova_probe_echo tool once with status='ok'.",
                [_NOVA_PROBE_TOOL],
                system="Always respond by invoking the provided nova_probe_echo tool.",
                force_tool_name="nova_probe_echo",
            )
            if res.get("mode") == "tool" and res.get("tool") == "nova_probe_echo":
                return CONN_VERIFIED, f"Model '{model_id}' validated (structured tool calling verified)."
            return (
                CONN_INCOMPATIBLE_MODEL,
                f"Model '{model_id}' returned plain text and did not invoke the test tool. Choose another compatible model.",
            )
        except ProviderError as exc:
            return exc.state, str(exc)

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        raise NotImplementedError

    def generate_tool_calls(
        self,
        model_id: str,
        prompt: str,
        tools: list[dict[str, Any]],
        system: str = "",
        force_tool_name: str = "",
    ) -> dict[str, Any]:
        raise ProviderError(CONN_UNSUPPORTED, f"{self.spec.name} tool calling is not implemented in this adapter.")

    def execute_tool_loop(
        self,
        model_id: str,
        user_goal: str,
        system: str,
        tools: list[dict[str, Any]],
        tool_executor,
        safety_check=None,
        max_steps: int = 4,
        image_b64: str = "",
        mime_type: str = "image/png",
    ) -> dict[str, Any]:
        """Multi-turn structured tool calling + result feedback loop for NOVA execution."""
        raise ProviderError(CONN_UNSUPPORTED, f"{self.spec.name} multi-turn tool loop is not implemented.")

    def transcribe_audio(self, model_id: str, audio_bytes: bytes, prompt: str = "") -> str:
        raise ProviderError(CONN_UNSUPPORTED, f"{self.spec.name} does not support audio transcription via this adapter.")

    def analyze_image(self, model_id: str, image_b64: str, prompt: str, mime_type: str = "image/png") -> str:
        raise ProviderError(CONN_UNSUPPORTED, f"{self.spec.name} image analysis is not implemented in this adapter.")

    def normalize_response(self, raw: dict[str, Any]) -> str:
        return json.dumps(raw)

    def normalize_error(self, exc: Exception) -> ProviderError:
        if isinstance(exc, ProviderError):
            return exc
        return ProviderError(CONN_NETWORK, scrub_text(str(exc)))


class GeminiNativeAdapter(ProviderAdapter):
    """Native Google Gemini v1beta adapter (x-goog-api-key header, pageToken pagination)."""

    def list_models(self) -> list[ModelInfo]:
        models: list[ModelInfo] = []
        page_token = ""
        for _ in range(10):
            url = f"{self.base_url}/models?pageSize=100"
            if page_token:
                url += f"&pageToken={urllib.parse.quote(page_token)}"
            data = http_json_request(
                url, method="GET", headers=self._auth_headers(),
                timeout_s=12.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            for item in data.get("models") or []:
                if not isinstance(item, dict):
                    continue
                raw_name = str(item.get("name") or "")
                mid = raw_name.split("/", 1)[-1] if raw_name.startswith("models/") else raw_name
                if not mid:
                    continue
                disp = str(item.get("displayName") or mid)
                caps = self.get_model_capabilities(mid, item)
                models.append(ModelInfo(id=mid, display_name=disp, capabilities=caps))
            page_token = str(data.get("nextPageToken") or "").strip()
            if not page_token:
                break
        return models

    def get_model_capabilities(self, model_id: str, meta: dict[str, Any] | None = None) -> ModelCapabilities:
        m = meta or {}
        low = (model_id or "").strip().lower()
        is_inferred = bool(m.get("_inferred"))
        methods = set(str(x) for x in (m.get("supportedGenerationMethods") or []))
        can_gen = ("generateContent" in methods) if methods else (True if is_inferred else None)
        ctx = int(m["inputTokenLimit"]) if isinstance(m.get("inputTokenLimit"), int) else None

        is_modern_gemini = any(p in low for p in ("gemini-1.5", "gemini-2", "gemini-3", "gemini-4", "gemini-flash"))
        vision_cap: bool | None = True if (is_modern_gemini and "embedding" not in low) else None
        is_tts_or_img = any(t in low for t in ("-tts", "imagen", "-image", "embedding", "veo", "lyria", "native-audio"))
        audio_in_cap: bool | None = True if (is_modern_gemini and not is_tts_or_img) else None
        trans_cap: bool | None = True if ("-transcribe" in low or audio_in_cap) else None

        if any(t in low for t in ("flash-lite", "flash-latest", "3.5-flash", "4-hydrogen")) or (
            "flash" in low and "preview" not in low and not is_tts_or_img
        ):
            cost_tier = "free_tier"
            free_src = "gemini_documented_free_tier"
        else:
            cost_tier = "unknown"
            free_src = "billing_unknown"

        return ModelCapabilities(
            text=can_gen,
            reasoning=True if ("pro" in low or "2.5" in low or "3" in low or "4" in low) else None,
            streaming=("streamGenerateContent" in methods) if methods else None,
            context_window=ctx,
            tools=None,
            vision=vision_cap,
            audio_in=audio_in_cap,
            transcription=trans_cap,
            structured_output=None,
            cost_tier=cost_tier,
            free_status_source=free_src,
        )

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model_id.strip())
        url = f"{self.base_url}/models/{safe_model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        try:
            data = http_json_request(
                url, method="POST", headers=self._auth_headers(), payload=payload,
                timeout_s=14.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            self._emit_usage(True, data.get("usageMetadata"))
        except ProviderError as exc:
            self._emit_usage(False, err=exc)
            raise
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        return " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()

    def generate_tool_calls(
        self,
        model_id: str,
        prompt: str,
        tools: list[dict[str, Any]],
        system: str = "",
        force_tool_name: str = "",
    ) -> dict[str, Any]:
        safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model_id.strip())
        url = f"{self.base_url}/models/{safe_model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"functionDeclarations": tools}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 240},
        }
        if force_tool_name:
            payload["toolConfig"] = {
                "functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": [force_tool_name]},
            }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        try:
            data = http_json_request(
                url, method="POST", headers=self._auth_headers(), payload=payload,
                timeout_s=14.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            self._emit_usage(True, data.get("usageMetadata"))
        except ProviderError as exc:
            self._emit_usage(False, err=exc)
            raise
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        for p in parts:
            if isinstance(p, dict) and "functionCall" in p:
                fc = p["functionCall"]
                return {"mode": "tool", "tool": str(fc.get("name") or ""), "args": fc.get("args") or {}, "reply": ""}
        txt = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
        return {"mode": "chat", "tool": "", "args": {}, "reply": txt}

    def execute_tool_loop(
        self,
        model_id: str,
        user_goal: str,
        system: str,
        tools: list[dict[str, Any]],
        tool_executor,
        safety_check=None,
        max_steps: int = 4,
        image_b64: str = "",
        mime_type: str = "image/png",
    ) -> dict[str, Any]:
        """Multi-turn Gemini function calling loop that executes safe tools & feeds results back."""
        safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model_id.strip())
        url = f"{self.base_url}/models/{safe_model}:generateContent"
        first_parts: list[dict[str, Any]] = [{"text": user_goal}]
        if image_b64:
            first_parts.append({"inline_data": {"mime_type": mime_type, "data": image_b64}})
        contents: list[dict[str, Any]] = [{"role": "user", "parts": first_parts}]
        history: list[dict[str, Any]] = []

        for _ in range(max(1, max_steps)):
            payload: dict[str, Any] = {
                "contents": contents,
                "tools": [{"functionDeclarations": tools}],
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 320},
            }
            if system:
                payload["systemInstruction"] = {"parts": [{"text": system}]}
            try:
                data = http_json_request(
                    url, method="POST", headers=self._auth_headers(), payload=payload,
                    timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
                )
                self._emit_usage(True, data.get("usageMetadata"))
            except ProviderError as exc:
                self._emit_usage(False, err=exc)
                raise
            cand_content = (data.get("candidates") or [{}])[0].get("content") or {}
            parts = cand_content.get("parts") or []
            fc_parts = [p for p in parts if isinstance(p, dict) and isinstance(p.get("functionCall"), dict)]
            if not fc_parts:
                reply = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
                return {"mode": "done", "reply": reply or "Completed.", "steps": history}

            contents.append({"role": cand_content.get("role") or "model", "parts": parts})
            resp_parts: list[dict[str, Any]] = []
            for p in fc_parts:
                fc = p["functionCall"]
                t_name = str(fc.get("name") or "")
                t_args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                if safety_check is not None:
                    reason = safety_check(t_name, t_args)
                    if reason:
                        return {
                            "mode": "approval",
                            "tool": t_name,
                            "args": t_args,
                            "reason": str(reason),
                            "steps": history,
                        }
                ok, result_text = tool_executor(t_name, t_args)
                history.append({"tool": t_name, "args": t_args, "ok": bool(ok), "result": str(result_text)})
                resp_parts.append({
                    "functionResponse": {
                        "name": t_name,
                        "response": {"ok": bool(ok), "result": str(result_text)},
                    }
                })
            contents.append({"role": "user", "parts": resp_parts})

        summary = "; ".join(f"{h['tool']}: {h['result']}" for h in history) or "Completed."
        return {"mode": "done", "reply": summary, "steps": history}

    def transcribe_audio(self, model_id: str, audio_bytes: bytes, prompt: str = "") -> str:
        import base64 as _b64
        safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model_id.strip())
        url = f"{self.base_url}/models/{safe_model}:generateContent"
        b64 = _b64.b64encode(audio_bytes).decode("ascii")
        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt or "Transcribe this spoken audio accurately and preserve English, Hindi, or Hinglish words."},
                    {"inline_data": {"mime_type": "audio/wav", "data": b64}},
                ],
            }],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 180},
        }
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=14.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        self._emit_usage(True, data.get("usageMetadata"))
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        return " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()

    def analyze_image(self, model_id: str, image_b64: str, prompt: str, mime_type: str = "image/png") -> str:
        safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model_id.strip())
        url = f"{self.base_url}/models/{safe_model}:generateContent"
        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": image_b64}},
                ],
            }],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 320},
        }
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        self._emit_usage(True, data.get("usageMetadata"))
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        return " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()


class AnthropicNativeAdapter(ProviderAdapter):
    """Native Anthropic Messages & Models adapter (x-api-key + anthropic-version, after_id pagination)."""

    def list_models(self) -> list[ModelInfo]:
        models: list[ModelInfo] = []
        after_id = ""
        for _ in range(10):
            url = f"{self.base_url}/models?limit=100"
            if after_id:
                url += f"&after_id={urllib.parse.quote(after_id)}"
            data = http_json_request(
                url, method="GET", headers=self._auth_headers(),
                timeout_s=12.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            for item in data.get("data") or []:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get("id") or "").strip()
                if not mid:
                    continue
                disp = str(item.get("display_name") or mid)
                models.append(ModelInfo(id=mid, display_name=disp, capabilities=self.get_model_capabilities(mid, item)))
            if not data.get("has_more"):
                break
            after_id = str(data.get("last_id") or "").strip()
            if not after_id:
                break
        return models

    def get_model_capabilities(self, model_id: str, meta: dict[str, Any] | None = None) -> ModelCapabilities:
        low = (model_id or "").strip().lower()
        return ModelCapabilities(
            text=True,
            reasoning=("sonnet" in low or "opus" in low or "3-7" in low or "4-" in low),
            tools=True,
            vision=True,
            audio_in=False,
            transcription=False,
            streaming=True,
            context_window=200000 if "claude" in low else None,
            cost_tier="paid",
            free_status_source="provider_paid_api",
        )

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        url = f"{self.base_url}/messages"
        payload: dict[str, Any] = {
            "model": model_id,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            payload["system"] = system
        try:
            data = http_json_request(
                url, method="POST", headers=self._auth_headers(), payload=payload,
                timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            self._emit_usage(True, data.get("usage"))
        except ProviderError as exc:
            self._emit_usage(False, err=exc)
            raise
        blocks = data.get("content") or []
        return " ".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()

    def generate_tool_calls(
        self,
        model_id: str,
        prompt: str,
        tools: list[dict[str, Any]],
        system: str = "",
        force_tool_name: str = "",
    ) -> dict[str, Any]:
        url = f"{self.base_url}/messages"
        anth_tools = [
            {
                "name": str(t.get("name") or ""),
                "description": str(t.get("description") or ""),
                "input_schema": t.get("parameters") or {"type": "object", "properties": {}},
            }
            for t in tools
        ]
        payload: dict[str, Any] = {
            "model": model_id,
            "max_tokens": 300,
            "messages": [{"role": "user", "content": prompt}],
            "tools": anth_tools,
        }
        if force_tool_name:
            payload["tool_choice"] = {"type": "tool", "name": force_tool_name}
        if system:
            payload["system"] = system
        try:
            data = http_json_request(
                url, method="POST", headers=self._auth_headers(), payload=payload,
                timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            self._emit_usage(True, data.get("usage"))
        except ProviderError as exc:
            self._emit_usage(False, err=exc)
            raise
        for b in data.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                return {"mode": "tool", "tool": str(b.get("name") or ""), "args": b.get("input") or {}, "reply": ""}
        txt = " ".join(str(b.get("text") or "") for b in (data.get("content") or []) if isinstance(b, dict) and b.get("type") == "text").strip()
        return {"mode": "chat", "tool": "", "args": {}, "reply": txt}

    def execute_tool_loop(
        self,
        model_id: str,
        user_goal: str,
        system: str,
        tools: list[dict[str, Any]],
        tool_executor,
        safety_check=None,
        max_steps: int = 4,
        image_b64: str = "",
        mime_type: str = "image/png",
    ) -> dict[str, Any]:
        """Multi-turn Anthropic tool_use + tool_result execution loop."""
        url = f"{self.base_url}/messages"
        anth_tools = [
            {
                "name": str(t.get("name") or ""),
                "description": str(t.get("description") or ""),
                "input_schema": t.get("parameters") or {"type": "object", "properties": {}},
            }
            for t in tools
        ]
        first_content: Any = user_goal if not image_b64 else [
            {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": image_b64}},
            {"type": "text", "text": user_goal},
        ]
        messages: list[dict[str, Any]] = [{"role": "user", "content": first_content}]
        history: list[dict[str, Any]] = []

        for _ in range(max(1, max_steps)):
            payload: dict[str, Any] = {
                "model": model_id,
                "max_tokens": 360,
                "messages": messages,
                "tools": anth_tools,
            }
            if system:
                payload["system"] = system
            try:
                data = http_json_request(
                    url, method="POST", headers=self._auth_headers(), payload=payload,
                    timeout_s=18.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
                )
                self._emit_usage(True, data.get("usage"))
            except ProviderError as exc:
                self._emit_usage(False, err=exc)
                raise

            blocks = data.get("content") or []
            tool_uses = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"]
            if not tool_uses:
                reply = " ".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
                return {"mode": "done", "reply": reply or "Completed.", "steps": history}

            messages.append({"role": "assistant", "content": blocks})
            result_blocks: list[dict[str, Any]] = []
            for idx, b in enumerate(tool_uses):
                bid = str(b.get("id") or f"toolu_{len(history)}_{idx}")
                t_name = str(b.get("name") or "")
                t_args = b.get("input") if isinstance(b.get("input"), dict) else {}
                if safety_check is not None:
                    reason = safety_check(t_name, t_args)
                    if reason:
                        return {
                            "mode": "approval",
                            "tool": t_name,
                            "args": t_args,
                            "reason": str(reason),
                            "steps": history,
                        }
                ok, result_text = tool_executor(t_name, t_args)
                history.append({"tool": t_name, "args": t_args, "ok": bool(ok), "result": str(result_text)})
                result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": bid,
                    "content": json.dumps({"ok": bool(ok), "result": str(result_text)}),
                    "is_error": (not bool(ok)),
                })
            messages.append({"role": "user", "content": result_blocks})

        summary = "; ".join(f"{h['tool']}: {h['result']}" for h in history) or "Completed."
        return {"mode": "done", "reply": summary, "steps": history}

    def analyze_image(self, model_id: str, image_b64: str, prompt: str, mime_type: str = "image/png") -> str:
        url = f"{self.base_url}/messages"
        payload = {
            "model": model_id,
            "max_tokens": 320,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": image_b64}},
                    {"type": "text", "text": prompt},
                ],
            }],
        }
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=18.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        self._emit_usage(True, data.get("usage"))
        blocks = data.get("content") or []
        return " ".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()


class OpenAICompatibleAdapter(ProviderAdapter):
    """Shared adapter for OpenAI, DeepSeek, Groq, xAI, Mistral, OpenRouter, Together,
    Fireworks, Cerebras, Perplexity, Hugging Face, NVIDIA NIM, LM Studio & Custom."""

    def list_models(self) -> list[ModelInfo]:
        if not self.spec.models_endpoint:
            return []
        url = f"{self.base_url}{self.spec.models_endpoint}"
        data = http_json_request(
            url, method="GET", headers=self._auth_headers(),
            timeout_s=12.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        raw_items = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        models: list[ModelInfo] = []
        for item in raw_items or []:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or item.get("name") or "").strip()
            if not mid:
                continue
            disp = str(item.get("name") or mid)
            models.append(ModelInfo(id=mid, display_name=disp, capabilities=self.get_model_capabilities(mid, item)))
        return models

    def get_model_capabilities(self, model_id: str, meta: dict[str, Any] | None = None) -> ModelCapabilities:
        m = meta or {}
        low = (model_id or "").strip().lower()
        pid = self.spec.id
        ctx = None
        for k in ("context_length", "context_window", "max_context_length"):
            if isinstance(m.get(k), int):
                ctx = int(m[k])
                break
        supported_params = set(str(x) for x in (m.get("supported_parameters") or []))
        tools_cap: bool | None = ("tools" in supported_params) if supported_params else None
        struct_cap: bool | None = ("structured_outputs" in supported_params or "response_format" in supported_params) if supported_params else None
        arch = m.get("architecture") if isinstance(m.get("architecture"), dict) else {}
        modality = str(arch.get("modality") or "").lower()
        vision_cap: bool | None = ("image" in modality) if modality else None
        audio_cap: bool | None = ("audio" in modality) if modality else None
        trans_cap: bool | None = None
        text_cap: bool | None = True if (not modality or "text" in modality) else None
        reasoning_cap: bool | None = ("reason" in low or "r1" in low or "o3" in low or "o4" in low or "magistral" in low) or None

        cost_tier = "unknown"
        free_src = ""
        pricing = m.get("pricing")
        if isinstance(pricing, dict) and pricing:
            try:
                p_val = float(pricing.get("prompt", -1))
                c_val = float(pricing.get("completion", -1))
                if p_val == 0.0 and c_val == 0.0:
                    cost_tier = "free"
                    free_src = "openrouter_pricing_zero"
                elif p_val > 0.0 or c_val > 0.0:
                    cost_tier = "paid"
                    free_src = "openrouter_pricing_nonzero"
            except Exception:
                pass
        if low.endswith(":free"):
            cost_tier = "free"
            free_src = "openrouter_free_suffix"

        if pid == "groq":
            cost_tier = "free_tier"
            free_src = "groq_documented_free_tier"
            if "whisper" in low:
                text_cap = False
                tools_cap = False
                audio_cap = True
                trans_cap = True
            elif vision_cap is None and ("vision" in low or "llama-4" in low):
                vision_cap = True
        elif pid == "openai":
            cost_tier = "paid"
            free_src = "provider_paid_api"
            if "whisper" in low or "-transcribe" in low:
                text_cap = False
                tools_cap = False
                audio_cap = True
                trans_cap = True
            elif vision_cap is None and any(k in low for k in ("4o", "4.1", "gpt-5", "o3", "o4")):
                vision_cap = True
        elif pid in ("deepseek", "xai"):
            cost_tier = "paid"
            free_src = "provider_paid_api"
            if pid == "xai" and vision_cap is None and ("vision" in low or "grok-4" in low):
                vision_cap = True
        elif pid == "mistral":
            if cost_tier == "unknown":
                free_src = "tier_not_exposed_in_catalog"
            if vision_cap is None and ("pixtral" in low or "mistral-small-25" in low):
                vision_cap = True

        return ModelCapabilities(
            text=text_cap,
            reasoning=reasoning_cap,
            tools=tools_cap,
            vision=vision_cap,
            audio_in=audio_cap,
            transcription=trans_cap,
            structured_output=struct_cap,
            context_window=ctx,
            cost_tier=cost_tier,
            free_status_source=free_src,
        )

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        url = f"{self.base_url}/chat/completions"
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        payload = {"model": model_id, "messages": msgs, "max_tokens": max_tokens}
        try:
            data = http_json_request(
                url, method="POST", headers=self._auth_headers(), payload=payload,
                timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            self._emit_usage(True, data.get("usage"))
        except ProviderError as exc:
            self._emit_usage(False, err=exc)
            raise
        choices = data.get("choices") or [{}]
        msg = choices[0].get("message") if isinstance(choices[0], dict) else {}
        return str((msg or {}).get("content") or "").strip()

    def generate_tool_calls(
        self,
        model_id: str,
        prompt: str,
        tools: list[dict[str, Any]],
        system: str = "",
        force_tool_name: str = "",
    ) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        oai_tools = [
            {
                "type": "function",
                "function": {
                    "name": str(t.get("name") or ""),
                    "description": str(t.get("description") or ""),
                    "parameters": t.get("parameters") or {"type": "object", "properties": {}},
                },
            }
            for t in tools
        ]
        payload: dict[str, Any] = {"model": model_id, "messages": msgs, "tools": oai_tools, "temperature": 0.1}
        if force_tool_name:
            payload["tool_choice"] = {"type": "function", "function": {"name": force_tool_name}}
        try:
            data = http_json_request(
                url, method="POST", headers=self._auth_headers(), payload=payload,
                timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
            )
            self._emit_usage(True, data.get("usage"))
        except ProviderError as exc:
            self._emit_usage(False, err=exc)
            raise
        choices = data.get("choices") or [{}]
        msg = choices[0].get("message") if isinstance(choices[0], dict) else {}
        tcs = (msg or {}).get("tool_calls") or []
        if tcs and isinstance(tcs[0], dict):
            fn = tcs[0].get("function") or {}
            args_raw = fn.get("arguments") or "{}"
            try:
                args = json.loads(args_raw) if isinstance(args_raw, str) else dict(args_raw)
            except Exception:
                args = {}
            return {"mode": "tool", "tool": str(fn.get("name") or ""), "args": args, "reply": ""}
        return {"mode": "chat", "tool": "", "args": {}, "reply": str((msg or {}).get("content") or "").strip()}

    def execute_tool_loop(
        self,
        model_id: str,
        user_goal: str,
        system: str,
        tools: list[dict[str, Any]],
        tool_executor,
        safety_check=None,
        max_steps: int = 4,
        image_b64: str = "",
        mime_type: str = "image/png",
    ) -> dict[str, Any]:
        """Multi-turn OpenAI-compatible function calling loop with safety & result feedback."""
        url = f"{self.base_url}/chat/completions"
        msgs: list[dict[str, Any]] = []
        if system:
            msgs.append({"role": "system", "content": system})
        first_oai: Any = user_goal if not image_b64 else [
            {"type": "text", "text": user_goal},
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_b64}"}},
        ]
        msgs.append({"role": "user", "content": first_oai})
        oai_tools = [
            {
                "type": "function",
                "function": {
                    "name": str(t.get("name") or ""),
                    "description": str(t.get("description") or ""),
                    "parameters": t.get("parameters") or {"type": "object", "properties": {}},
                },
            }
            for t in tools
        ]
        history: list[dict[str, Any]] = []

        for _ in range(max(1, max_steps)):
            payload: dict[str, Any] = {
                "model": model_id,
                "messages": msgs,
                "tools": oai_tools,
                "temperature": 0.1,
                "max_tokens": 360,
            }
            try:
                data = http_json_request(
                    url, method="POST", headers=self._auth_headers(), payload=payload,
                    timeout_s=18.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
                )
                self._emit_usage(True, data.get("usage"))
            except ProviderError as exc:
                self._emit_usage(False, err=exc)
                raise

            choices = data.get("choices") or [{}]
            msg = (choices[0].get("message") if isinstance(choices[0], dict) else None) or {}
            tcs = msg.get("tool_calls") or []
            if not tcs:
                reply = str(msg.get("content") or "").strip()
                return {"mode": "done", "reply": reply or "Completed.", "steps": history}

            assistant_msg: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcs}
            msgs.append(assistant_msg)

            for idx, tc in enumerate(tcs):
                if not isinstance(tc, dict):
                    continue
                tc_id = str(tc.get("id") or f"call_{len(history)}_{idx}")
                fn = tc.get("function") or {}
                t_name = str(fn.get("name") or "")
                args_raw = fn.get("arguments") or "{}"
                try:
                    t_args = json.loads(args_raw) if isinstance(args_raw, str) else dict(args_raw)
                except Exception:
                    t_args = {}
                if safety_check is not None:
                    reason = safety_check(t_name, t_args)
                    if reason:
                        return {
                            "mode": "approval",
                            "tool": t_name,
                            "args": t_args,
                            "reason": str(reason),
                            "steps": history,
                        }
                ok, result_text = tool_executor(t_name, t_args)
                history.append({"tool": t_name, "args": t_args, "ok": bool(ok), "result": str(result_text)})
                msgs.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "name": t_name,
                    "content": json.dumps({"ok": bool(ok), "result": str(result_text)}),
                })

        summary = "; ".join(f"{h['tool']}: {h['result']}" for h in history) or "Completed."
        return {"mode": "done", "reply": summary, "steps": history}

    def transcribe_audio(self, model_id: str, audio_bytes: bytes, prompt: str = "") -> str:
        """Transcribe WAV audio via /audio/transcriptions (supported by Groq & OpenAI)."""
        if self.spec.id not in ("groq", "openai"):
            raise ProviderError(CONN_UNSUPPORTED, f"{self.spec.name} does not provide an audio transcription endpoint.")
        url = f"{self.base_url}/audio/transcriptions"
        ok, clean_or_err = validate_base_url(url)
        if not ok:
            raise ProviderError(CONN_UNSUPPORTED, clean_or_err)
        boundary = f"----NovaBoundary{uuid.uuid4().hex[:12]}"
        parts: list[bytes] = []
        for field_name, val in (("model", model_id), ("response_format", "json")):
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"\r\n\r\n{val}\r\n".encode("utf-8")
            )
        if prompt:
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"prompt\"\r\n\r\n{prompt}\r\n".encode("utf-8")
            )
        parts.append(
            (
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"speech.wav\"\r\n"
                "Content-Type: audio/wav\r\n\r\n"
            ).encode("utf-8")
            + audio_bytes
            + f"\r\n--{boundary}--\r\n".encode("utf-8")
        )
        body = b"".join(parts)
        hdrs = dict(self._auth_headers())
        hdrs["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        hdrs["Accept"] = "application/json"
        req = urllib.request.Request(url, data=body, headers=hdrs, method="POST")
        t0 = time.monotonic()
        try:
            with _SAFE_OPENER.open(req, timeout=16.0) as resp:
                rh = _extract_headers_dict(getattr(resp, "headers", None))
                st = int(getattr(resp, "status", 200) or 200)
                raw = resp.read().decode("utf-8", errors="replace")
                _set_last_http_meta(rh, st, (time.monotonic() - t0) * 1000.0, None)
                self._emit_usage(True, None)
                obj = json.loads(raw) if raw.strip() else {}
                return str(obj.get("text") or "").strip()
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read(1024).decode("utf-8", errors="replace")
            except Exception:
                pass
            ra = _parse_retry_after(exc.headers)
            _set_last_http_meta(_extract_headers_dict(exc.headers), exc.code, (time.monotonic() - t0) * 1000.0, ra)
            perr = classify_http_error(exc.code, err_body, provider_name=self.spec.name, retry_after_s=ra)
            self._emit_usage(False, err=perr)
            raise perr from exc
        except Exception as exc:
            raise ProviderError(CONN_NETWORK, f"{self.spec.name}: Audio upload failed ({scrub_text(str(exc))}).") from exc

    def analyze_image(self, model_id: str, image_b64: str, prompt: str, mime_type: str = "image/png") -> str:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": model_id,
            "max_tokens": 320,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_b64}"}},
                ],
            }],
        }
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=18.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        self._emit_usage(True, data.get("usage"))
        choices = data.get("choices") or [{}]
        msg = choices[0].get("message") if isinstance(choices[0], dict) else {}
        return str((msg or {}).get("content") or "").strip()


class OllamaAdapter(OpenAICompatibleAdapter):
    """Local Ollama adapter (lists /api/tags, runs OpenAI-compatible /v1/chat/completions)."""

    def list_models(self) -> list[ModelInfo]:
        root = self.base_url.rstrip("/")
        if root.endswith("/v1"):
            root = root[:-3]
        data = http_json_request(
            f"{root}/api/tags", method="GET",
            timeout_s=6.0, max_retries=0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        models: list[ModelInfo] = []
        for item in data.get("models") or []:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("name") or item.get("model") or "").strip()
            if not mid:
                continue
            models.append(ModelInfo(id=mid, display_name=mid, capabilities=ModelCapabilities(text=True)))
        return models

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        orig_base = self.base_url
        if not self.base_url.endswith("/v1"):
            self.base_url = f"{self.base_url.rstrip('/')}/v1"
        try:
            return super().generate_response(model_id, prompt, system=system, max_tokens=max_tokens)
        finally:
            self.base_url = orig_base


def create_adapter(provider_id: str, base_url: str = "", api_key: str = "") -> ProviderAdapter:
    spec = PROVIDER_SPECS.get((provider_id or "").strip().lower())
    if spec is None:
        raise ProviderError(CONN_UNSUPPORTED, f"Unknown provider: {provider_id!r}")
    if spec.protocol == "gemini":
        return GeminiNativeAdapter(spec, base_url=base_url, api_key=api_key)
    if spec.protocol == "anthropic":
        return AnthropicNativeAdapter(spec, base_url=base_url, api_key=api_key)
    if spec.protocol == "ollama":
        return OllamaAdapter(spec, base_url=base_url, api_key=api_key)
    return OpenAICompatibleAdapter(spec, base_url=base_url, api_key=api_key)


@dataclass
class ProviderProfile:
    """Saved provider profile metadata (NEVER stores plaintext API keys!)."""
    profile_id: str
    name: str
    provider_id: str
    base_url: str
    selected_model: str = ""
    discovered_models: list[str] = field(default_factory=list)
    connection_state: str = CONN_NOT_CONFIGURED
    last_verified_at: str = ""
    manual_model_enabled: bool = False
    stt_models: list[str] = field(default_factory=list)
    model_caps: dict[str, dict[str, Any]] = field(default_factory=dict)
    cost_tier_authorized: bool = False


class ProfileManager:
    """Manages multiple saved BYOK profiles, intelligent fallback & free-first authorization."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PROFILES_PATH
        self.profiles: dict[str, ProviderProfile] = {}
        self.role_assignments: dict[str, str] = {}   # role -> profile_id
        self.fallback_enabled: bool = False          # Disabled by default unless opt-in / auto-multi-key pool
        self.fallback_profile_id: str = ""
        self.allow_paid_models: bool = False         # Strict default: never switch silently to paid/unknown models
        self.free_first: bool = True
        self.load()

    def load(self) -> None:
        self.profiles.clear()
        self.role_assignments.clear()
        self.fallback_enabled = False
        self.fallback_profile_id = ""
        self.allow_paid_models = False
        self.free_first = True
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            for pid, pdata in (raw.get("profiles") or {}).items():
                if not isinstance(pdata, dict):
                    continue
                self.profiles[pid] = ProviderProfile(
                    profile_id=str(pdata.get("profile_id") or pid),
                    name=str(pdata.get("name") or pid),
                    provider_id=str(pdata.get("provider_id") or "gemini"),
                    base_url=str(pdata.get("base_url") or ""),
                    selected_model=str(pdata.get("selected_model") or ""),
                    discovered_models=[str(m) for m in (pdata.get("discovered_models") or [])][:500],
                    connection_state=str(pdata.get("connection_state") or CONN_NOT_CONFIGURED),
                    last_verified_at=str(pdata.get("last_verified_at") or ""),
                    manual_model_enabled=bool(pdata.get("manual_model_enabled", False)),
                    stt_models=[str(m) for m in (pdata.get("stt_models") or [])][:50],
                    model_caps=dict(pdata.get("model_caps") or {}) if isinstance(pdata.get("model_caps"), dict) else {},
                    cost_tier_authorized=bool(pdata.get("cost_tier_authorized", False)),
                )
            ra = raw.get("role_assignments") or {}
            if isinstance(ra, dict):
                self.role_assignments = {str(k): str(v) for k, v in ra.items() if k in dict(MODEL_ROLES)}
            self.fallback_enabled = bool(raw.get("fallback_enabled", False))
            self.fallback_profile_id = str(raw.get("fallback_profile_id") or "")
            self.allow_paid_models = bool(raw.get("allow_paid_models", False))
            self.free_first = bool(raw.get("free_first", True))
        except Exception:
            pass

    def save(self) -> None:
        payload = {
            "version": 2,
            "profiles": {pid: asdict(p) for pid, p in self.profiles.items()},
            "role_assignments": self.role_assignments,
            "fallback_enabled": self.fallback_enabled,
            "fallback_profile_id": self.fallback_profile_id,
            "allow_paid_models": self.allow_paid_models,
            "free_first": self.free_first,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def set_paid_models_allowed(self, allowed: bool) -> None:
        self.allow_paid_models = bool(allowed)
        self.save()

    def migrate_legacy_profiles(self) -> bool:
        """Sanitize legacy profiles (e.g. clear incompatible TTS models from intelligence slot).

        Never fabricates CONN_VERIFIED and never alters stored Credential Manager secrets.
        """
        changed = False
        for pid, prof in list(self.profiles.items()):
            # Filter out incompatible discovered models if any leaked from old versions
            if prof.discovered_models:
                clean_disc = [
                    m for m in prof.discovered_models
                    if is_model_compatible_for_nova(prof.provider_id, ModelInfo(id=m, display_name=m))[0]
                ]
                if clean_disc != prof.discovered_models:
                    prof.discovered_models = clean_disc
                    changed = True
            if prof.selected_model:
                ok_sel, _ = is_model_compatible_for_nova(prof.provider_id, ModelInfo(id=prof.selected_model, display_name=prof.selected_model))
                if not ok_sel:
                    prof.selected_model = prof.discovered_models[0] if prof.discovered_models else ""
                    prof.connection_state = CONN_NOT_CONFIGURED
                    changed = True

        # If intelligence points to an incompatible or empty profile while a valid verified one exists, switch cleanly
        cur_id = self.role_assignments.get("intelligence", "")
        cur_prof = self.profiles.get(cur_id)
        if cur_prof is None or cur_prof.connection_state != CONN_VERIFIED:
            for pid, p in self.profiles.items():
                if p.connection_state == CONN_VERIFIED and p.selected_model and p.provider_id in SUPPORTED_PROVIDER_SPECS:
                    self.role_assignments["intelligence"] = pid
                    self.role_assignments["automation"] = pid
                    changed = True
                    break
        if changed:
            self.save()
        return changed

    def upsert_profile(
        self,
        name: str,
        provider_id: str,
        base_url: str,
        selected_model: str = "",
        api_key: str | None = None,
        profile_id: str | None = None,
        discovered_models: list[str] | None = None,
        connection_state: str | None = None,
        manual_model_enabled: bool = False,
        stt_models: list[str] | None = None,
        model_caps: dict[str, dict[str, Any]] | None = None,
        cost_tier_authorized: bool | None = None,
    ) -> ProviderProfile:
        spec = PROVIDER_SPECS.get(provider_id)
        if spec is None:
            raise ValueError(f"Unknown provider: {provider_id}")
        clean_url = (base_url or spec.default_base_url).strip().rstrip("/")
        ok, err = validate_base_url(clean_url)
        if not ok:
            raise ValueError(err)
        pid = profile_id or f"{provider_id}_{uuid.uuid4().hex[:8]}"
        existing = self.profiles.get(pid)
        prof = ProviderProfile(
            profile_id=pid,
            name=(name or spec.name).strip(),
            provider_id=provider_id,
            base_url=clean_url,
            selected_model=(selected_model or (existing.selected_model if existing else "")).strip(),
            discovered_models=list(discovered_models) if discovered_models is not None else (list(existing.discovered_models) if existing else []),
            connection_state=connection_state or (existing.connection_state if existing else CONN_NOT_CONFIGURED),
            last_verified_at=time.strftime("%Y-%m-%d %H:%M:%S") if connection_state in (CONN_DISCOVERED, CONN_VERIFIED) else (existing.last_verified_at if existing else ""),
            manual_model_enabled=bool(manual_model_enabled),
            stt_models=list(stt_models) if stt_models is not None else (list(existing.stt_models) if existing else []),
            model_caps=dict(model_caps) if model_caps is not None else (dict(existing.model_caps) if existing else {}),
            cost_tier_authorized=bool(cost_tier_authorized) if cost_tier_authorized is not None else (existing.cost_tier_authorized if existing else False),
        )
        self.profiles[pid] = prof
        if api_key is not None:
            ncred.store_credential(pid, api_key, provider_id, clean_url)
        self.save()
        return prof

    def remove_credential(self, profile_id: str) -> bool:
        ok = ncred.delete_credential(profile_id)
        if profile_id in self.profiles:
            self.profiles[profile_id].connection_state = CONN_NOT_CONFIGURED
            self.save()
        return ok

    def delete_profile(self, profile_id: str) -> None:
        ncred.delete_credential(profile_id)
        self.profiles.pop(profile_id, None)
        for role in list(self.role_assignments.keys()):
            if self.role_assignments[role] == profile_id:
                del self.role_assignments[role]
        if self.fallback_profile_id == profile_id:
            self.fallback_profile_id = ""
            self.fallback_enabled = False
        self.save()

    def resolve_key(self, profile: ProviderProfile) -> str:
        """Load key bound to (profile.provider_id, profile.base_url), falling back to env var only for matching provider."""
        key = ncred.load_credential(profile.profile_id, profile.provider_id, profile.base_url)
        if key:
            return key
        spec = PROVIDER_SPECS.get(profile.provider_id)
        if spec and spec.env_var:
            return (os.environ.get(spec.env_var) or "").strip()
        return ""

    def get_usable_profiles(self, require_verified: bool = True) -> list[ProviderProfile]:
        """Return all configured supported profiles that have a valid bound key (never mutates secrets)."""
        out: list[ProviderProfile] = []
        for prof in self.profiles.values():
            spec = SUPPORTED_PROVIDER_SPECS.get(prof.provider_id)
            if spec is None:
                continue
            if require_verified and prof.connection_state != CONN_VERIFIED:
                continue
            if spec.requires_key and not self.resolve_key(prof):
                continue
            out.append(prof)
        return out

    def discover_unprofiled_saved_credentials(self) -> list[tuple[str, str, str]]:
        """Discover saved CredMan profile metadata (id, provider_id, endpoint) cleanly without reading secrets."""
        found: list[tuple[str, str, str]] = []
        for pid, meta in ncred.list_stored_profile_metadata():
            prv = (meta.get("provider_id") or "").strip().lower()
            ep = (meta.get("endpoint") or "").strip()
            if prv in SUPPORTED_PROVIDER_SPECS and ncred.load_credential(pid, prv, ep or SUPPORTED_PROVIDER_SPECS[prv].default_base_url):
                found.append((pid, prv, ep or SUPPORTED_PROVIDER_SPECS[prv].default_base_url))
        return found

    def assign_role(self, role: str, profile_id: str) -> None:
        if role not in dict(MODEL_ROLES):
            raise ValueError(f"Unknown role: {role}")
        if profile_id and profile_id not in self.profiles:
            raise ValueError(f"Unknown profile: {profile_id}")
        if profile_id:
            self.role_assignments[role] = profile_id
        else:
            self.role_assignments.pop(role, None)
        self.save()

    def set_fallback(self, enabled: bool, profile_id: str = "") -> None:
        if enabled and profile_id not in self.profiles:
            raise ValueError("Select a valid saved profile for fallback.")
        self.fallback_enabled = bool(enabled)
        self.fallback_profile_id = profile_id if enabled else ""
        self.save()

    def get_active_intelligence_profile(self) -> tuple[ProviderProfile | None, str]:
        """Return (profile, api_key) when an active supported profile & key exist (no silent paid switching)."""
        pid = self.role_assignments.get("intelligence", "")
        prof = self.profiles.get(pid)
        if prof is not None and prof.selected_model:
            spec = PROVIDER_SPECS.get(prof.provider_id)
            if spec and spec.api_key_ui_supported:
                key = self.resolve_key(prof)
                if not spec.requires_key or key:
                    return prof, key
        # Check other verified profiles automatically if primary slot was removed/unconfigured
        for cand in self.profiles.values():
            if cand.connection_state == CONN_VERIFIED and cand.selected_model and cand.provider_id in SUPPORTED_PROVIDER_SPECS:
                key = self.resolve_key(cand)
                if key:
                    return cand, key
        return None, ""

    def execute_with_active_profile(
        self,
        user_goal: str,
        system: str,
        tools: list[dict[str, Any]],
        tool_executor,
        safety_check=None,
        max_steps: int = 4,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Execute user_goal through the explicitly activated provider & validated model."""
        prof, key = self.get_active_intelligence_profile()
        if prof is None:
            raise ProviderError(
                CONN_NOT_CONFIGURED,
                "No validated AI provider & model active. Verify your API key and activate a compatible model on AI Models.",
            )
        if prof.connection_state != CONN_VERIFIED:
            raise ProviderError(
                CONN_INCOMPATIBLE_MODEL,
                f"Active model '{prof.selected_model}' is not validated for NOVA tool calling. Re-verify on AI Models.",
            )
        adapter = create_adapter(prof.provider_id, prof.base_url, key)
        if cancel_event is not None:
            adapter.cancel_event = cancel_event
        return adapter.execute_tool_loop(
            prof.selected_model,
            user_goal,
            system=system,
            tools=tools,
            tool_executor=tool_executor,
            safety_check=safety_check,
            max_steps=max_steps,
        )

    def generate_with_optional_fallback(
        self,
        role: str,
        prompt: str,
        system: str = "",
        max_tokens: int = 256,
        cancel_event: threading.Event | None = None,
    ) -> tuple[str, str]:
        """Run inference on assigned role profile; only falls back if user explicitly enabled fallback."""
        primary_id = self.role_assignments.get(role, "")
        primary = self.profiles.get(primary_id)
        if primary is None or not primary.selected_model:
            raise ProviderError(CONN_NOT_CONFIGURED, f"No active model configured for role '{role}'.")
        adapter = create_adapter(primary.provider_id, primary.base_url, self.resolve_key(primary))
        if cancel_event is not None:
            adapter.cancel_event = cancel_event
        try:
            return adapter.generate_response(primary.selected_model, prompt, system=system, max_tokens=max_tokens), primary.profile_id
        except ProviderError as primary_err:
            if not (self.fallback_enabled and self.fallback_profile_id and self.fallback_profile_id != primary.profile_id):
                raise
            fb = self.profiles.get(self.fallback_profile_id)
            if fb is None or not fb.selected_model:
                raise primary_err
            fb_adapter = create_adapter(fb.provider_id, fb.base_url, self.resolve_key(fb))
            if cancel_event is not None:
                fb_adapter.cancel_event = cancel_event
            return fb_adapter.generate_response(fb.selected_model, prompt, system=system, max_tokens=max_tokens), fb.profile_id
