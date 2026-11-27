"""PyWebView JS API bridge exposing AppController methods to the frontend."""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional

import webview

from src.controller import AppController


class UIBridge:
    def __init__(self, controller: AppController) -> None:
        self.controller = controller
        self._window: Optional[webview.Window] = None

    def set_window(self, window: webview.Window) -> None:
        self._window = window

    def get_initial_state(self) -> Dict[str, Any]:
        return {
            "status": self.controller.get_status(),
            "config": self.controller.get_config_dict(),
            "subscriptions": self.controller.list_subscriptions(),
            "switches": self.controller.storage.read_switch_events(30),
            "logs": self.controller.storage.read_logs(80),
        }

    def get_status(self) -> Dict[str, Any]:
        return self.controller.get_status()

    def connect(self) -> Dict[str, Any]:
        return self.controller.connect()

    def connect_strict_app(self) -> Dict[str, Any]:
        return self.controller.connect_strict_app()

    def connect_web_rule(self) -> Dict[str, Any]:
        return self.controller.connect_web_rule()

    def disconnect(self) -> Dict[str, Any]:
        return self.controller.disconnect()

    def retest_speed(self) -> Dict[str, Any]:
        return self.controller.select_best_and_switch(force=True, reason="手动测速")

    def set_proxy_mode(self, mode: str) -> Dict[str, Any]:
        return self.controller.set_proxy_mode(mode)

    def set_system_proxy(self, enabled: bool) -> Dict[str, Any]:
        return self.controller.set_system_proxy(enabled)

    def set_tun_enabled(self, enabled: bool) -> Dict[str, Any]:
        return self.controller.set_tun_enabled(enabled)

    def set_region(self, region_code: str) -> Dict[str, Any]:
        return self.controller.set_region(region_code)

    def import_subscription(self, source: str, name: str = "") -> Dict[str, Any]:
        try:
            return self.controller.import_subscription(source, name)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def update_subscription(self) -> Dict[str, Any]:
        try:
            return self.controller.update_active_subscription()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def rollback_subscription(self) -> Dict[str, Any]:
        return self.controller.rollback_active_subscription()

    def list_running_apps(self) -> List[Dict[str, str]]:
        return self.controller.list_running_apps()

    def browse_exe_file(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        try:
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=("可执行文件 (*.exe)",),
            )
            if result and len(result) > 0:
                path = str(result[0])
                name = path.rsplit("\\", 1)[-1].rsplit(".", 1)[0]
                return {"ok": True, "exe_path": path, "display_name": name}
            return {"ok": False, "cancelled": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def add_app_rule(
        self,
        display_name: str,
        exe_path: str,
        match_type: str = "dir_regex",
        block_quic: bool = False,
        bypass_lan: bool = True,
    ) -> Dict[str, Any]:
        return self.controller.add_app_rule(display_name, exe_path, match_type, block_quic, bypass_lan)

    def remove_app_rule(self, rule_id: str) -> Dict[str, Any]:
        return self.controller.remove_app_rule(rule_id)

    def toggle_app_rule(self, rule_id: str, enabled: bool) -> Dict[str, Any]:
        return self.controller.toggle_app_rule(rule_id, enabled)

    def set_per_app_global_enabled(self, enabled: bool) -> Dict[str, Any]:
        return self.controller.set_per_app_global_enabled(enabled)

    def request_admin_relaunch(self) -> Dict[str, Any]:
        res = self.controller.request_admin_relaunch()
        if res.get("ok") and self._window:
            threading.Timer(0.4, self._window.destroy).start()
        return res

    def set_auto_start(self, enabled: bool) -> Dict[str, Any]:
        return self.controller.set_auto_start(enabled)

    def set_language(self, lang: str) -> Dict[str, Any]:
        return self.controller.set_language(lang)

    def update_advanced_settings(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        return self.controller.update_advanced_settings(settings)

    def get_records(self) -> Dict[str, Any]:
        return {
            "switches": self.controller.storage.read_switch_events(40),
            "logs": self.controller.storage.read_logs(100),
            "status": self.controller.get_status(),
        }
