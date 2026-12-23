"""Safe temporary-file cleanup script.

Never deletes credentials, SQLite conversation memory, user preferences, or source files.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.paths import TEMP_DIR

SAFE_TEMP_NAMES = ("nova_voice.wav", "nova_voice.8k.wav", "nova_mic_test.wav")


def main() -> int:
    removed = 0
    tmp_root = Path(tempfile.gettempdir())
    for name in SAFE_TEMP_NAMES:
        fp = tmp_root / name
        if fp.is_file():
            try:
                fp.unlink()
                removed += 1
            except Exception:
                pass
    if TEMP_DIR.is_dir():
        for child in TEMP_DIR.iterdir():
            if child.is_file() and child.suffix in (".tmp", ".wav"):
                try:
                    child.unlink()
                    removed += 1
                except Exception:
                    pass
    print(f"SAFE_CLEANUP=OK removed={removed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
