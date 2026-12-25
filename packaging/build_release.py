"""Build helper for NOVA Windows releases (PyInstaller + Inno Setup + Portable ZIP + SHA256SUMS)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
VERSION = "2.1.0"
DIST_DIR = ROOT / "dist"
SPEC_PATH = ROOT / "packaging" / "nova.spec"
ISS_PATH = ROOT / "packaging" / "nova_installer.iss"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_portable_zip(src_dir: Path, out_zip: Path) -> None:
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fp in src_dir.rglob("*"):
            if fp.is_file():
                zf.write(fp, fp.relative_to(src_dir.parent))


def main() -> int:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    artifacts: list[Path] = []

    if shutil.which("pyinstaller") or subprocess.call([sys.executable, "-c", "import PyInstaller"], stderr=subprocess.DEVNULL) == 0:
        subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(SPEC_PATH)], cwd=str(ROOT))
    else:
        print("SKIP: PyInstaller is not installed. Install with: pip install pyinstaller")
        return 2

    app_dir = DIST_DIR / "NOVA"
    if not (app_dir / "NOVA.exe").is_file():
        print("ERROR: dist/NOVA/NOVA.exe was not generated.")
        return 1

    # Portable ZIP
    portable_zip = DIST_DIR / f"NOVA-Portable-v{VERSION}-x64.zip"
    build_portable_zip(app_dir, portable_zip)
    artifacts.append(portable_zip)
    print(f"BUILT: {portable_zip.name} ({portable_zip.stat().st_size / (1024*1024):.2f} MB)")

    # Inno Setup Installer
    iscc = shutil.which("ISCC") or shutil.which("iscc")
    if not iscc:
        for cand in (
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
            Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
            Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        ):
            if cand.is_file():
                iscc = str(cand)
                break
    if iscc:
        subprocess.check_call([iscc, f"/DMyAppVersion={VERSION}", str(ISS_PATH)], cwd=str(ROOT))
        setup_exe = DIST_DIR / f"NOVA-Setup-v{VERSION}-x64.exe"
        if setup_exe.is_file():
            artifacts.append(setup_exe)
            print(f"BUILT: {setup_exe.name} ({setup_exe.stat().st_size / (1024*1024):.2f} MB)")
    else:
        print("SKIP: Inno Setup (ISCC) is not installed.")

    # SHA256SUMS.txt
    sums_path = DIST_DIR / "SHA256SUMS.txt"
    lines = [f"{sha256_file(a)}  {a.name}" for a in artifacts]
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"WROTE: {sums_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
