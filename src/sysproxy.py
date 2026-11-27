"""Windows System Proxy manager with snapshot & crash recovery."""
from __future__ import annotations

import ctypes
from typing import Any, Dict, Tuple

from src.storage import Storage

_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
_INTERNET_OPTION_SETTINGS_CHANGED = 39
_INTERNET_OPTION_REFRESH = 37


def _refresh_wininet() -> None:
    try:
        wininet = ctypes.windll.wininet
        wininet.InternetSetOptionW(0, _INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        wininet.InternetSetOptionW(0, _INTERNET_OPTION_REFRESH, 0, 0)
    except Exception:
        pass


def _read_registry_proxy() -> Dict[str, Any]:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_READ) as key:
        def _get(name: str, default: Any) -> Any:
            try:
                val, _ = winreg.QueryValueEx(key, name)
                return val
            except FileNotFoundError:
                return default

        return {
            "ProxyEnable": int(_get("ProxyEnable", 0)),
            "ProxyServer": str(_get("ProxyServer", "")),
            "ProxyOverride": str(_get("ProxyOverride", "")),
        }


def _write_registry_proxy(enable: int, server: str, override: str) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, int(enable))
        if server:
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, server)
        else:
            try:
                winreg.DeleteValue(key, "ProxyServer")
            except FileNotFoundError:
                pass
        if override:
            winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, override)
    _refresh_wininet()


class SystemProxyManager:
    def __init__(self, storage: Storage) -> None:
        self.storage = storage

    def recover_if_dirty(self) -> bool:
        """Restore original Windows proxy settings if previous run crashed."""
        state = self.storage.load_recovery_state()
        if not state or not state.get("dirty"):
            return False
        orig = state.get("original_proxy", {})
        try:
            _write_registry_proxy(
                enable=int(orig.get("ProxyEnable", 0)),
                server=str(orig.get("ProxyServer", "")),
                override=str(orig.get("ProxyOverride", "")),
            )
            self.storage.clear_recovery_state()
            self.storage.append_log("WARN", "sysproxy", "检测到上次异常退出，已自动恢复原系统代理设置")
            return True
        except Exception as e:
            self.storage.append_log("ERROR", "sysproxy", f"恢复系统代理失败: {e}")
            return False

    def enable(self, port: int) -> Tuple[bool, str]:
        try:
            state = self.storage.load_recovery_state()
            if not state or not state.get("dirty"):
                orig = _read_registry_proxy()
                self.storage.save_recovery_state({"dirty": True, "original_proxy": orig})

            override = "localhost;127.*;10.*;172.16.*;172.17.*;172.18.*;172.19.*;172.20.*;172.21.*;172.22.*;172.23.*;172.24.*;172.25.*;172.26.*;172.27.*;172.28.*;172.29.*;172.30.*;172.31.*;192.168.*;<local>"
            _write_registry_proxy(1, f"127.0.0.1:{port}", override)
            self.storage.append_log("INFO", "sysproxy", f"系统代理已开启: 127.0.0.1:{port}")
            return True, f"系统代理已指向 127.0.0.1:{port}"
        except Exception as e:
            return False, f"开启系统代理失败: {e}"

    def disable(self) -> Tuple[bool, str]:
        try:
            state = self.storage.load_recovery_state()
            if state and state.get("original_proxy"):
                orig = state["original_proxy"]
                _write_registry_proxy(
                    enable=int(orig.get("ProxyEnable", 0)),
                    server=str(orig.get("ProxyServer", "")),
                    override=str(orig.get("ProxyOverride", "")),
                )
            else:
                _write_registry_proxy(0, "", "")
            self.storage.clear_recovery_state()
            self.storage.append_log("INFO", "sysproxy", "系统代理已关闭并恢复原设置")
            return True, "系统代理已恢复"
        except Exception as e:
            return False, f"关闭系统代理失败: {e}"
