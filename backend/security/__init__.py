"""backend.security — Credential storage, DPAPI, action safety, takeover & privacy."""

import backend  # noqa: F401
from nova_backend import is_destructive_command
from nova_credentials import (
    delete_credential,
    dpapi_protect,
    dpapi_unprotect,
    has_credential,
    load_credential,
    mask_secret,
    store_credential,
)
from nova_safety import (
    ActionSafetyEvaluator,
    SafetyDecision,
    UserTakeoverGuard,
    is_credential_window,
    is_prompt_injection_suspect,
)

__all__ = [
    "store_credential", "load_credential", "delete_credential", "has_credential",
    "dpapi_protect", "dpapi_unprotect", "mask_secret",
    "ActionSafetyEvaluator", "SafetyDecision", "UserTakeoverGuard",
    "is_credential_window", "is_prompt_injection_suspect", "is_destructive_command",
]
