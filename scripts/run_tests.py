"""Single-command runner for all NOVA automated test suites (isolated, no mic/network)."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SUITES = [
    ROOT / "tests" / "test_nova_skydive_core.py",
    ROOT / "tests" / "test_nova_providers.py",
    ROOT / "tests" / "test_nova_regressions.py",
]


def main() -> int:
    env = os.environ.copy()
    env["NOVA_NO_TRAY"] = "1"
    for suite in SUITES:
        print(f"=== Running {suite.name} ===", flush=True)
        rc = subprocess.call([sys.executable, str(suite)], env=env)
        if rc != 0:
            print(f"FAILED: {suite.name} (exit {rc})")
            return rc
    print("\nALL NOVA TEST SUITES PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
