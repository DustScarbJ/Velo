"""Mihomo Sidecar process manager, Local API client, and Windows UAC/TUN helpers."""
from __future__ import annotations

import ctypes
import json
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

from src.storage import Storage, redact_secrets


def get_core_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "core"
    return Path(__file__).resolve().parent.parent / "core"


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """Trigger Windows UAC prompt to relaunch the current application with admin rights."""
    try:
        exe = sys.executable
        args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
        params = " ".join(f'"{a}"' for a in args)
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        return int(ret) > 32
    except Exception:
        return False


def find_free_port(start: int = 19090) -> int:
    for port in range(start, start + 200):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("无法找到可用的本地控制端口")


class MihomoKernel:
    def __init__(self, storage: Storage) -> None:
        self.storage = storage
        self.core_dir = get_core_dir()
        self.mihomo_exe = self.core_dir / "mihomo.exe"
        self.wintun_dll = self.core_dir / "wintun.dll"
        self.country_mmdb = self.core_dir / "Country.mmdb"
        self.workdir = storage.workdir
        self.runtime_yaml = self.workdir / "runtime.yaml"

        self._proc: Optional[subprocess.Popen[str]] = None
        self._ctrl_port: int = 19090
        self._secret: str = ""
        self._output_tail: Deque[str] = deque(maxlen=200)
        self._lock = threading.RLock()
        self._reader_thread: Optional[threading.Thread] = None
        self._up_bps: int = 0
        self._down_bps: int = 0
        self._session_up_bytes: int = 0
        self._session_down_bytes: int = 0
        self._pending_up_bytes: int = 0
        self._pending_down_bytes: int = 0
        self._traffic_stop = threading.Event()
        self._traffic_thread: Optional[threading.Thread] = None

    @property
    def ctrl_port(self) -> int:
        return self._ctrl_port

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._ctrl_port}"

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self._secret}"}

    def ensure_core_files(self) -> None:
        if not self.mihomo_exe.exists():
            raise FileNotFoundError(f"未找到内置内核: {self.mihomo_exe}")
        self.workdir.mkdir(parents=True, exist_ok=True)
        for asset in (self.wintun_dll, self.country_mmdb):
            if asset.exists():
                dst = self.workdir / asset.name
                if not dst.exists() or dst.stat().st_size != asset.stat().st_size:
                    shutil.copy2(asset, dst)

    def validate_config(self, yaml_path: Optional[Path] = None) -> Tuple[bool, str]:
        self.ensure_core_files()
        target = yaml_path or self.runtime_yaml
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            [str(self.mihomo_exe), "-t", "-d", str(self.workdir), "-f", str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=creation_flags,
        )
        out = redact_secrets((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        return res.returncode == 0, out

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def get_recent_output(self) -> List[str]:
        with self._lock:
            return list(self._output_tail)

    def _read_stdout(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            clean = redact_secrets(line.rstrip("\r\n"))
            if clean:
                with self._lock:
                    self._output_tail.append(clean)

    def start(self, ctrl_port: int, secret: str, timeout_sec: float = 10.0) -> None:
        self.ensure_core_files()
        with self._lock:
            if self.is_running():
                self.stop()
            self._ctrl_port = ctrl_port
            self._secret = secret
            self._output_tail.clear()
            self._session_up_bytes = 0
            self._session_down_bytes = 0
            self._pending_up_bytes = 0
            self._pending_down_bytes = 0

            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._proc = subprocess.Popen(
                [str(self.mihomo_exe), "-d", str(self.workdir), "-f", str(self.runtime_yaml)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creation_flags,
            )
            self._reader_thread = threading.Thread(
                target=self._read_stdout, args=(self._proc,), daemon=True
            )
            self._reader_thread.start()

        deadline = time.monotonic() + timeout_sec
        last_err = ""
        while time.monotonic() < deadline:
            if not self.is_running():
                tail = "\n".join(self.get_recent_output()[-10:])
                raise RuntimeError(f"内置内核启动失败并退出:\n{tail}")
            try:
                ver = self.get_version()
                if ver:
                    self.storage.append_log("INFO", "kernel", f"Mihomo 内核已启动: {ver.get('version', 'unknown')}")
                    self._start_traffic_stream()
                    return
            except Exception as e:
                last_err = str(e)
            time.sleep(0.25)

        self.stop()
        raise RuntimeError(f"内置内核 API 响应超时: {last_err}")

    def stop(self) -> None:
        self._traffic_stop.set()
        self._up_bps = 0
        self._down_bps = 0
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass
            self.storage.append_log("INFO", "kernel", "Mihomo 内核已停止")

    def get_traffic(self) -> Tuple[int, int]:
        return self._up_bps, self._down_bps

    def get_session_traffic(self) -> Tuple[int, int]:
        return self._session_up_bytes, self._session_down_bytes

    def consume_traffic_delta(self) -> Tuple[int, int]:
        with self._lock:
            u, d = self._pending_up_bytes, self._pending_down_bytes
            self._pending_up_bytes = 0
            self._pending_down_bytes = 0
            return u, d

    def _start_traffic_stream(self) -> None:
        self._traffic_stop.clear()
        if self._traffic_thread and self._traffic_thread.is_alive():
            return
        self._traffic_thread = threading.Thread(target=self._traffic_loop, daemon=True)
        self._traffic_thread.start()

    def _traffic_loop(self) -> None:
        while not self._traffic_stop.is_set() and self.is_running():
            try:
                timeout = httpx.Timeout(connect=3.0, read=5.0, write=3.0, pool=3.0)
                with httpx.Client(timeout=timeout, trust_env=False) as client:
                    with client.stream("GET", f"{self.base_url}/traffic", headers=self._headers()) as resp:
                        if resp.status_code != 200:
                            time.sleep(1.0)
                            continue
                        for line in resp.iter_lines():
                            if self._traffic_stop.is_set() or not self.is_running():
                                break
                            if not line:
                                continue
                            try:
                                data = json.loads(line)
                                up = max(0, int(data.get("up", 0)))
                                down = max(0, int(data.get("down", 0)))
                                self._up_bps = up
                                self._down_bps = down
                                with self._lock:
                                    self._session_up_bytes += up
                                    self._session_down_bytes += down
                                    self._pending_up_bytes += up
                                    self._pending_down_bytes += down
                            except Exception:
                                pass
            except Exception:
                self._up_bps = 0
                self._down_bps = 0
                if self._traffic_stop.wait(1.0):
                    break

    # ---- Local HTTP API ----
    def _request(self, method: str, path: str, json_body: Any = None, params: Dict[str, Any] | None = None, timeout: float = 5.0) -> Any:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.request(
                method,
                f"{self.base_url}{path}",
                headers=self._headers(),
                json=json_body,
                params=params,
            )
            resp.raise_for_status()
            if resp.content:
                return resp.json()
            return {}

    def get_version(self) -> Dict[str, Any]:
        return self._request("GET", "/version", timeout=2.0)

    def get_configs(self) -> Dict[str, Any]:
        return self._request("GET", "/configs", timeout=3.0)

    def patch_configs(self, payload: Dict[str, Any]) -> None:
        self._request("PATCH", "/configs", json_body=payload, timeout=5.0)

    def reload_configs(self, yaml_path: Optional[Path] = None) -> None:
        target = str(yaml_path or self.runtime_yaml)
        self._request("PUT", "/configs", params={"force": "true"}, json_body={"path": target}, timeout=8.0)

    def get_proxy_group(self, group_name: str) -> Dict[str, Any]:
        return self._request("GET", f"/proxies/{quote(group_name, safe='')}", timeout=3.0)

    def select_proxy(self, group_name: str, node_name: str) -> None:
        self._request(
            "PUT",
            f"/proxies/{quote(group_name, safe='')}",
            json_body={"name": node_name},
            timeout=5.0,
        )

    def test_node_delay(self, node_name: str, test_url: str, timeout_ms: int) -> Optional[int]:
        try:
            data = self._request(
                "GET",
                f"/proxies/{quote(node_name, safe='')}/delay",
                params={"url": test_url, "timeout": str(timeout_ms)},
                timeout=(timeout_ms / 1000.0) + 2.0,
            )
            delay = data.get("delay")
            return int(delay) if delay and int(delay) > 0 else None
        except Exception:
            return None

    def verify_tun_active(self) -> Tuple[bool, str]:
        """Verify Mihomo reports TUN enabled and no Wintun/TUN error occurred."""
        if not self.is_running():
            return False, "内核未运行"
        try:
            cfg = self.get_configs()
            tun = cfg.get("tun", {})
            if not isinstance(tun, dict) or not tun.get("enable"):
                return False, "内核配置中 TUN 未启用"
        except Exception as e:
            return False, f"无法读取内核 TUN 状态: {e}"

        recent = "\n".join(self.get_recent_output()[-40:])
        for err_kw in ("Start TUN listening error", "CreateTUN", "Access is denied", "wintun"):
            for line in recent.splitlines():
                low = line.lower()
                if err_kw.lower() in low and ("error" in low or "fail" in low or "denied" in low):
                    return False, f"TUN 启动异常: {line}"

        return True, "TUN 虚拟网卡已就绪"
