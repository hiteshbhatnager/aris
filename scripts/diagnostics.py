"""Sanitized diagnostic summary script (never reads or prints API keys or raw logs)."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backend.core
import backend.providers
from backend.core.paths import DEFAULTS_CONFIG_PATH, PROJECT_ROOT, get_runtime_dir


def main() -> int:
    print(f"NOVA Version   : {backend.core.APP_VERSION}")
    print(f"Python         : {sys.version.split()[0]}")
    print(f"Project Root   : {PROJECT_ROOT}")
    print(f"Runtime Dir    : {get_runtime_dir()}")
    print(f"Defaults Config: {DEFAULTS_CONFIG_PATH.is_file()}")
    print(f"Providers Reg  : {len(backend.providers.PROVIDER_SPECS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
