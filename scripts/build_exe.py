"""Build standalone Windows executable via PyInstaller."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import __version__


def main() -> int:
    app_name = f"Velo_v{__version__}"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--uac-admin",
        "--name",
        app_name,
        "--icon",
        f"{ROOT / 'assets' / 'velo.ico'}",
        "--hidden-import",
        "pystray._win32",
        "--collect-all",
        "webview",
        "--add-data",
        f"{ROOT / 'assets'};assets",
        "--add-data",
        f"{ROOT / 'src' / 'ui' / 'web'};src/ui/web",
        "--add-binary",
        f"{ROOT / 'core' / 'mihomo.exe'};core",
        "--add-binary",
        f"{ROOT / 'core' / 'wintun.dll'};core",
        "--add-data",
        f"{ROOT / 'core' / 'Country.mmdb'};core",
        str(ROOT / "run.py"),
    ]
    print("Running:", " ".join(cmd))
    return subprocess.call(cmd, cwd=str(ROOT))


if __name__ == "__main__":
    raise SystemExit(main())
