"""Enumerate running Windows desktop applications and extract .exe icons."""
from __future__ import annotations

import base64
import ctypes
import io
import os
import socket
from ctypes import wintypes
from pathlib import Path
from typing import Dict, List

import psutil
from PIL import Image

from src.models import AppMatchType, AppRule

_ICON_CACHE: Dict[str, str] = {}


class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class _BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wintypes.LONG),
        ("bmWidth", wintypes.LONG),
        ("bmHeight", wintypes.LONG),
        ("bmWidthBytes", wintypes.LONG),
        ("bmPlanes", wintypes.WORD),
        ("bmBitsPixel", wintypes.WORD),
        ("bmBits", ctypes.c_void_p),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def extract_exe_icon_data_uri(exe_path: str) -> str:
    """Extract the primary icon of a Windows .exe as a base64 PNG data URI."""
    key = exe_path.strip().lower()
    if not key or not os.path.exists(exe_path):
        return ""
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]

    shell32 = ctypes.windll.shell32
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    large = (wintypes.HICON * 1)()
    small = (wintypes.HICON * 1)()
    hicon = None
    hdc = None
    try:
        count = shell32.ExtractIconExW(exe_path, 0, large, small, 1)
        if count <= 0 or not large[0]:
            _ICON_CACHE[key] = ""
            return ""
        hicon = large[0]
        if small[0]:
            user32.DestroyIcon(small[0])

        ii = _ICONINFO()
        if not user32.GetIconInfo(hicon, ctypes.byref(ii)):
            _ICON_CACHE[key] = ""
            return ""
        try:
            hbm = ii.hbmColor or ii.hbmMask
            bm = _BITMAP()
            if not gdi32.GetObjectW(hbm, ctypes.sizeof(bm), ctypes.byref(bm)):
                _ICON_CACHE[key] = ""
                return ""
            w, h = int(bm.bmWidth), int(bm.bmHeight)
            if w <= 0 or h <= 0:
                _ICON_CACHE[key] = ""
                return ""

            bmi = _BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.biWidth = w
            bmi.biHeight = -h  # top-down
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0  # BI_RGB

            buf = ctypes.create_string_buffer(w * h * 4)
            hdc = user32.GetDC(0)
            lines = gdi32.GetDIBits(hdc, hbm, 0, h, buf, ctypes.byref(bmi), 0)
            if lines <= 0:
                _ICON_CACHE[key] = ""
                return ""

            img = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1)
            out = io.BytesIO()
            img.save(out, format="PNG")
            uri = "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")
            _ICON_CACHE[key] = uri
            return uri
        finally:
            if ii.hbmColor:
                gdi32.DeleteObject(ii.hbmColor)
            if ii.hbmMask:
                gdi32.DeleteObject(ii.hbmMask)
    except Exception:
        _ICON_CACHE[key] = ""
        return ""
    finally:
        if hdc:
            user32.ReleaseDC(0, hdc)
        if hicon:
            user32.DestroyIcon(hicon)

_SYSTEM_DIRS = (
    r"c:\windows\system32",
    r"c:\windows\syswow64",
    r"c:\windows\winsxs",
)


def scan_running_apps(include_system: bool = False) -> List[Dict[str, str]]:
    """Return deduplicated list of running apps with name, exe_path, and install_dir."""
    by_exe: Dict[str, Dict[str, str]] = {}
    self_pid = os.getpid()

    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            if proc.info["pid"] == self_pid:
                continue
            exe = proc.info.get("exe") or ""
            if not exe:
                continue
            low = exe.lower()
            if not include_system and any(low.startswith(sd) for sd in _SYSTEM_DIRS):
                continue
            if "mihomo.exe" in low:
                continue
            p = Path(exe)
            key = low
            if key not in by_exe:
                display = p.stem
                by_exe[key] = {
                    "display_name": display,
                    "process_name": p.name,
                    "exe_path": str(p),
                    "install_dir": str(p.parent),
                }
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    return sorted(by_exe.values(), key=lambda x: x["display_name"].lower())


def check_local_internet(timeout_sec: float = 2.5) -> bool:
    """Test direct local internet connectivity (without proxy) to distinguish local outage vs provider outage."""
    targets = [("223.5.5.5", 53), ("119.29.29.29", 53), ("114.114.114.114", 53)]
    for host, port in targets:
        try:
            with socket.create_connection((host, port), timeout=timeout_sec):
                return True
        except OSError:
            continue
    return False


def _matches_app_rule(proc_name: str, proc_exe: str, rule: AppRule) -> bool:
    if not rule.enabled or not rule.exe_path.strip():
        return False
    exe_low = proc_exe.lower()
    rule_exe = rule.exe_path.strip().lower()
    if rule.match_type == AppMatchType.DIR_REGEX:
        parent = str(Path(rule_exe).parent).rstrip("\\/") + "\\"
        return exe_low.startswith(parent)
    if rule.match_type == AppMatchType.EXE_PATH:
        return exe_low == rule_exe
    return proc_name.lower() == Path(rule_exe).name.lower()


def terminate_app_rules(app_rules: List[AppRule]) -> List[str]:
    """Terminate running processes matching enabled AppRules to prevent real-IP leakage."""
    enabled = [r for r in app_rules if r.enabled and r.exe_path.strip()]
    if not enabled:
        return []

    self_pid = os.getpid()
    targets: List[psutil.Process] = []
    terminated: List[str] = []

    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            if proc.info["pid"] == self_pid:
                continue
            exe = proc.info.get("exe") or ""
            name = proc.info.get("name") or ""
            if not exe or "mihomo.exe" in exe.lower():
                continue
            if any(_matches_app_rule(name, exe, r) for r in enabled):
                proc.terminate()
                targets.append(proc)
                terminated.append(f"{name} (PID {proc.info['pid']})")
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    if targets:
        _, alive = psutil.wait_procs(targets, timeout=2.0)
        for p in alive:
            try:
                p.kill()
            except Exception:
                pass

    return terminated
