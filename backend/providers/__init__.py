"""backend.providers — Universal BYOK adapters, discovery, roles, profiles & fallback."""

import backend  # noqa: F401
from nova_providers import (
    CONN_STATE_LABELS,
    MODEL_ROLES,
    PROVIDER_SPECS,
    AnthropicNativeAdapter,
    GeminiNativeAdapter,
    ModelCapabilities,
    ModelInfo,
    OllamaAdapter,
    OpenAICompatibleAdapter,
    ProfileManager,
    ProviderAdapter,
    ProviderError,
    ProviderProfile,
    ProviderSpec,
    classify_http_error,
    create_adapter,
    http_json_request,
    validate_base_url,
)

__all__ = [
    "PROVIDER_SPECS", "MODEL_ROLES", "CONN_STATE_LABELS",
    "ProviderSpec", "ProviderAdapter", "GeminiNativeAdapter", "AnthropicNativeAdapter",
    "OpenAICompatibleAdapter", "OllamaAdapter", "create_adapter",
    "ModelInfo", "ModelCapabilities", "ProviderProfile", "ProfileManager",
    "ProviderError", "classify_http_error", "http_json_request", "validate_base_url",
]
