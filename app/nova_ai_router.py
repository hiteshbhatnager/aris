"""
nova_ai_router.py — Automatic Key Detection, Quota/Usage Tracking & Intelligent Model Routing
=============================================================================================
Zero external pip dependencies (Python 3.14 stdlib only).

Responsibilities:
1. Key-format provider detection WITHOUT probing unrelated endpoints.
2. Honest Quota & Usage Manager capturing provider rate-limit headers where returned,
   clearly labeled local usage counters/estimates otherwise (never fabricating credits).
3. Intelligent task-based model selection engine (conversation, automation,
   screen_vision, stt, planning) enforcing Free-First policy and safe multi-key routing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable

import nova_credentials as ncred
import nova_providers as nprov

_IS_FROZEN = bool(getattr(sys, "frozen", False))
_ENV_RUNTIME_DIR = (os.environ.get("NOVA_RUNTIME_DIR") or "").strip()
APP_DIR = Path(__file__).resolve().parent
if _ENV_RUNTIME_DIR:
    USAGE_PATH = Path(_ENV_RUNTIME_DIR) / "settings" / "nova_usage.json"
elif _IS_FROZEN:
    _la = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    USAGE_PATH = ((Path(_la) / "NOVA") if _la else (Path.home() / ".nova")) / "settings" / "nova_usage.json"
else:
    USAGE_PATH = APP_DIR / "nova_usage.json"

TASK_CONVERSATION = "conversation"
TASK_AUTOMATION = "automation"
TASK_SCREEN_VISION = "screen_vision"
TASK_STT = "stt"
TASK_PLANNING = "planning"
ALL_TASKS: tuple[str, ...] = (
    TASK_CONVERSATION,
    TASK_AUTOMATION,
    TASK_SCREEN_VISION,
    TASK_STT,
    TASK_PLANNING,
)


@dataclass(frozen=True)
class KeyDetectionResult:
    status: str                  # detected | ambiguous | invalid
    provider_id: str             # single detected provider_id or ""
    candidates: tuple[str, ...]  # plausible candidate providers when ambiguous
    reason: str
    masked_key: str = ""


def detect_provider_from_key(api_key: str) -> KeyDetectionResult:
    """Identify an API key's provider strictly from local format rules (zero network requests).

    Guarantees:
    - Never sends keys over the network to test multiple providers.
    - Returns status='ambiguous' whenever a key prefix is shared (e.g. sk-...) or unrecognized
      so NOVA asks for minimal inline user confirmation before making any HTTP call.
    """
    raw = (api_key or "").strip()
    if not raw:
        return KeyDetectionResult("invalid", "", (), "Enter an API key first.")
    if any(ch.isspace() for ch in raw):
        return KeyDetectionResult("invalid", "", (), "API key cannot contain spaces or line breaks.")
    if len(raw) < 16:
        return KeyDetectionResult("invalid", "", (), "API key looks too short to be valid.")

    masked = ncred.mask_secret(raw)

    # Unique unambiguous official key prefixes
    if (
        (raw.startswith("AIza") and len(raw) >= 30 and re.fullmatch(r"AIza[A-Za-z0-9_-]{26,}", raw))
        or (raw.startswith("AQ.") and len(raw) >= 30 and re.fullmatch(r"AQ\.[A-Za-z0-9._-]{24,}", raw))
    ):
        return KeyDetectionResult("detected", "gemini", ("gemini",), "Detected Google Gemini API key format.", masked)
    if raw.startswith("sk-ant-") and len(raw) >= 24:
        return KeyDetectionResult("detected", "anthropic", ("anthropic",), "Detected Anthropic Claude key format (sk-ant-…).", masked)
    if raw.startswith(("sk-or-v1-", "sk-or-")) and len(raw) >= 24:
        return KeyDetectionResult("detected", "openrouter", ("openrouter",), "Detected OpenRouter key format (sk-or-…).", masked)
    if raw.startswith("gsk_") and len(raw) >= 24:
        return KeyDetectionResult("detected", "groq", ("groq",), "Detected Groq key format (gsk_…).", masked)
    if raw.startswith("xai-") and len(raw) >= 24:
        return KeyDetectionResult("detected", "xai", ("xai",), "Detected xAI Grok key format (xai-…).", masked)
    if raw.startswith(("sk-proj-", "sk-svcacct-", "sk-None-")) and len(raw) >= 24:
        return KeyDetectionResult("detected", "openai", ("openai",), "Detected OpenAI key format.", masked)

    # Shared 'sk-' prefix (used by both OpenAI legacy keys and DeepSeek keys)
    if raw.startswith("sk-"):
        cands = ("deepseek", "openai") if re.fullmatch(r"sk-[0-9a-f]{24,64}", raw) else ("openai", "deepseek")
        return KeyDetectionResult(
            "ambiguous",
            "",
            cands,
            "The 'sk-' format is shared by multiple providers. Select your provider to verify without sending your key elsewhere.",
            masked,
        )

    # Bare 32-char alphanumeric / hex or unknown format -> confirm before any network call
    if re.fullmatch(r"[A-Za-z0-9]{28,40}", raw):
        return KeyDetectionResult(
            "ambiguous",
            "",
            ("mistral", "deepseek", "openai"),
            "Key has no unique vendor prefix (e.g. Mistral). Confirm which provider issued it before connecting.",
            masked,
        )

    return KeyDetectionResult(
        "ambiguous",
        "",
        nprov.SUPPORTED_PROVIDER_IDS,
        "Unrecognized key format. Confirm which provider issued this key before NOVA makes a request.",
        masked,
    )


def validate_confirmed_provider(api_key: str, provider_id: str) -> tuple[bool, str]:
    """Ensure confirmed provider is supported and never blatantly mismatched with unique prefix."""
    pid = (provider_id or "").strip().lower()
    if pid not in nprov.SUPPORTED_PROVIDER_SPECS:
        return False, f"Provider '{provider_id}' is not supported for NOVA automatic connections."
    det = detect_provider_from_key(api_key)
    if det.status == "invalid":
        return False, det.reason
    if det.status == "detected" and det.provider_id != pid:
        exp_name = nprov.SUPPORTED_PROVIDER_SPECS[det.provider_id].name
        got_name = nprov.SUPPORTED_PROVIDER_SPECS[pid].name
        return False, f"Key format belongs to {exp_name}, not {got_name}."
    return True, "ok"


@dataclass
class UsageRecord:
    profile_id: str
    model_id: str
    provider_id: str
    requests_local: int = 0
    prompt_tokens_local: int = 0
    completion_tokens_local: int = 0
    total_tokens_local: int = 0
    success_count: int = 0
    error_count: int = 0
    consecutive_failures: int = 0
    latency_ema_ms: float | None = None
    cooldown_until: float = 0.0
    last_error_state: str = ""
    last_status_code: int | None = None
    official_limit_requests: int | None = None
    official_remaining_requests: int | None = None
    official_reset_requests: str = ""
    official_limit_tokens: int | None = None
    official_remaining_tokens: int | None = None
    official_reset_tokens: str = ""
    official_retry_after_s: float | None = None
    last_updated_at: str = ""


def _parse_int_header(headers: dict[str, str], *names: str) -> int | None:
    for n in names:
        val = headers.get(n.lower())
        if val is not None:
            s = str(val).strip()
            if s.isdigit():
                return int(s)
    return None


def _parse_str_header(headers: dict[str, str], *names: str) -> str:
    for n in names:
        val = headers.get(n.lower())
        if val is not None and str(val).strip():
            return str(val).strip()[:64]
    return ""


class QuotaAndUsageManager:
    """Thread-safe tracker combining official response rate-limit headers & honest local counters.

    Security & honesty guarantees:
    - Never stores API keys, prompts, or responses in nova_usage.json.
    - Never fabricates account dollar credits, limits, or reset timestamps.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or USAGE_PATH
        self._lock = threading.Lock()
        self.records: dict[str, UsageRecord] = {}
        self.load()

    @staticmethod
    def _key(profile_id: str, model_id: str) -> str:
        return f"{profile_id}::{model_id}"

    def load(self) -> None:
        with self._lock:
            self.records.clear()
            if not self.path.is_file():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return
                for k, v in (raw.get("records") or {}).items():
                    if not isinstance(v, dict):
                        continue
                    self.records[str(k)] = UsageRecord(
                        profile_id=str(v.get("profile_id") or ""),
                        model_id=str(v.get("model_id") or ""),
                        provider_id=str(v.get("provider_id") or ""),
                        requests_local=int(v.get("requests_local") or 0),
                        prompt_tokens_local=int(v.get("prompt_tokens_local") or 0),
                        completion_tokens_local=int(v.get("completion_tokens_local") or 0),
                        total_tokens_local=int(v.get("total_tokens_local") or 0),
                        success_count=int(v.get("success_count") or 0),
                        error_count=int(v.get("error_count") or 0),
                        consecutive_failures=int(v.get("consecutive_failures") or 0),
                        latency_ema_ms=float(v["latency_ema_ms"]) if v.get("latency_ema_ms") is not None else None,
                        cooldown_until=float(v.get("cooldown_until") or 0.0),
                        last_error_state=str(v.get("last_error_state") or ""),
                        last_status_code=int(v["last_status_code"]) if v.get("last_status_code") is not None else None,
                        official_limit_requests=int(v["official_limit_requests"]) if v.get("official_limit_requests") is not None else None,
                        official_remaining_requests=int(v["official_remaining_requests"]) if v.get("official_remaining_requests") is not None else None,
                        official_reset_requests=str(v.get("official_reset_requests") or ""),
                        official_limit_tokens=int(v["official_limit_tokens"]) if v.get("official_limit_tokens") is not None else None,
                        official_remaining_tokens=int(v["official_remaining_tokens"]) if v.get("official_remaining_tokens") is not None else None,
                        official_reset_tokens=str(v.get("official_reset_tokens") or ""),
                        official_retry_after_s=float(v["official_retry_after_s"]) if v.get("official_retry_after_s") is not None else None,
                        last_updated_at=str(v.get("last_updated_at") or ""),
                    )
            except Exception:
                pass

    def save(self) -> None:
        with self._lock:
            payload = {
                "version": 1,
                "records": {
                    k: {
                        "profile_id": r.profile_id,
                        "model_id": r.model_id,
                        "provider_id": r.provider_id,
                        "requests_local": r.requests_local,
                        "prompt_tokens_local": r.prompt_tokens_local,
                        "completion_tokens_local": r.completion_tokens_local,
                        "total_tokens_local": r.total_tokens_local,
                        "success_count": r.success_count,
                        "error_count": r.error_count,
                        "consecutive_failures": r.consecutive_failures,
                        "latency_ema_ms": r.latency_ema_ms,
                        "cooldown_until": r.cooldown_until,
                        "last_error_state": r.last_error_state,
                        "last_status_code": r.last_status_code,
                        "official_limit_requests": r.official_limit_requests,
                        "official_remaining_requests": r.official_remaining_requests,
                        "official_reset_requests": r.official_reset_requests,
                        "official_limit_tokens": r.official_limit_tokens,
                        "official_remaining_tokens": r.official_remaining_tokens,
                        "official_reset_tokens": r.official_reset_tokens,
                        "official_retry_after_s": r.official_retry_after_s,
                        "last_updated_at": r.last_updated_at,
                    }
                    for k, r in self.records.items()
                },
            }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except Exception:
            pass

    def record_outcome(
        self,
        profile_id: str,
        provider_id: str,
        model_id: str,
        *,
        ok: bool,
        headers: dict[str, str] | None = None,
        usage: dict[str, Any] | None = None,
        latency_ms: float | None = None,
        error_state: str = "",
        status_code: int | None = None,
        retry_after_s: float | None = None,
        now_ts: float | None = None,
    ) -> UsageRecord:
        now = float(now_ts if now_ts is not None else time.time())
        low_hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        k = self._key(profile_id, model_id)
        with self._lock:
            rec = self.records.get(k) or UsageRecord(profile_id=profile_id, model_id=model_id, provider_id=provider_id)
            rec.requests_local += 1
            rec.last_status_code = status_code
            rec.last_updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
            if ok:
                rec.success_count += 1
                rec.consecutive_failures = 0
                rec.last_error_state = ""
                rec.cooldown_until = 0.0
            else:
                rec.error_count += 1
                rec.consecutive_failures += 1
                rec.last_error_state = error_state

            # Official response headers (only recorded when truly present)
            lim_req = _parse_int_header(low_hdrs, "x-ratelimit-limit-requests", "anthropic-ratelimit-requests-limit")
            rem_req = _parse_int_header(low_hdrs, "x-ratelimit-remaining-requests", "anthropic-ratelimit-requests-remaining")
            rst_req = _parse_str_header(low_hdrs, "x-ratelimit-reset-requests", "anthropic-ratelimit-requests-reset")
            lim_tok = _parse_int_header(low_hdrs, "x-ratelimit-limit-tokens", "anthropic-ratelimit-tokens-limit")
            rem_tok = _parse_int_header(low_hdrs, "x-ratelimit-remaining-tokens", "anthropic-ratelimit-tokens-remaining")
            rst_tok = _parse_str_header(low_hdrs, "x-ratelimit-reset-tokens", "anthropic-ratelimit-tokens-reset")
            if lim_req is not None:
                rec.official_limit_requests = lim_req
            if rem_req is not None:
                rec.official_remaining_requests = rem_req
            if rst_req:
                rec.official_reset_requests = rst_req
            if lim_tok is not None:
                rec.official_limit_tokens = lim_tok
            if rem_tok is not None:
                rec.official_remaining_tokens = rem_tok
            if rst_tok:
                rec.official_reset_tokens = rst_tok

            ra = retry_after_s
            if ra is None and "retry-after" in low_hdrs:
                s = low_hdrs["retry-after"].strip()
                if s.isdigit():
                    ra = float(s)
            if ra is not None:
                rec.official_retry_after_s = ra

            # Cooldown assignment on rate-limit / temporary outage / billing
            if not ok:
                if error_state == nprov.CONN_QUOTA or status_code == 429:
                    wait_s = max(15.0, float(ra or 20.0))
                    rec.cooldown_until = now + min(300.0, wait_s)
                elif error_state == nprov.CONN_UNAVAILABLE or status_code in (500, 502, 503, 504):
                    rec.cooldown_until = now + max(10.0, float(ra or 12.0))
                elif error_state == nprov.CONN_BILLING or status_code == 402:
                    rec.cooldown_until = now + 3600.0

            # Payload token counters (explicitly stored in local counters)
            u = usage or {}
            pt = int(u.get("prompt_tokens") or u.get("promptTokenCount") or u.get("input_tokens") or 0)
            ct = int(u.get("completion_tokens") or u.get("candidatesTokenCount") or u.get("output_tokens") or 0)
            tt = int(u.get("total_tokens") or u.get("totalTokenCount") or (pt + ct))
            rec.prompt_tokens_local += max(0, pt)
            rec.completion_tokens_local += max(0, ct)
            rec.total_tokens_local += max(0, tt)

            if latency_ms is not None and latency_ms >= 0:
                rec.latency_ema_ms = latency_ms if rec.latency_ema_ms is None else (0.7 * rec.latency_ema_ms + 0.3 * latency_ms)

            self.records[k] = rec
        self.save()
        return rec

    def get_record(self, profile_id: str, model_id: str) -> UsageRecord | None:
        with self._lock:
            return self.records.get(self._key(profile_id, model_id))

    def profile_totals(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            recs = [r for r in self.records.values() if r.profile_id == profile_id]
        if not recs:
            return {
                "requests_local": 0,
                "total_tokens_local": 0,
                "official_remaining_requests": None,
                "official_limit_requests": None,
                "official_reset_requests": "",
                "official_remaining_tokens": None,
                "official_limit_tokens": None,
                "avg_latency_ms": None,
            }
        latest = max(recs, key=lambda r: r.last_updated_at or "")
        lats = [r.latency_ema_ms for r in recs if r.latency_ema_ms is not None]
        return {
            "requests_local": sum(r.requests_local for r in recs),
            "total_tokens_local": sum(r.total_tokens_local for r in recs),
            "official_remaining_requests": latest.official_remaining_requests,
            "official_limit_requests": latest.official_limit_requests,
            "official_reset_requests": latest.official_reset_requests,
            "official_remaining_tokens": latest.official_remaining_tokens,
            "official_limit_tokens": latest.official_limit_tokens,
            "avg_latency_ms": (sum(lats) / len(lats)) if lats else None,
        }

    def is_cooling_down(self, profile_id: str, model_id: str, now_ts: float | None = None) -> tuple[bool, float]:
        now = float(now_ts if now_ts is not None else time.time())
        rec = self.get_record(profile_id, model_id)
        if rec is None:
            return False, 0.0
        rem = rec.cooldown_until - now
        return (rem > 0.0), max(0.0, rem)

    def reset_profile(self, profile_id: str) -> None:
        with self._lock:
            for k in [key for key, rec in self.records.items() if rec.profile_id == profile_id]:
                del self.records[k]
        self.save()

    def format_usage_summary(self, profile_id: str, model_id: str = "") -> str:
        if model_id:
            rec = self.get_record(profile_id, model_id)
            if rec is None:
                return "Official quota: Not reported yet  ·  Local estimate: 0 requests"
            parts: list[str] = []
            if rec.official_remaining_requests is not None and rec.official_limit_requests is not None:
                rst = f" (reset {rec.official_reset_requests})" if rec.official_reset_requests else ""
                parts.append(f"Official requests left: {rec.official_remaining_requests}/{rec.official_limit_requests}{rst}")
            elif rec.official_remaining_tokens is not None and rec.official_limit_tokens is not None:
                parts.append(f"Official tokens left: {rec.official_remaining_tokens}/{rec.official_limit_tokens}")
            else:
                parts.append("Official credits/quota: Not exposed by provider")
            lat_txt = f" · ~{int(round(rec.latency_ema_ms))} ms avg" if rec.latency_ema_ms is not None else ""
            parts.append(f"Local estimate: {rec.requests_local} reqs, {rec.total_tokens_local:,} tokens{lat_txt}")
            if rec.last_error_state:
                parts.append(f"Last issue: {nprov.CONN_STATE_LABELS.get(rec.last_error_state, rec.last_error_state)}")
            return "  |  ".join(parts)

        tot = self.profile_totals(profile_id)
        parts = []
        if tot["official_remaining_requests"] is not None and tot["official_limit_requests"] is not None:
            rst = f" (reset {tot['official_reset_requests']})" if tot["official_reset_requests"] else ""
            parts.append(f"Official requests left: {tot['official_remaining_requests']}/{tot['official_limit_requests']}{rst}")
        else:
            parts.append("Official credits/quota: Not exposed by provider")
        lat_txt = f" · ~{int(round(tot['avg_latency_ms']))} ms" if tot["avg_latency_ms"] is not None else ""
        parts.append(f"Local estimate: {tot['requests_local']} reqs, {tot['total_tokens_local']:,} tokens{lat_txt}")
        return "  |  ".join(parts)


@dataclass
class RouteCandidate:
    profile: nprov.ProviderProfile
    model_id: str
    capabilities: nprov.ModelCapabilities
    score: float
    reason: str


class IntelligentModelRouter:
    """Selects optimal compatible model & connected key per task category under Free-First policy."""

    @staticmethod
    def _model_caps_for(profile: nprov.ProviderProfile, model_id: str) -> nprov.ModelCapabilities:
        meta = (profile.model_caps or {}).get(model_id)
        if isinstance(meta, dict):
            return nprov.ModelCapabilities(
                text=meta.get("text"),
                reasoning=meta.get("reasoning"),
                tools=meta.get("tools"),
                vision=meta.get("vision"),
                audio_in=meta.get("audio_in"),
                transcription=meta.get("transcription"),
                streaming=meta.get("streaming"),
                structured_output=meta.get("structured_output"),
                context_window=meta.get("context_window"),
                cost_tier=str(meta.get("cost_tier") or "unknown"),
                free_status_source=str(meta.get("free_status_source") or ""),
            )
        spec = nprov.PROVIDER_SPECS.get(profile.provider_id)
        ad = nprov.create_adapter(profile.provider_id, profile.base_url, "") if spec else None
        caps = ad.get_model_capabilities(model_id, {"_inferred": True}) if ad else nprov.ModelCapabilities()
        if profile.connection_state == nprov.CONN_VERIFIED and model_id == profile.selected_model:
            caps.tools = True
        return caps

    @staticmethod
    def is_free_eligible(caps: nprov.ModelCapabilities) -> bool:
        return caps.cost_tier in ("free", "free_tier")

    @staticmethod
    def score_candidate(
        task: str,
        profile: nprov.ProviderProfile,
        model_id: str,
        caps: nprov.ModelCapabilities,
        quota_mgr: QuotaAndUsageManager | None = None,
        *,
        free_first: bool = True,
        allow_paid_models: bool = False,
        now_ts: float | None = None,
    ) -> tuple[bool, float, str]:
        """Return (eligible, score, explanation) for pairing (profile, model_id) with task."""
        mid = (model_id or "").strip()
        low = mid.lower()
        if not mid:
            return False, -1e9, "empty model ID"

        # Free-First Gate: never silently select paid/unknown-billing models unless explicitly allowed!
        is_free = caps.cost_tier in ("free", "free_tier")
        if not allow_paid_models and not is_free:
            return False, -1e9, f"blocked by free-first policy (cost={caps.cost_tier})"

        rec = quota_mgr.get_record(profile.profile_id, mid) if quota_mgr else None
        if rec and rec.last_error_state == nprov.CONN_BILLING:
            if not allow_paid_models or caps.cost_tier == "paid":
                return False, -1e9, "billing required on this account/model"

        # Task-specific hard capability gates
        info = nprov.ModelInfo(id=mid, display_name=mid, capabilities=caps)
        if task == TASK_STT:
            has_audio = bool(caps.audio_in or caps.transcription)
            if not has_audio:
                return False, -1e9, "model lacks audio or transcription capability"
        else:
            compat_ok, compat_reason = nprov.is_model_compatible_for_nova(profile.provider_id, info)
            if not compat_ok:
                return False, -1e9, compat_reason
            if task in (TASK_AUTOMATION, TASK_PLANNING) and caps.tools is False:
                return False, -1e9, "tool calling unsupported"

        score = 0.0
        reasons: list[str] = []

        if free_first and is_free:
            score += 120.0 if caps.cost_tier == "free" else 105.0
            reasons.append(caps.cost_tier)

        if profile.connection_state == nprov.CONN_VERIFIED and mid == profile.selected_model:
            score += 80.0
            reasons.append("tool-validated")
        elif caps.tools is True:
            score += 55.0
            reasons.append("tools")

        # Task affinity scoring
        if task == TASK_CONVERSATION:
            if any(k in low for k in ("flash-lite", "flash", "mini", "haiku", "instant", "fast")):
                score += 35.0
                reasons.append("low-latency")
        elif task == TASK_AUTOMATION:
            if any(k in low for k in ("flash-lite", "flash", "mini", "haiku", "4o", "sonnet", "70b")):
                score += 35.0
            if "pro" in low or "opus" in low:
                score += 15.0
            reasons.append("automation-fit")
        elif task == TASK_SCREEN_VISION:
            if caps.vision is True:
                score += 95.0
                reasons.append("vision")
            elif caps.vision is False:
                score -= 60.0
            else:
                score += 20.0
        elif task == TASK_STT:
            if caps.transcription is True and "whisper" in low:
                score += 75.0
                reasons.append("dedicated-stt")
            if caps.audio_in is True:
                score += 70.0
                reasons.append("multimodal-audio")
            if "turbo" in low or "flash-lite" in low:
                score += 15.0
        elif task == TASK_PLANNING:
            ctx = caps.context_window or 0
            if ctx >= 100000:
                score += 35.0
                reasons.append("long-ctx")
            if caps.reasoning is True or any(k in low for k in ("sonnet", "pro", "flash", "70b", "deepseek", "reason")):
                score += 30.0
            reasons.append("planning-fit")

        # Quota & health adjustment
        if quota_mgr is not None:
            cooling, rem_s = quota_mgr.is_cooling_down(profile.profile_id, mid, now_ts=now_ts)
            if cooling:
                score -= (220.0 + min(60.0, rem_s))
                reasons.append(f"cooldown {int(round(rem_s))}s")
        if rec is not None:
            if rec.official_remaining_requests is not None:
                if rec.official_remaining_requests <= 0:
                    score -= 180.0
                    reasons.append("0-req-left")
                elif rec.official_remaining_requests >= 5:
                    score += 20.0
            score -= min(90.0, rec.consecutive_failures * 30.0)
            if rec.latency_ema_ms is not None:
                score += max(0.0, 25.0 - (rec.latency_ema_ms / 250.0))

        return True, score, ", ".join(reasons) or "eligible"

    def rank_candidates(
        self,
        task: str,
        profiles: list[nprov.ProviderProfile],
        key_resolver: Callable[[nprov.ProviderProfile], str],
        quota_mgr: QuotaAndUsageManager | None = None,
        *,
        free_first: bool = True,
        allow_paid_models: bool = False,
        now_ts: float | None = None,
    ) -> list[RouteCandidate]:
        ranked: list[RouteCandidate] = []
        for prof in profiles:
            spec = nprov.SUPPORTED_PROVIDER_SPECS.get(prof.provider_id)
            if spec is None:
                continue
            key = key_resolver(prof)
            if spec.requires_key and not key:
                continue
            pool: list[str] = []
            for m in ([prof.selected_model] + list(prof.discovered_models or []) + list(prof.stt_models or [])):
                if m and m not in pool:
                    pool.append(m)
            for mid in pool:
                caps = self._model_caps_for(prof, mid)
                ok, sc, reason = self.score_candidate(
                    task,
                    prof,
                    mid,
                    caps,
                    quota_mgr=quota_mgr,
                    free_first=free_first,
                    allow_paid_models=allow_paid_models,
                    now_ts=now_ts,
                )
                if ok:
                    ranked.append(RouteCandidate(prof, mid, caps, sc, reason))
        ranked.sort(key=lambda c: c.score, reverse=True)
        return ranked

    def select_best(
        self,
        task: str,
        profiles: list[nprov.ProviderProfile],
        key_resolver: Callable[[nprov.ProviderProfile], str],
        quota_mgr: QuotaAndUsageManager | None = None,
        *,
        free_first: bool = True,
        allow_paid_models: bool = False,
        now_ts: float | None = None,
    ) -> RouteCandidate | None:
        cands = self.rank_candidates(
            task,
            profiles,
            key_resolver,
            quota_mgr=quota_mgr,
            free_first=free_first,
            allow_paid_models=allow_paid_models,
            now_ts=now_ts,
        )
        return cands[0] if cands else None

    def summarize_task_routes(
        self,
        profiles: list[nprov.ProviderProfile],
        key_resolver: Callable[[nprov.ProviderProfile], str],
        quota_mgr: QuotaAndUsageManager | None = None,
        *,
        free_first: bool = True,
        allow_paid_models: bool = False,
    ) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for task in ALL_TASKS:
            best = self.select_best(
                task,
                profiles,
                key_resolver,
                quota_mgr=quota_mgr,
                free_first=free_first,
                allow_paid_models=allow_paid_models,
            )
            if best is None:
                out[task] = {
                    "provider": "None",
                    "model": "Unavailable",
                    "cost": "paid blocked" if not allow_paid_models else "none",
                    "reason": "Connect a compatible free-tier key" if not allow_paid_models else "No compatible model",
                }
            else:
                spec = nprov.SUPPORTED_PROVIDER_SPECS.get(best.profile.provider_id)
                out[task] = {
                    "provider": spec.name if spec else best.profile.name,
                    "model": best.model_id,
                    "cost": best.capabilities.cost_tier,
                    "reason": best.reason,
                }
        return out


@dataclass
class AutoConnectResult:
    status: str                  # connected | needs_provider_confirm | needs_paid_consent | error
    state: str                   # CONN_* constant
    provider_id: str = ""
    profile_id: str = ""
    selected_model: str = ""
    candidates: tuple[str, ...] = ()
    discovered_models: list[nprov.ModelInfo] = field(default_factory=list)
    message: str = ""


def _record_adapter_usage(
    quota_mgr: QuotaAndUsageManager | None,
    profile_id: str,
    provider_id: str,
    model_id: str,
    adapter: nprov.ProviderAdapter,
) -> None:
    if quota_mgr is None:
        return

    def _hook(ok: bool, meta: dict[str, Any], usage: dict[str, Any], err: nprov.ProviderError | None) -> None:
        quota_mgr.record_outcome(
            profile_id,
            provider_id,
            model_id,
            ok=ok,
            headers=meta.get("headers"),
            usage=usage,
            latency_ms=meta.get("latency_ms"),
            error_state=(err.state if err else ""),
            status_code=(err.status_code if err else meta.get("status_code")),
            retry_after_s=(err.retry_after_s if err else meta.get("retry_after_s")),
        )

    adapter.usage_hook = _hook


def connect_api_key_automatically(
    api_key: str,
    profile_mgr: nprov.ProfileManager,
    quota_mgr: QuotaAndUsageManager | None = None,
    *,
    confirmed_provider: str = "",
    allow_paid_models: bool | None = None,
    profile_id: str = "",
    force_new_profile: bool = False,
    cancel_event: Any = None,
) -> AutoConnectResult:
    """Detect provider locally, confirm if ambiguous, discover compatible models, probe tool calling & activate.

    Security guarantee: never probes multiple unrelated providers over HTTP.
    """
    raw_key = (api_key or "").strip()
    det = detect_provider_from_key(raw_key)
    if det.status == "invalid":
        return AutoConnectResult("error", nprov.CONN_INVALID_KEY, message=det.reason)

    pid_prov = (confirmed_provider or "").strip().lower()
    if det.status == "ambiguous" and not pid_prov:
        return AutoConnectResult(
            status="needs_provider_confirm",
            state=nprov.CONN_NOT_CONFIGURED,
            candidates=det.candidates,
            message=det.reason,
        )

    target_prov = pid_prov or det.provider_id
    ok_prov, err_prov = validate_confirmed_provider(raw_key, target_prov)
    if not ok_prov:
        return AutoConnectResult("error", nprov.CONN_UNSUPPORTED, provider_id=target_prov, message=err_prov)

    spec = nprov.SUPPORTED_PROVIDER_SPECS[target_prov]
    paid_ok = bool(profile_mgr.allow_paid_models if allow_paid_models is None else allow_paid_models)

    adapter = nprov.create_adapter(spec.id, base_url=spec.default_base_url, api_key=raw_key)
    if cancel_event is not None:
        adapter.cancel_event = cancel_event

    # Determine stable non-secret profile_id (hashes key fragment to dedupe without leaking key chars)
    chosen_pid = profile_id.strip()
    if not chosen_pid:
        key_tag = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:8]
        hashed_pid = f"{spec.id}_{key_tag}"
        if not force_new_profile and f"default_{spec.id}" in profile_mgr.profiles:
            chosen_pid = f"default_{spec.id}"
        elif not force_new_profile and not any(p.provider_id == spec.id for p in profile_mgr.profiles.values()):
            chosen_pid = f"default_{spec.id}"
        else:
            chosen_pid = hashed_pid

    state, models, msg = adapter.verify_credentials()
    if cancel_event is not None and cancel_event.is_set():
        return AutoConnectResult("error", nprov.CONN_NETWORK, provider_id=spec.id, message="Connection cancelled.")
    if state != nprov.CONN_DISCOVERED or not models:
        return AutoConnectResult("error", state, provider_id=spec.id, message=msg)

    # Enforce free-first policy: inspect free vs paid/unknown availability
    free_cands = [m for m in models if IntelligentModelRouter.is_free_eligible(m.capabilities)]
    probe_pool = free_cands if (profile_mgr.free_first and free_cands) else ([] if not paid_ok else list(models))

    if not probe_pool and not paid_ok:
        return AutoConnectResult(
            status="needs_paid_consent",
            state=nprov.CONN_BILLING,
            provider_id=spec.id,
            discovered_models=models,
            message=(
                f"{spec.name} key accepted, but discovered models ({len(models)}) appear paid or lack confirmed free-tier status. "
                "Authorize paid models to validate tool calling and activate."
            ),
        )

    # Optionally fall back to paid models ONLY if explicitly permitted when free models fail validation
    if paid_ok and profile_mgr.free_first and free_cands:
        probe_pool = free_cands + [m for m in models if m not in free_cands]

    validated_model: nprov.ModelInfo | None = None
    last_state = nprov.CONN_NO_COMPATIBLE
    last_msg = "No candidate model passed tool-calling validation."

    for cand in probe_pool[:5]:
        if cancel_event is not None and cancel_event.is_set():
            return AutoConnectResult("error", nprov.CONN_NETWORK, provider_id=spec.id, message="Connection cancelled.")
        _record_adapter_usage(quota_mgr, chosen_pid, spec.id, cand.id, adapter)
        t_state, t_msg = adapter.test_model(cand.id)
        last_state, last_msg = t_state, t_msg
        if t_state == nprov.CONN_VERIFIED:
            cand.access_verified = True
            cand.capabilities.tools = True
            validated_model = cand
            break
        if t_state in (nprov.CONN_INVALID_KEY, nprov.CONN_FORBIDDEN):
            break
        if t_state == nprov.CONN_BILLING:
            cand.capabilities.cost_tier = "paid"
            cand.capabilities.free_status_source = "billing_required_error"

    if validated_model is None:
        if last_state == nprov.CONN_BILLING and not paid_ok:
            return AutoConnectResult(
                status="needs_paid_consent",
                state=nprov.CONN_BILLING,
                provider_id=spec.id,
                discovered_models=models,
                message=f"{spec.name}: Free-tier probe failed with billing required. Authorize paid models if you have billing enabled.",
            )
        return AutoConnectResult("error", last_state, provider_id=spec.id, discovered_models=models, message=last_msg)

    caps_map: dict[str, dict[str, Any]] = {}
    for m in models:
        caps_map[m.id] = m.capabilities.to_dict()
    for sm in adapter.last_stt_models:
        caps_map[sm.id] = sm.capabilities.to_dict()

    if paid_ok:
        profile_mgr.allow_paid_models = True

    prof = profile_mgr.upsert_profile(
        name=spec.name,
        provider_id=spec.id,
        base_url=spec.default_base_url,
        selected_model=validated_model.id,
        api_key=raw_key,
        profile_id=chosen_pid,
        discovered_models=[m.id for m in models],
        connection_state=nprov.CONN_VERIFIED,
        manual_model_enabled=False,
        stt_models=[m.id for m in adapter.last_stt_models],
        model_caps=caps_map,
        cost_tier_authorized=paid_ok,
    )
    if not profile_mgr.role_assignments.get("intelligence") or profile_mgr.role_assignments.get("intelligence") not in profile_mgr.profiles:
        profile_mgr.assign_role("intelligence", prof.profile_id)
        profile_mgr.assign_role("automation", prof.profile_id)

    cost_lbl = validated_model.capabilities.cost_tier.replace("_", " ")
    return AutoConnectResult(
        status="connected",
        state=nprov.CONN_VERIFIED,
        provider_id=spec.id,
        profile_id=prof.profile_id,
        selected_model=validated_model.id,
        discovered_models=models,
        message=f"Connected {spec.name} · {validated_model.id} ({cost_lbl}, tool calling verified).",
    )


def execute_task_with_router(
    task: str,
    user_goal: str,
    system: str,
    tools: list[dict[str, Any]],
    tool_executor: Callable[[str, dict[str, Any]], tuple[bool, str]],
    profile_mgr: nprov.ProfileManager,
    quota_mgr: QuotaAndUsageManager | None = None,
    *,
    safety_check: Callable[[str, dict[str, Any]], str | None] | None = None,
    max_steps: int = 4,
    cancel_event: Any = None,
    image_b64: str = "",
    mime_type: str = "image/png",
) -> dict[str, Any]:
    """Execute a NOVA task using IntelligentModelRouter across connected verified keys (free-first, safe fallback)."""
    router = IntelligentModelRouter()
    usable = profile_mgr.get_usable_profiles(require_verified=True)
    if not usable:
        raise nprov.ProviderError(
            nprov.CONN_NOT_CONFIGURED,
            "No connected AI API key is active. Open AI Models and click Connect Automatically.",
        )

    cands = router.rank_candidates(
        task,
        usable,
        profile_mgr.resolve_key,
        quota_mgr=quota_mgr,
        free_first=profile_mgr.free_first,
        allow_paid_models=profile_mgr.allow_paid_models,
    )
    if not cands:
        if not profile_mgr.allow_paid_models:
            raise nprov.ProviderError(
                nprov.CONN_BILLING,
                "No free-tier model is currently available for this task. Authorize paid models in AI Models or connect another free key.",
            )
        raise nprov.ProviderError(
            nprov.CONN_NO_COMPATIBLE,
            "No compatible model is available for this task across your connected keys.",
        )

    # Dedupe repeated (profile_id, model_id)
    tried: set[tuple[str, str]] = set()
    last_err: nprov.ProviderError | None = None

    for cand in cands[:6]:
        if cancel_event is not None and cancel_event.is_set():
            raise nprov.ProviderError(nprov.CONN_NETWORK, "Request cancelled.")
        key_pair = (cand.profile.profile_id, cand.model_id)
        if key_pair in tried:
            continue
        tried.add(key_pair)
        raw_key = profile_mgr.resolve_key(cand.profile)
        adapter = nprov.create_adapter(cand.profile.provider_id, cand.profile.base_url, raw_key)
        if cancel_event is not None:
            adapter.cancel_event = cancel_event
        _record_adapter_usage(quota_mgr, cand.profile.profile_id, cand.profile.provider_id, cand.model_id, adapter)

        side_effect_started = False

        def _guarded_exec(t_n: str, t_a: dict[str, Any]) -> tuple[bool, str]:
            nonlocal side_effect_started
            side_effect_started = True
            return tool_executor(t_n, t_a)

        caps = cand.profile.model_caps.get(cand.model_id, {}) if isinstance(cand.profile.model_caps, dict) else {}
        send_img = image_b64 if (image_b64 and caps.get("vision") is not False) else ""
        try:
            res = adapter.execute_tool_loop(
                cand.model_id,
                user_goal,
                system=system,
                tools=tools,
                tool_executor=_guarded_exec,
                safety_check=safety_check,
                max_steps=max_steps,
                image_b64=send_img,
                mime_type=mime_type,
            )
            res["routed_provider"] = cand.profile.provider_id
            res["routed_model"] = cand.model_id
            res["routed_profile_id"] = cand.profile.profile_id
            return res
        except nprov.ProviderError as exc:
            last_err = exc
            if side_effect_started:
                # Never switch & replay cleanly after a local OS/browser tool already fired!
                raise
            if exc.state in (nprov.CONN_QUOTA, nprov.CONN_UNAVAILABLE, nprov.CONN_BILLING, nprov.CONN_INCOMPATIBLE_MODEL):
                continue
            raise

    raise last_err or nprov.ProviderError(nprov.CONN_UNAVAILABLE, "All eligible connected models failed or are cooling down.")


def transcribe_with_router(
    wav_path: Path,
    profile_mgr: nprov.ProfileManager,
    quota_mgr: QuotaAndUsageManager | None = None,
    *,
    context_text: str = "",
    language_mode: str = "auto",
    obs_summary: str = "",
) -> tuple[str, list[str], str]:
    """Transcribe speech WAV cleanly using best eligible connected audio/STT model (Gemini or Whisper)."""
    import nova_backend as nb

    router = IntelligentModelRouter()
    usable = profile_mgr.get_usable_profiles(require_verified=True)
    cands = router.rank_candidates(
        TASK_STT,
        usable,
        profile_mgr.resolve_key,
        quota_mgr=quota_mgr,
        free_first=profile_mgr.free_first,
        allow_paid_models=profile_mgr.allow_paid_models,
    )
    if not cands:
        # Check whether usable profiles exist at all vs lacking STT support
        if usable:
            names = ", ".join(sorted({nprov.SUPPORTED_PROVIDER_SPECS[p.provider_id].name for p in usable if p.provider_id in nprov.SUPPORTED_PROVIDER_SPECS}))
            raise nprov.ProviderError(
                nprov.CONN_UNSUPPORTED,
                f"Connected provider ({names}) does not expose a compatible audio transcription model. Connect Gemini or Groq/OpenAI, or type commands directly.",
            )
        raise nprov.ProviderError(
            nprov.CONN_NOT_CONFIGURED,
            "No connected AI API key is active. Open AI Models and click Connect Automatically.",
        )

    last_err: Exception | None = None
    wav_bytes = wav_path.read_bytes()
    for cand in cands[:4]:
        key = profile_mgr.resolve_key(cand.profile)
        t0 = time.monotonic()
        try:
            if cand.profile.provider_id == "gemini":
                heard, cmds, reply = nb.transcribe_wav_with_gemini(
                    wav_path,
                    key,
                    context_text=context_text,
                    model=cand.model_id,
                    language_mode=language_mode,
                    obs_summary=obs_summary,
                )
                if quota_mgr is not None:
                    quota_mgr.record_outcome(
                        cand.profile.profile_id, "gemini", cand.model_id,
                        ok=True, latency_ms=(time.monotonic() - t0) * 1000.0,
                    )
                return heard, cmds, reply

            adapter = nprov.create_adapter(cand.profile.provider_id, cand.profile.base_url, key)
            _record_adapter_usage(quota_mgr, cand.profile.profile_id, cand.profile.provider_id, cand.model_id, adapter)
            heard = adapter.transcribe_audio(cand.model_id, wav_bytes)
            clean = nb.strip_trigger_keyword(heard)
            return heard, ([clean] if clean else []), ""
        except nprov.ProviderError as exc:
            last_err = exc
            if exc.state in (nprov.CONN_QUOTA, nprov.CONN_UNAVAILABLE, nprov.CONN_BILLING):
                continue
            raise
        except Exception as exc:
            last_err = exc
            if quota_mgr is not None:
                quota_mgr.record_outcome(
                    cand.profile.profile_id, cand.profile.provider_id, cand.model_id,
                    ok=False, error_state=nprov.CONN_NETWORK, latency_ms=(time.monotonic() - t0) * 1000.0,
                )
            continue
    if isinstance(last_err, nprov.ProviderError):
        raise last_err
    raise nprov.ProviderError(nprov.CONN_NETWORK, nprov.scrub_text(str(last_err or "Speech transcription failed.")))


def analyze_screen_with_router(
    image_b64: str,
    prompt: str,
    profile_mgr: nprov.ProfileManager,
    quota_mgr: QuotaAndUsageManager | None = None,
    *,
    mime_type: str = "image/png",
    cancel_event: Any = None,
) -> str:
    """Analyze a screenshot via the best eligible connected multimodal vision model."""
    router = IntelligentModelRouter()
    usable = profile_mgr.get_usable_profiles(require_verified=True)
    if not usable:
        raise nprov.ProviderError(nprov.CONN_NOT_CONFIGURED, "No connected AI API key is active.")
    cands = router.rank_candidates(
        TASK_SCREEN_VISION,
        usable,
        profile_mgr.resolve_key,
        quota_mgr=quota_mgr,
        free_first=profile_mgr.free_first,
        allow_paid_models=profile_mgr.allow_paid_models,
    )
    if not cands:
        raise nprov.ProviderError(nprov.CONN_NO_COMPATIBLE, "No connected vision model is currently available.")
    last_err: Exception | None = None
    for cand in cands[:4]:
        if cancel_event is not None and cancel_event.is_set():
            raise nprov.ProviderError(nprov.CONN_NETWORK, "Request cancelled.")
        key = profile_mgr.resolve_key(cand.profile)
        adapter = nprov.create_adapter(cand.profile.provider_id, cand.profile.base_url, key)
        if cancel_event is not None:
            adapter.cancel_event = cancel_event
        t0 = time.monotonic()
        try:
            txt = adapter.analyze_image(cand.model_id, image_b64, prompt, mime_type=mime_type)
            if quota_mgr is not None:
                quota_mgr.record_outcome(
                    cand.profile.profile_id, cand.profile.provider_id, cand.model_id,
                    ok=True, latency_ms=(time.monotonic() - t0) * 1000.0,
                )
            return txt
        except nprov.ProviderError as exc:
            last_err = exc
            if quota_mgr is not None:
                quota_mgr.record_outcome(
                    cand.profile.profile_id, cand.profile.provider_id, cand.model_id,
                    ok=False, error_state=exc.state, latency_ms=(time.monotonic() - t0) * 1000.0,
                )
            if exc.state in (nprov.CONN_QUOTA, nprov.CONN_UNAVAILABLE, nprov.CONN_BILLING, nprov.CONN_UNSUPPORTED):
                continue
            raise
    if isinstance(last_err, nprov.ProviderError):
        raise last_err
    raise nprov.ProviderError(nprov.CONN_UNAVAILABLE, "Screen vision failed across eligible models.")


def locate_screen_target_with_router(
    image_b64: str,
    target_desc: str,
    window_title: str,
    profile_mgr: nprov.ProfileManager,
    quota_mgr: QuotaAndUsageManager | None = None,
    *,
    mime_type: str = "image/png",
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Use active multimodal vision model to visually ground a UI control/icon on screen."""
    prompt = (
        f"Look carefully at this screenshot of the Windows application window '{window_title or 'Desktop'}'. "
        f"Find the clickable UI element, icon, button, tab, link, or navigation entry that best fulfills: '{target_desc}'. "
        "Consider both visible text labels AND recognizable icons without text labels (e.g. chat bubble or paper airplane for Messages/Direct, "
        "magnifying glass for Search, bell for Notifications, house for Home, gear for Settings, back arrow, menu icon, compose/new icon). "
        'Return ONLY valid JSON: {"found": true/false, "x": <integer 0..1000 from left edge>, '
        '"y": <integer 0..1000 from top edge>, "label": "<short visible name or icon meaning>", "reason": "<brief note>"}.'
    )
    raw = analyze_screen_with_router(
        image_b64, prompt, profile_mgr, quota_mgr=quota_mgr, mime_type=mime_type, cancel_event=cancel_event,
    ).strip()
    cleaned = raw
    if "```" in cleaned:
        m_blk = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
        if m_blk:
            cleaned = m_blk.group(1)
    m_obj = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if m_obj:
        cleaned = m_obj.group(0)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            found = bool(data.get("found", False))
            rx = int(round(float(data.get("x", 0))))
            ry = int(round(float(data.get("y", 0))))
            if not (0 <= rx <= 1000 and 0 <= ry <= 1000):
                found = False
            return {
                "found": found,
                "x": max(4, min(996, rx)),
                "y": max(4, min(996, ry)),
                "label": str(data.get("label") or target_desc).strip()[:60],
                "reason": str(data.get("reason") or "").strip()[:120],
            }
    except Exception:
        pass
    return {"found": False, "x": 0, "y": 0, "label": target_desc, "reason": raw[:120] or "Unparseable vision response"}

