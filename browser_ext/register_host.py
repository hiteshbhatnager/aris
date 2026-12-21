"""Current-user installer for NOVA Chrome/Edge Native Messaging Host (no admin required).

Usage:
    C:\\Python314\\python.exe "d:\\ai projects\\sky dive\\browser_ext\\register_host.py" <EXTENSION_ID>
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

if os.name == "nt":
    import winreg

EXT_DIR = Path(__file__).resolve().parent
APP_DIR = EXT_DIR.parent / "app"
HOST_NAME = "com.nova.browser_bridge"
HOST_SCRIPT = APP_DIR / "nova_native_host.py"
WRAPPER_BAT = APP_DIR / "nova_native_host.bat"
MANIFEST_PATH = APP_DIR / f"{HOST_NAME}.json"


def register(extension_id: str) -> None:
    ext_id = extension_id.strip().lower()
    if not re.fullmatch(r"[a-p]{32}", ext_id):
        raise ValueError(f"Invalid Chrome/Edge extension ID: {ext_id!r} (expected 32 chars a-p)")

    WRAPPER_BAT.write_text(
        f'@echo off\r\n"C:\\Python314\\python.exe" "{HOST_SCRIPT}"\r\n',
        encoding="utf-8",
    )
    manifest = {
        "name": HOST_NAME,
        "description": "NOVA Browser Bridge Native Messaging Host",
        "path": str(WRAPPER_BAT),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{ext_id}/"],
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if os.name == "nt":
        for root in (
            rf"Software\Google\Chrome\NativeMessagingHosts\{HOST_NAME}",
            rf"Software\Microsoft\Edge\NativeMessagingHosts\{HOST_NAME}",
        ):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, root) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(MANIFEST_PATH))
    print(f"Registered {HOST_NAME} for extension {ext_id}")
    print(f"Manifest: {MANIFEST_PATH}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    register(sys.argv[1])
