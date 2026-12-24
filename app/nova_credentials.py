"""
nova_credentials.py — Secure Per-User Credential Storage (Windows Credential Manager + DPAPI)
===========================================================================================
Zero external pip dependencies (Python stdlib + ctypes Win32 APIs only).

Security guarantees:
- Secrets are NEVER stored in plaintext in nova_prefs.json, nova_profiles.json, SQLite, or logs.
- Every credential is bound to its intended (provider_id, base_url) tuple and refused if mismatched.
- Uses Windows Credential Manager (CredWriteW / CredReadW / CredDeleteW) with proper 64-bit ctypes.
- Includes Windows DPAPI helper (CryptProtectData / CryptUnprotectData) for current-user encryption.
- Provides a clean in-memory backend toggle (`use_memory_store()`) for isolated unit tests.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import threading
from urllib.parse import urlparse

TARGET_PREFIX = "NOVA_BYOK:"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
CRED_MAX_CREDENTIAL_BLOB_SIZE = 5 * 512

_mem_lock = threading.Lock()
_mem_mode = False
_mem_store: dict[str, dict[str, str]] = {}


def set_memory_backend_for_tests(enabled: bool) -> None:
    """Enable an isolated in-memory credential store (never touches Windows CredMan)."""
    global _mem_mode
    with _mem_lock:
        _mem_mode = bool(enabled)
        if not enabled:
            _mem_store.clear()


def normalize_endpoint_key(base_url: str) -> str:
    """Canonical origin+path key so credentials bind strictly to their intended endpoint."""
    raw = (base_url or "").strip().rstrip("/")
    if not raw:
        return ""
    p = urlparse(raw)
    scheme = (p.scheme or "").lower()
    netloc = (p.netloc or "").lower()
    path = (p.path or "").rstrip("/")
    return f"{scheme}://{netloc}{path}"


def mask_secret(secret: str) -> str:
    """Return a non-recoverable display mask for UI/logging."""
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "•" * len(s)
    return f"{s[:3]}{'•' * 8}{s[-3:]}"


def _target_name(profile_id: str) -> str:
    clean = "".join(ch for ch in (profile_id or "").strip() if ch.isalnum() or ch in ("-", "_", "."))
    if not clean:
        raise ValueError("Invalid profile_id for credential storage.")
    return f"{TARGET_PREFIX}{clean}"


if os.name == "nt":
    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

    def _advapi32() -> ctypes.WinDLL:
        dll = ctypes.windll.advapi32
        dll.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
        dll.CredWriteW.restype = wintypes.BOOL
        dll.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
        dll.CredReadW.restype = wintypes.BOOL
        dll.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        dll.CredDeleteW.restype = wintypes.BOOL
        dll.CredFree.argtypes = [ctypes.c_void_p]
        dll.CredFree.restype = None
        return dll

    def _crypt32() -> tuple[ctypes.WinDLL, ctypes.WinDLL]:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
        ]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        return crypt32, kernel32


def dpapi_protect(plaintext: bytes) -> bytes:
    """Encrypt bytes for the current Windows user using DPAPI (CryptProtectData)."""
    if os.name != "nt" or not plaintext:
        return plaintext
    crypt32, kernel32 = _crypt32()
    in_buf = (ctypes.c_ubyte * len(plaintext)).from_buffer_copy(plaintext)
    in_blob = _DATA_BLOB(len(plaintext), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_ubyte)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), "NOVA_BYOK", None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("Windows DPAPI CryptProtectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(ciphertext: bytes) -> bytes:
    """Decrypt bytes previously protected for the current Windows user using DPAPI."""
    if os.name != "nt" or not ciphertext:
        return ciphertext
    crypt32, kernel32 = _crypt32()
    in_buf = (ctypes.c_ubyte * len(ciphertext)).from_buffer_copy(ciphertext)
    in_blob = _DATA_BLOB(len(ciphertext), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_ubyte)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("Windows DPAPI CryptUnprotectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def store_credential(profile_id: str, api_key: str, provider_id: str, base_url: str) -> bool:
    """Store an API key bound to (provider_id, base_url) in Windows Credential Manager."""
    target = _target_name(profile_id)
    key = (api_key or "").strip()
    if not key:
        return delete_credential(profile_id)
    meta = json.dumps({
        "provider_id": (provider_id or "").strip().lower(),
        "endpoint": normalize_endpoint_key(base_url),
    }, separators=(",", ":"))

    with _mem_lock:
        if _mem_mode:
            _mem_store[target] = {"secret": key, "meta": meta}
            return True

    if os.name != "nt":
        return False

    blob_bytes = key.encode("utf-8")
    if len(blob_bytes) > CRED_MAX_CREDENTIAL_BLOB_SIZE:
        raise ValueError("API key exceeds Windows Credential Manager maximum size.")
    buf = (ctypes.c_ubyte * len(blob_bytes)).from_buffer_copy(blob_bytes)
    cred = _CREDENTIALW()
    cred.Type = CRED_TYPE_GENERIC
    cred.TargetName = target
    cred.Comment = meta
    cred.UserName = (provider_id or "nova").strip().lower()
    cred.CredentialBlobSize = len(blob_bytes)
    cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
    cred.Persist = CRED_PERSIST_LOCAL_MACHINE
    return bool(_advapi32().CredWriteW(ctypes.byref(cred), 0))


def load_credential(
    profile_id: str,
    expected_provider_id: str,
    expected_base_url: str,
) -> str | None:
    """Retrieve a stored API key ONLY if its bound (provider_id, endpoint) matches."""
    target = _target_name(profile_id)
    exp_prov = (expected_provider_id or "").strip().lower()
    exp_ep = normalize_endpoint_key(expected_base_url)

    with _mem_lock:
        if _mem_mode:
            entry = _mem_store.get(target)
            if not entry:
                return None
            meta_raw = entry.get("meta") or "{}"
            secret = entry.get("secret") or ""
            try:
                meta = json.loads(meta_raw)
            except Exception:
                return None
            if meta.get("provider_id") != exp_prov or meta.get("endpoint") != exp_ep:
                return None
            return secret or None

    if os.name != "nt":
        return None

    dll = _advapi32()
    cred_ptr = ctypes.POINTER(_CREDENTIALW)()
    if not dll.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr)):
        return None
    try:
        cred = cred_ptr.contents
        try:
            meta = json.loads(cred.Comment or "{}")
        except Exception:
            return None
        if meta.get("provider_id") != exp_prov or meta.get("endpoint") != exp_ep:
            # Strict credential binding: refuse to return key for a different provider/endpoint!
            return None
        if not cred.CredentialBlob or cred.CredentialBlobSize <= 0:
            return None
        raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
        return raw.decode("utf-8", errors="strict") or None
    except Exception:
        return None
    finally:
        dll.CredFree(cred_ptr)


def delete_credential(profile_id: str) -> bool:
    """Delete a stored credential for profile_id."""
    target = _target_name(profile_id)
    with _mem_lock:
        if _mem_mode:
            _mem_store.pop(target, None)
            return True
    if os.name != "nt":
        return False
    dll = _advapi32()
    ok = bool(dll.CredDeleteW(target, CRED_TYPE_GENERIC, 0))
    if not ok:
        # ERROR_NOT_FOUND (1168) counts as cleanly deleted
        return ctypes.GetLastError() == 1168
    return True


def has_credential(profile_id: str) -> bool:
    """Check whether a credential exists WITHOUT returning or decrypting the secret."""
    try:
        target = _target_name(profile_id)
    except ValueError:
        return False
    with _mem_lock:
        if _mem_mode:
            return target in _mem_store
    if os.name != "nt":
        return False
    dll = _advapi32()
    cred_ptr = ctypes.POINTER(_CREDENTIALW)()
    if not dll.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr)):
        return False
    dll.CredFree(cred_ptr)
    return True


def list_stored_profile_metadata() -> list[tuple[str, dict[str, str]]]:
    """List saved NOVA profile IDs and bound metadata WITHOUT ever returning secret keys."""
    with _mem_lock:
        if _mem_mode:
            out: list[tuple[str, dict[str, str]]] = []
            for target, entry in _mem_store.items():
                if not target.startswith(TARGET_PREFIX):
                    continue
                pid = target[len(TARGET_PREFIX):]
                try:
                    meta = json.loads(entry.get("meta") or "{}")
                except Exception:
                    meta = {}
                if isinstance(meta, dict):
                    out.append((pid, {str(k): str(v) for k, v in meta.items()}))
            return out

    if os.name != "nt":
        return []

    dll = ctypes.windll.advapi32
    dll.CredEnumerateW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)))]
    dll.CredEnumerateW.restype = wintypes.BOOL
    dll.CredFree.argtypes = [ctypes.c_void_p]
    dll.CredFree.restype = None

    count = wintypes.DWORD(0)
    creds_ptr = ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))()
    if not dll.CredEnumerateW(f"{TARGET_PREFIX}*", 0, ctypes.byref(count), ctypes.byref(creds_ptr)):
        return []
    out: list[tuple[str, dict[str, str]]] = []
    try:
        for idx in range(int(count.value)):
            c = creds_ptr[idx].contents
            tname = str(c.TargetName or "")
            if not tname.startswith(TARGET_PREFIX):
                continue
            pid = tname[len(TARGET_PREFIX):]
            try:
                meta = json.loads(c.Comment or "{}")
            except Exception:
                meta = {}
            if isinstance(meta, dict):
                out.append((pid, {str(k): str(v) for k, v in meta.items()}))
        return out
    finally:
        dll.CredFree(creds_ptr)
