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
CONN_UNSUPPORTED = "unsupported_api"

CONN_STATE_LABELS: dict[str, str] = {
    CONN_NOT_CONFIGURED: "Not configured",
    CONN_VERIFYING: "Verifying credentials…",
    CONN_FETCHING: "Fetching models…",
    CONN_ACCEPTED: "Credentials accepted",
    CONN_DISCOVERED: "Models discovered",
    CONN_VERIFIED: "Model access verified",
    CONN_INVALID_KEY: "Invalid API key",
    CONN_FORBIDDEN: "Insufficient permissions",
    CONN_QUOTA: "Quota exceeded",
    CONN_BILLING: "Billing required",
    CONN_UNAVAILABLE: "Server unavailable",
    CONN_NETWORK: "Network error",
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


PROVIDER_SPECS: dict[str, ProviderSpec] = {
    "gemini": ProviderSpec(
        "gemini", "Google Gemini", "gemini",
        "https://generativelanguage.googleapis.com/v1beta", "goog_key", "/models",
        True, False, "https://ai.google.dev/gemini-api/docs",
        "https://ai.google.dev/gemini-api/docs/pricing", "GEMINI_API_KEY",
        "Native v1beta API using x-goog-api-key header.",
    ),
    "openai": ProviderSpec(
        "openai", "OpenAI", "openai_compat",
        "https://api.openai.com/v1", "bearer", "/models",
        True, False, "https://platform.openai.com/docs",
        "https://openai.com/api/pricing/", "OPENAI_API_KEY",
        "Bearer authentication; supports /v1/models discovery.",
    ),
    "anthropic": ProviderSpec(
        "anthropic", "Anthropic Claude", "anthropic",
        "https://api.anthropic.com/v1", "anthropic_key", "/models",
        True, False, "https://docs.anthropic.com/",
        "https://www.anthropic.com/pricing", "ANTHROPIC_API_KEY",
        "Native API using x-api-key + anthropic-version headers.",
    ),
    "deepseek": ProviderSpec(
        "deepseek", "DeepSeek", "openai_compat",
        "https://api.deepseek.com/v1", "bearer", "/models",
        True, False, "https://api-docs.deepseek.com/",
        "https://api-docs.deepseek.com/quick_start/pricing", "DEEPSEEK_API_KEY",
    ),
    "groq": ProviderSpec(
        "groq", "Groq", "openai_compat",
        "https://api.groq.com/openai/v1", "bearer", "/models",
        True, False, "https://console.groq.com/docs",
        "https://groq.com/pricing/", "GROQ_API_KEY",
        "Fast OpenAI-compatible API; supports Whisper audio transcription.",
    ),
    "xai": ProviderSpec(
        "xai", "xAI Grok", "openai_compat",
        "https://api.x.ai/v1", "bearer", "/models",
        True, False, "https://docs.x.ai/",
        "https://docs.x.ai/docs/models", "XAI_API_KEY",
    ),
    "mistral": ProviderSpec(
        "mistral", "Mistral AI", "openai_compat",
        "https://api.mistral.ai/v1", "bearer", "/models",
        True, False, "https://docs.mistral.ai/",
        "https://mistral.ai/technology/#pricing", "MISTRAL_API_KEY",
    ),
    "openrouter": ProviderSpec(
        "openrouter", "OpenRouter", "openai_compat",
        "https://openrouter.ai/api/v1", "bearer", "/models",
        True, False, "https://openrouter.ai/docs",
        "https://openrouter.ai/models", "OPENROUTER_API_KEY",
        "Rich metadata for context window, modality, and tool support.",
    ),
    "together": ProviderSpec(
        "together", "Together AI", "openai_compat",
        "https://api.together.xyz/v1", "bearer", "/models",
        True, False, "https://docs.together.ai/",
        "https://www.together.ai/pricing", "TOGETHER_API_KEY",
    ),
    "fireworks": ProviderSpec(
        "fireworks", "Fireworks AI", "openai_compat",
        "https://api.fireworks.ai/inference/v1", "bearer", "/models",
        True, False, "https://docs.fireworks.ai/",
        "https://fireworks.ai/pricing", "FIREWORKS_API_KEY",
    ),
    "cerebras": ProviderSpec(
        "cerebras", "Cerebras", "openai_compat",
        "https://api.cerebras.ai/v1", "bearer", "/models",
        True, False, "https://inference-docs.cerebras.ai/",
        "https://cerebras.ai/pricing", "CEREBRAS_API_KEY",
    ),
    "perplexity": ProviderSpec(
        "perplexity", "Perplexity", "openai_compat",
        "https://api.perplexity.ai", "bearer", "",
        True, False, "https://docs.perplexity.ai/",
        "https://docs.perplexity.ai/guides/pricing", "PERPLEXITY_API_KEY",
        "No official public /models listing API; enter model ID manually and validate.",
    ),
    "huggingface": ProviderSpec(
        "huggingface", "Hugging Face", "openai_compat",
        "https://router.huggingface.co/v1", "bearer", "/models",
        True, False, "https://huggingface.co/docs/inference-providers/",
        "https://huggingface.co/pricing", "HF_TOKEN",
    ),
    "nvidia": ProviderSpec(
        "nvidia", "NVIDIA NIM", "openai_compat",
        "https://integrate.api.nvidia.com/v1", "bearer", "/models",
        True, False, "https://build.nvidia.com/",
        "https://build.nvidia.com/", "NVIDIA_API_KEY",
    ),
    "ollama": ProviderSpec(
        "ollama", "Ollama (Local)", "ollama",
        "http://localhost:11434", "none", "/api/tags",
        False, True, "https://github.com/ollama/ollama",
        "", "", "Local server; no API key required.",
        supports_manual_base_url=True,
    ),
    "lmstudio": ProviderSpec(
        "lmstudio", "LM Studio (Local)", "openai_compat",
        "http://localhost:1234/v1", "none", "/models",
        False, True, "https://lmstudio.ai/docs",
        "", "", "Local OpenAI-compatible server; no API key required.",
        supports_manual_base_url=True,
    ),
    "custom": ProviderSpec(
        "custom", "Custom OpenAI-compatible", "openai_compat",
        "", "bearer", "/models",
        False, False, "",
        "", "", "HTTPS required for remote endpoints; HTTP allowed only on localhost.",
        supports_manual_base_url=True,
    ),
}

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
    if code == 401:
        return ProviderError(CONN_INVALID_KEY, f"{provider_name}: Invalid API key (HTTP 401).", code)
    if code == 402 or "billing" in low or "insufficient credits" in low:
        return ProviderError(CONN_BILLING, f"{provider_name}: Billing or credits required (HTTP {code}).", code)
    if code == 403:
        return ProviderError(CONN_FORBIDDEN, f"{provider_name}: Insufficient permissions (HTTP 403).", code)
    if code == 429 or "quota" in low or "rate limit" in low:
        return ProviderError(CONN_QUOTA, f"{provider_name}: Rate limit or quota exceeded (HTTP 429).", code, retry_after_s)
    if code in (500, 502, 503, 504):
        return ProviderError(CONN_UNAVAILABLE, f"{provider_name}: Server temporarily unavailable (HTTP {code}).", code, retry_after_s)
    if code == 404:
        return ProviderError(CONN_UNSUPPORTED, f"{provider_name}: Endpoint or model not found (HTTP 404).", code)
    return ProviderError(CONN_UNSUPPORTED, f"{provider_name}: Request failed (HTTP {code}).", code)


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
    """Shared stdlib JSON HTTP client with safe redirects, exponential backoff, jitter & Retry-After."""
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
        try:
            with _SAFE_OPENER.open(req, timeout=timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read(1024).decode("utf-8", errors="replace")
            except Exception:
                pass
            retry_after = _parse_retry_after(exc.headers)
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
        return "  ·  ".join(parts)


@dataclass
class ModelInfo:
    id: str
    display_name: str
    capabilities: ModelCapabilities = field(default_factory=ModelCapabilities)
    discovered: bool = True
    access_verified: bool = False


class ProviderAdapter:
    """Base extensible adapter interface for all AI providers."""

    def __init__(self, spec: ProviderSpec, base_url: str = "", api_key: str = "") -> None:
        self.spec = spec
        self.base_url = (base_url or spec.default_base_url).strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.cancel_event = threading.Event()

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
        """Verify credentials and dynamically fetch available models."""
        ok, clean = validate_base_url(self.base_url)
        if not ok:
            return CONN_UNSUPPORTED, [], clean
        if self.spec.requires_key and not self.api_key:
            return CONN_NOT_CONFIGURED, [], f"Enter an API key for {self.spec.name}."
        if not self.spec.models_endpoint:
            return (
                CONN_UNSUPPORTED,
                [],
                f"{self.spec.name} does not expose a standard public model-listing API. Enter a model ID manually and run Test Model.",
            )
        try:
            models = self.list_models()
            if not models:
                return CONN_ACCEPTED, [], f"{self.spec.name} accepted credentials, but returned an empty model catalog."
            return CONN_DISCOVERED, models, f"Discovered {len(models)} model(s) from {self.spec.name}. Inference access is verified per model."
        except ProviderError as exc:
            return exc.state, [], str(exc)

    def list_models(self) -> list[ModelInfo]:
        raise NotImplementedError

    def get_model_capabilities(self, model_id: str, meta: dict[str, Any] | None = None) -> ModelCapabilities:
        return ModelCapabilities()

    def test_model(self, model_id: str) -> tuple[str, str]:
        """Send a minimal inference request to verify actual access for model_id."""
        try:
            out = self.generate_response(model_id, "Reply with OK.", max_tokens=8)
            if out is not None:
                return CONN_VERIFIED, f"Model '{model_id}' access verified."
            return CONN_UNSUPPORTED, "Model returned an empty response."
        except ProviderError as exc:
            return exc.state, str(exc)

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        raise NotImplementedError

    def generate_tool_calls(self, model_id: str, prompt: str, tools: list[dict[str, Any]], system: str = "") -> dict[str, Any]:
        raise ProviderError(CONN_UNSUPPORTED, f"{self.spec.name} tool calling is not implemented in this adapter.")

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
        methods = set(str(x) for x in (m.get("supportedGenerationMethods") or []))
        can_gen = ("generateContent" in methods) if methods else None
        ctx = int(m["inputTokenLimit"]) if isinstance(m.get("inputTokenLimit"), int) else None
        return ModelCapabilities(
            text=can_gen,
            streaming=("streamGenerateContent" in methods) if methods else None,
            context_window=ctx,
            tools=None,
            vision=None,
            audio_in=None,
            structured_output=None,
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
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=14.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        return " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()

    def generate_tool_calls(self, model_id: str, prompt: str, tools: list[dict[str, Any]], system: str = "") -> dict[str, Any]:
        safe_model = re.sub(r"[^a-zA-Z0-9._-]", "", model_id.strip())
        url = f"{self.base_url}/models/{safe_model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "tools": [{"functionDeclarations": tools}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 240},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=14.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        for p in parts:
            if isinstance(p, dict) and "functionCall" in p:
                fc = p["functionCall"]
                return {"mode": "tool", "tool": str(fc.get("name") or ""), "args": fc.get("args") or {}, "reply": ""}
        txt = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
        return {"mode": "chat", "tool": "", "args": {}, "reply": txt}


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
        return ModelCapabilities(text=True, tools=None, vision=None, audio_in=False, transcription=False)

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        url = f"{self.base_url}/messages"
        payload: dict[str, Any] = {
            "model": model_id,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            payload["system"] = system
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        blocks = data.get("content") or []
        return " ".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()

    def generate_tool_calls(self, model_id: str, prompt: str, tools: list[dict[str, Any]], system: str = "") -> dict[str, Any]:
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
        if system:
            payload["system"] = system
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        for b in data.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                return {"mode": "tool", "tool": str(b.get("name") or ""), "args": b.get("input") or {}, "reply": ""}
        txt = " ".join(str(b.get("text") or "") for b in (data.get("content") or []) if isinstance(b, dict) and b.get("type") == "text").strip()
        return {"mode": "chat", "tool": "", "args": {}, "reply": txt}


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
        ctx = None
        for k in ("context_length", "context_window", "max_context_length"):
            if isinstance(m.get(k), int):
                ctx = int(m[k])
                break
        supported_params = set(str(x) for x in (m.get("supported_parameters") or []))
        tools_cap = ("tools" in supported_params) if supported_params else None
        struct_cap = ("structured_outputs" in supported_params or "response_format" in supported_params) if supported_params else None
        arch = m.get("architecture") if isinstance(m.get("architecture"), dict) else {}
        modality = str(arch.get("modality") or "").lower()
        vision_cap = ("image" in modality) if modality else None
        audio_cap = ("audio" in modality) if modality else None
        return ModelCapabilities(
            text=True if (not modality or "text" in modality) else None,
            tools=tools_cap,
            vision=vision_cap,
            audio_in=audio_cap,
            structured_output=struct_cap,
            context_window=ctx,
        )

    def generate_response(self, model_id: str, prompt: str, system: str = "", max_tokens: int = 256) -> str:
        url = f"{self.base_url}/chat/completions"
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        payload = {"model": model_id, "messages": msgs, "max_tokens": max_tokens}
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
        choices = data.get("choices") or [{}]
        msg = choices[0].get("message") if isinstance(choices[0], dict) else {}
        return str((msg or {}).get("content") or "").strip()

    def generate_tool_calls(self, model_id: str, prompt: str, tools: list[dict[str, Any]], system: str = "") -> dict[str, Any]:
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
        payload = {"model": model_id, "messages": msgs, "tools": oai_tools, "temperature": 0.1}
        data = http_json_request(
            url, method="POST", headers=self._auth_headers(), payload=payload,
            timeout_s=16.0, cancel_event=self.cancel_event, provider_name=self.spec.name,
        )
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


class ProfileManager:
    """Manages multiple saved BYOK profiles, role assignments & opt-in fallback."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PROFILES_PATH
        self.profiles: dict[str, ProviderProfile] = {}
        self.role_assignments: dict[str, str] = {}   # role -> profile_id
        self.fallback_enabled: bool = False          # Disabled by default!
        self.fallback_profile_id: str = ""
        self.load()

    def load(self) -> None:
        self.profiles.clear()
        self.role_assignments.clear()
        self.fallback_enabled = False
        self.fallback_profile_id = ""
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
                )
            ra = raw.get("role_assignments") or {}
            if isinstance(ra, dict):
                self.role_assignments = {str(k): str(v) for k, v in ra.items() if k in dict(MODEL_ROLES)}
            self.fallback_enabled = bool(raw.get("fallback_enabled", False))
            self.fallback_profile_id = str(raw.get("fallback_profile_id") or "")
        except Exception:
            pass

    def save(self) -> None:
        payload = {
            "version": 1,
            "profiles": {pid: asdict(p) for pid, p in self.profiles.items()},
            "role_assignments": self.role_assignments,
            "fallback_enabled": self.fallback_enabled,
            "fallback_profile_id": self.fallback_profile_id,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)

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
