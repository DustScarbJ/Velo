"""Download and extract Mihomo (v1.19.34) and Wintun (0.14.1) into core/."""
from __future__ import annotations

import io
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

MIHOMO_VERSION = "v1.19.34"
MIHOMO_URL = f"https://github.com/MetaCubeX/mihomo/releases/download/{MIHOMO_VERSION}/mihomo-windows-amd64-{MIHOMO_VERSION}.zip"
WINTUN_URL = "https://www.wintun.net/builds/wintun-0.14.1.zip"
MMDB_URLS = [
    "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@release/country.mmdb",
    "https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/country.mmdb",
]

ROOT_DIR = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT_DIR / "core"


def download_bytes(url: str, label: str) -> bytes:
    print(f"[download_core] Downloading {label} from {url} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "PureProxy-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    print(f"[download_core] Downloaded {label}: {len(data):,} bytes")
    return data


def ensure_mihomo(force: bool = False) -> Path:
    CORE_DIR.mkdir(parents=True, exist_ok=True)
    target = CORE_DIR / "mihomo.exe"
    if target.exists() and not force:
        print(f"[download_core] {target} already exists, skipping.")
        return target

    data = download_bytes(MIHOMO_URL, "Mihomo")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        exe_names = [n for n in zf.namelist() if n.lower().endswith(".exe")]
        if not exe_names:
            raise RuntimeError(f"No .exe found in Mihomo archive: {zf.namelist()}")
        with zf.open(exe_names[0]) as src, open(target, "wb") as dst:
            dst.write(src.read())
    print(f"[download_core] Extracted {target}")
    return target


def ensure_wintun(force: bool = False) -> Path:
    CORE_DIR.mkdir(parents=True, exist_ok=True)
    target = CORE_DIR / "wintun.dll"
    if target.exists() and not force:
        print(f"[download_core] {target} already exists, skipping.")
        return target

    data = download_bytes(WINTUN_URL, "Wintun")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        dll_names = [n for n in zf.namelist() if n.lower().endswith("amd64/wintun.dll")]
        if not dll_names:
            raise RuntimeError(f"No amd64/wintun.dll found in Wintun archive: {zf.namelist()}")
        with zf.open(dll_names[0]) as src, open(target, "wb") as dst:
            dst.write(src.read())
    print(f"[download_core] Extracted {target}")
    return target


def ensure_mmdb(force: bool = False) -> Path:
    CORE_DIR.mkdir(parents=True, exist_ok=True)
    target = CORE_DIR / "Country.mmdb"
    if target.exists() and not force:
        print(f"[download_core] {target} already exists, skipping.")
        return target

    last_err: Exception | None = None
    for url in MMDB_URLS:
        try:
            data = download_bytes(url, "Country.mmdb")
            if len(data) < 500_000:
                raise RuntimeError(f"Downloaded Country.mmdb too small ({len(data)} bytes)")
            target.write_bytes(data)
            print(f"[download_core] Saved {target}")
            return target
        except Exception as exc:
            last_err = exc
            print(f"[download_core] Fallback from {url}: {exc}")
    raise RuntimeError(f"Failed to download Country.mmdb: {last_err}")


def main() -> int:
    force = "--force" in sys.argv
    ensure_mihomo(force=force)
    ensure_wintun(force=force)
    ensure_mmdb(force=force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
