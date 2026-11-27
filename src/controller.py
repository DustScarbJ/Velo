"""Main application controller: Strict Connect Gate, mode switching, TUN/SysProxy, health monitor."""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.autostart import is_autostart_enabled, set_autostart
from src.config_gen import ACTIVE_GROUP, PROBE_GROUP, generate_mihomo_config, write_runtime_yaml
from src.kernel import MihomoKernel, find_free_port, is_admin, relaunch_as_admin
from src.models import (
    AppConfig,
    AppMatchType,
    AppRule,
    ConnectionState,
    IpVerifyConfig,
    ProxyMode,
    RuntimeStatus,
    SubscriptionRecord,
    SwitchEvent,
)
from src.process_scanner import (
    check_local_internet,
    extract_exe_icon_data_uri,
    scan_running_apps,
    terminate_app_rules,
)
from src.scheduler import Scheduler, filter_region_nodes, should_switch_node
from src.storage import Storage
from src.subscription import fetch_and_parse_subscription
from src.sysproxy import SystemProxyManager


class AppController:
    def __init__(self, storage: Optional[Storage] = None) -> None:
        self.storage = storage or Storage()
        self.cfg: AppConfig = self.storage.load_config()
        self.kernel = MihomoKernel(self.storage)
        self.sysproxy = SystemProxyManager(self.storage)
        self.scheduler = Scheduler(self.kernel)

        self._lock = threading.RLock()
        self._status = RuntimeStatus(
            proxy_mode=self.cfg.proxy_mode.value,
            selected_region=self.cfg.selected_region,
            is_admin=is_admin(),
            auto_start_enabled=is_autostart_enabled(),
            per_app_global_active=self.cfg.per_app_global_enabled,
        )
        self.cfg.auto_start = self._status.auto_start_enabled
        self._stop_event = threading.Event()
        self._health_thread: Optional[threading.Thread] = None
        self._speed_probe_thread: Optional[threading.Thread] = None
        self._probe_lock = threading.Lock()
        self._consecutive_failures = 0
        self._last_traffic_flush_ts = time.monotonic()
        self._on_status_change: Optional[Callable[[Dict[str, Any]], None]] = None
        self._on_status_change: Optional[Callable[[Dict[str, Any]], None]] = None

        # Recover dirty system proxy on startup if previous run crashed
        self.sysproxy.recover_if_dirty()
        self._refresh_conflict_warning()

    def set_status_callback(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        self._on_status_change = cb

    def _emit_status(self) -> None:
        self._refresh_conflict_warning()
        if self._on_status_change:
            try:
                self._on_status_change(self.get_status())
            except Exception:
                pass

    def _refresh_conflict_warning(self) -> None:
        if self._status.system_proxy_active and self._status.tun_active:
            self._status.conflict_warning = "系统代理与 TUN 模式同时开启，可能引起双重接管冲突，建议仅保留 TUN 模式。"
        elif (
            self._status.state == ConnectionState.CONNECTED
            and not self._status.system_proxy_active
            and not self._status.tun_active
        ):
            self._status.conflict_warning = "当前未开启「系统代理」或「TUN 模式」，流量暂未接管；建议开启「指定软件全局 + TUN」或「系统代理」。"
        else:
            self._status.conflict_warning = ""

    def _flush_monthly_traffic(self, force: bool = False) -> Dict[str, int]:
        now = time.monotonic()
        du, dd = self.kernel.consume_traffic_delta()
        if (du + dd) > 0 and (force or (du + dd) >= 65536 or (now - self._last_traffic_flush_ts) >= 15.0):
            self._last_traffic_flush_ts = now
            return self.storage.add_monthly_traffic(du, dd)
        if (du + dd) > 0:
            # Put back into pending if not flushed yet? No, add directly in memory or flush directly:
            self._last_traffic_flush_ts = now
            return self.storage.add_monthly_traffic(du, dd)
        return self.storage.load_monthly_traffic()

    def _build_app_status_items(self) -> List[Dict[str, Any]]:
        ip_info = self._status.ip_info or {}
        ip_verified = bool(ip_info.get("verified"))
        ip_country = str(ip_info.get("country_code", "")).upper()
        region_ok = (self.cfg.selected_region == "ALL") or (ip_country == self.cfg.selected_region.upper())

        is_ready_global = (
            self._status.state == ConnectionState.CONNECTED
            and self._status.tun_active
            and self._status.per_app_global_active
            and ip_verified
            and region_ok
        )

        items: List[Dict[str, Any]] = []
        for rule in self.cfg.app_rules:
            if not rule.enabled:
                continue
            if self._status.state != ConnectionState.CONNECTED:
                reason = "未连接"
            elif not self._status.tun_active or not self._status.per_app_global_active:
                reason = "需开启全局 + TUN"
            elif not ip_verified or not region_ok:
                reason = "出口 IP 未满足要求"
            else:
                reason = f"已就绪 ({ip_country or 'OK'})"

            items.append({
                "id": rule.id,
                "display_name": rule.display_name,
                "exe_path": rule.exe_path,
                "icon_data_uri": extract_exe_icon_data_uri(rule.exe_path),
                "ip_ready": is_ready_global,
                "status_text": reason,
            })
        return items

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            self._status.is_admin = is_admin()
            self._status.kernel_running = self.kernel.is_running()
            up_bps, down_bps = self.kernel.get_traffic()
            self._status.up_bps = up_bps
            self._status.down_bps = down_bps
            su, sd = self.kernel.get_session_traffic()
            self._status.session_up_bytes = su
            self._status.session_down_bytes = sd
            monthly = self._flush_monthly_traffic()
            self._status.monthly_up_bytes = monthly["up_bytes"]
            self._status.monthly_down_bytes = monthly["down_bytes"]
            self._status.app_status_items = self._build_app_status_items()
            self._status.blacklisted_count = self.scheduler.active_blacklist_count()
            self._status.cooldown_remaining_sec = self.scheduler.cooldown_remaining(
                self.cfg.speed_test.cooldown_sec
            )
            sub = self.storage.load_subscription(self.cfg.active_subscription_id)
            self._status.subscription_name = sub.name if sub else "未导入订阅"
            return self._status.to_dict()

    def get_config_dict(self) -> Dict[str, Any]:
        with self._lock:
            return self.cfg.to_dict()

    # ---- Startup & Shutdown ----
    def startup_restore(self) -> None:
        """Restore last connected state if app was closed while connected."""
        if self.cfg.was_connected and self.cfg.active_subscription_id:
            threading.Thread(target=self.connect, daemon=True).start()

    def shutdown(self) -> None:
        self._stop_event.set()
        self._flush_monthly_traffic(force=True)
        if self._status.system_proxy_active:
            self.sysproxy.disable()
            self._status.system_proxy_active = False
        self.kernel.stop()
        self._status.state = ConnectionState.DISCONNECTED
        self._status.tun_active = False
        self._status.kernel_running = False
        self.storage.append_log("INFO", "app", "PureProxy 已安全退出")

    # ---- Subscriptions ----
    def import_subscription(self, source: str, name: str = "") -> Dict[str, Any]:
        record = fetch_and_parse_subscription(source=source, name=name)
        self.storage.save_subscription(record)
        with self._lock:
            self.cfg.active_subscription_id = record.id
            self.storage.save_config(self.cfg)
        self.storage.append_log("INFO", "sub", f"已导入订阅「{record.name}」，共 {record.node_count} 个节点")
        self._emit_status()
        return {"ok": True, "subscription": self._sub_summary(record)}

    def update_active_subscription(self) -> Dict[str, Any]:
        sub = self.storage.load_subscription(self.cfg.active_subscription_id)
        if not sub or not sub.url:
            return {"ok": False, "error": "当前订阅没有可更新的在线链接"}
        record = fetch_and_parse_subscription(source=sub.url, name=sub.name, sub_id=sub.id)
        self.storage.save_subscription(record)
        self.storage.append_log("INFO", "sub", f"已更新订阅「{record.name}」，共 {record.node_count} 个节点")
        if self.kernel.is_running():
            self._reload_kernel_config()
        self._emit_status()
        return {"ok": True, "subscription": self._sub_summary(record)}

    def rollback_active_subscription(self) -> Dict[str, Any]:
        if not self.cfg.active_subscription_id:
            return {"ok": False, "error": "没有活动订阅"}
        restored = self.storage.rollback_subscription(self.cfg.active_subscription_id)
        if not restored:
            return {"ok": False, "error": "没有可回滚的历史版本"}
        self.storage.append_log("WARN", "sub", f"已回滚订阅「{restored.name}」至 {restored.updated_at}")
        if self.kernel.is_running():
            self._reload_kernel_config()
        self._emit_status()
        return {"ok": True, "subscription": self._sub_summary(restored)}

    def list_subscriptions(self) -> List[Dict[str, Any]]:
        return [self._sub_summary(s) for s in self.storage.list_subscriptions()]

    def _sub_summary(self, s: SubscriptionRecord) -> Dict[str, Any]:
        return {
            "id": s.id,
            "name": s.name,
            "updated_at": s.updated_at,
            "node_count": s.node_count,
            "source_format": s.source_format,
            "has_url": bool(s.url),
            "has_history": self.storage.has_subscription_history(s.id),
            "active": s.id == self.cfg.active_subscription_id,
        }

    # ---- Per-App Global + TUN Rules ----
    def list_running_apps(self) -> List[Dict[str, str]]:
        return scan_running_apps(include_system=False)

    def add_app_rule(
        self,
        display_name: str,
        exe_path: str,
        match_type: str = AppMatchType.DIR_REGEX.value,
        block_quic: bool = False,
        bypass_lan: bool = True,
    ) -> Dict[str, Any]:
        import uuid

        rule = AppRule(
            id=uuid.uuid4().hex[:8],
            display_name=display_name.strip() or exe_path.split("\\")[-1],
            exe_path=exe_path.strip(),
            match_type=AppMatchType(match_type),
            enabled=True,
            block_quic=block_quic,
            bypass_lan=bypass_lan,
        )
        with self._lock:
            # Avoid duplicate exe_path
            self.cfg.app_rules = [r for r in self.cfg.app_rules if r.exe_path.lower() != rule.exe_path.lower()]
            self.cfg.app_rules.append(rule)
            self.storage.save_config(self.cfg)
        self.storage.append_log("INFO", "app_rule", f"添加指定全局软件: {rule.display_name} ({rule.match_type.value})")
        if self.kernel.is_running():
            self._reload_kernel_config()
        self._emit_status()
        return {"ok": True, "app_rules": [r.to_dict() for r in self.cfg.app_rules]}

    def remove_app_rule(self, rule_id: str) -> Dict[str, Any]:
        with self._lock:
            self.cfg.app_rules = [r for r in self.cfg.app_rules if r.id != rule_id]
            self.storage.save_config(self.cfg)
        if self.kernel.is_running():
            self._reload_kernel_config()
        self._emit_status()
        return {"ok": True, "app_rules": [r.to_dict() for r in self.cfg.app_rules]}

    def toggle_app_rule(self, rule_id: str, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            for r in self.cfg.app_rules:
                if r.id == rule_id:
                    r.enabled = bool(enabled)
            self.storage.save_config(self.cfg)
        if self.kernel.is_running():
            self._reload_kernel_config()
        self._emit_status()
        return {"ok": True, "app_rules": [r.to_dict() for r in self.cfg.app_rules]}

    def set_per_app_global_enabled(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            if enabled and not is_admin():
                return {
                    "ok": False,
                    "need_admin": True,
                    "error": "指定软件全局代理需要开启 TUN 虚拟网卡，请授予管理员权限后重试。",
                }
            self.cfg.per_app_global_enabled = bool(enabled)
            if enabled:
                self.cfg.tun_enabled = True
                if self.cfg.auto_disable_sysproxy_on_tun and self.cfg.system_proxy_enabled:
                    self.cfg.system_proxy_enabled = False
                    if self._status.system_proxy_active:
                        self.sysproxy.disable()
                        self._status.system_proxy_active = False
            self.storage.save_config(self.cfg)

        self.storage.append_log("INFO", "app_rule", f"指定软件全局+TUN 分流已{'开启' if enabled else '关闭'}")
        if self.kernel.is_running():
            ok, msg = self._reload_kernel_config()
            if not ok:
                return {"ok": False, "error": msg}
        self._emit_status()
        return {"ok": True}

    def request_admin_relaunch(self) -> Dict[str, Any]:
        ok = relaunch_as_admin()
        return {"ok": ok}

    def set_auto_start(self, enabled: bool) -> Dict[str, Any]:
        want = bool(enabled)
        if want and not is_admin():
            return {
                "ok": False,
                "need_admin": True,
                "error": "开启开机自启需要管理员权限，请以管理员身份重启。",
            }
        ok, msg = set_autostart(want)
        if not ok:
            return {"ok": False, "error": msg}
        with self._lock:
            self.cfg.auto_start = want
            self._status.auto_start_enabled = want
            self.storage.save_config(self.cfg)
        self.storage.append_log("INFO", "autostart", msg)
        self._emit_status()
        return {"ok": True, "auto_start_enabled": want}

    def set_language(self, lang: str) -> Dict[str, Any]:
        normalized = "en" if str(lang).lower().startswith("en") else "zh-CN"
        with self._lock:
            self.cfg.language = normalized
            self.storage.save_config(self.cfg)
        self.storage.append_log("INFO", "i18n", f"UI language changed to: {normalized}")
        self._emit_status()
        return {"ok": True, "language": normalized}

    # ---- Mode & Takeover Toggles ----
    def set_proxy_mode(self, mode_str: str) -> Dict[str, Any]:
        mode = ProxyMode(mode_str)
        with self._lock:
            old = self.cfg.proxy_mode
            self.cfg.proxy_mode = mode
            self.storage.save_config(self.cfg)
            self._status.proxy_mode = mode.value

        if self.kernel.is_running():
            try:
                self.kernel.patch_configs({"mode": mode.value})
                # If switching to/from rule mode with per_app_global_enabled, reload rules
                if self.cfg.per_app_global_enabled:
                    self._reload_kernel_config()
            except Exception as e:
                return {"ok": False, "error": f"热切换模式失败: {e}"}

        self.storage.append_log("INFO", "mode", f"代理模式切换: {old.value} -> {mode.value}")
        self._emit_status()
        return {"ok": True, "mode": mode.value}

    def set_system_proxy(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            self.cfg.system_proxy_enabled = bool(enabled)
            self.storage.save_config(self.cfg)

        if enabled:
            if self.kernel.is_running():
                ok, msg = self.sysproxy.enable(self.cfg.main_port)
                if not ok:
                    return {"ok": False, "error": msg}
                self._status.system_proxy_active = True
        else:
            ok, msg = self.sysproxy.disable()
            self._status.system_proxy_active = False
            if not ok:
                return {"ok": False, "error": msg}

        self._emit_status()
        return {"ok": True}

    def set_tun_enabled(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            if enabled and not is_admin():
                return {
                    "ok": False,
                    "need_admin": True,
                    "error": "开启 TUN 虚拟网卡需要管理员权限，请点击授权后重试。",
                }
            prev_tun = self.cfg.tun_enabled
            self.cfg.tun_enabled = bool(enabled)
            if enabled and self.cfg.auto_disable_sysproxy_on_tun and self.cfg.system_proxy_enabled:
                self.cfg.system_proxy_enabled = False
                if self._status.system_proxy_active:
                    self.sysproxy.disable()
                    self._status.system_proxy_active = False
            self.storage.save_config(self.cfg)

        if self.kernel.is_running():
            ok, msg = self._reload_kernel_config()
            if not ok:
                # Rollback on failure
                with self._lock:
                    self.cfg.tun_enabled = prev_tun
                    self.storage.save_config(self.cfg)
                    self._status.tun_active = prev_tun
                self._reload_kernel_config()
                self._emit_status()
                return {"ok": False, "error": msg}

        self.storage.append_log("INFO", "tun", f"TUN 模式已{'开启' if enabled else '关闭'}")
        self._emit_status()
        return {"ok": True}

    def set_region(self, region_code: str) -> Dict[str, Any]:
        with self._lock:
            self.cfg.selected_region = region_code
            self.cfg.ip_verify.expected_countries = self.scheduler.build_expected_countries(self.cfg)
            self.storage.save_config(self.cfg)
            self._status.selected_region = region_code
        self.storage.append_log("INFO", "region", f"目标地区切换为: {region_code}")
        self._emit_status()
        if self.kernel.is_running() and self._status.state == ConnectionState.CONNECTED:
            threading.Thread(target=lambda: self.select_best_and_switch(force=True, reason="地区切换"), daemon=True).start()
        return {"ok": True}

    def update_advanced_settings(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            if "auto_disable_sysproxy_on_tun" in settings:
                self.cfg.auto_disable_sysproxy_on_tun = bool(settings["auto_disable_sysproxy_on_tun"])
            if "kill_switch_enabled" in settings:
                self.cfg.kill_switch_enabled = bool(settings["kill_switch_enabled"])
            if "custom_include_regex" in settings:
                self.cfg.custom_include_regex = str(settings["custom_include_regex"])
            if "custom_exclude_regex" in settings:
                self.cfg.custom_exclude_regex = str(settings["custom_exclude_regex"])
            st = settings.get("speed_test")
            if isinstance(st, dict):
                for k, v in st.items():
                    if hasattr(self.cfg.speed_test, k):
                        setattr(self.cfg.speed_test, k, type(getattr(self.cfg.speed_test, k))(v))
            iv = settings.get("ip_verify")
            if isinstance(iv, dict):
                if "strict_mode" in iv:
                    self.cfg.ip_verify.strict_mode = bool(iv["strict_mode"])
                if "timeout_ms" in iv:
                    self.cfg.ip_verify.timeout_ms = int(iv["timeout_ms"])
                for list_key in ("allow_ips", "deny_ips", "allow_asns", "deny_asns"):
                    if list_key in iv and isinstance(iv[list_key], list):
                        setattr(self.cfg.ip_verify, list_key, [str(x).strip() for x in iv[list_key] if str(x).strip()])
            self.storage.save_config(self.cfg)
        self._emit_status()
        return {"ok": True}

    # ---- Core Strict Connect Gate ----
    def _reload_kernel_config(self) -> Tuple[bool, str]:
        sub = self.storage.load_subscription(self.cfg.active_subscription_id)
        if not sub:
            return False, "未找到活动订阅"
        mihomo_cfg, _ = generate_mihomo_config(
            self.cfg, sub, ctrl_port=self.kernel.ctrl_port, secret=self.kernel._secret
        )
        write_runtime_yaml(mihomo_cfg, self.kernel.runtime_yaml)
        ok, out = self.kernel.validate_config()
        if not ok:
            return False, f"配置校验失败: {out}"
        try:
            self.kernel.reload_configs()
            if self._status.current_node:
                self.kernel.select_proxy(ACTIVE_GROUP, self._status.current_node)
            need_tun = self.cfg.tun_enabled or (
                self.cfg.proxy_mode == ProxyMode.RULE
                and self.cfg.per_app_global_enabled
                and any(r.enabled for r in self.cfg.app_rules)
            )
            if need_tun:
                tun_ok, tun_msg = self.kernel.verify_tun_active()
                self._status.tun_active = tun_ok
                if not tun_ok:
                    return False, tun_msg
            else:
                self._status.tun_active = False
            self._status.per_app_global_active = bool(
                self.cfg.proxy_mode == ProxyMode.RULE
                and self.cfg.per_app_global_enabled
                and any(r.enabled for r in self.cfg.app_rules)
                and self._status.tun_active
            )
            return True, "配置热重载成功"
        except Exception as e:
            return False, f"配置重载失败: {e}"

    def _trigger_kill_switch(self, trigger_reason: str) -> str:
        """Protect designated apps from real-IP leakage when all selected-region nodes fail."""
        if not self.cfg.kill_switch_enabled:
            return ""
        if self._status.connection_profile != "strict_app" and not self.cfg.per_app_global_enabled:
            return ""

        local_ok = check_local_internet(timeout_sec=2.5)
        killed = terminate_app_rules(self.cfg.app_rules)
        if not local_ok:
            diag = "检测到本机已断网（本地网络不可达）"
        else:
            diag = "本机网络正常，代理服务商所选地区节点全部不可用或超时"

        if killed:
            alert = f"【安全保护已触发】{diag}。为防止恢复后泄露真实 IP，已自动关闭：{', '.join(killed)}。"
        else:
            alert = f"【安全警告】{diag}（当前未检测到指定软件运行）。"

        self._status.kill_switch_alert = alert
        self.storage.append_log("ERROR", "kill_switch", f"{trigger_reason} -> {alert}")
        self._emit_status()
        return alert

    def connect_strict_app(self) -> Dict[str, Any]:
        """Dedicated switch 1: Strict Per-App Global + TUN + Strict IP + Kill-Switch."""
        with self._lock:
            if not any(r.enabled for r in self.cfg.app_rules):
                return {"ok": False, "error": "请先在「设置」页添加至少一个指定软件（如 Antigravity）。"}
            if not is_admin():
                return {
                    "ok": False,
                    "need_admin": True,
                    "error": "「严格软件连接」需要管理员权限以开启 TUN 虚拟网卡，请以管理员身份重启。",
                }
            self.cfg.proxy_mode = ProxyMode.RULE
            self.cfg.per_app_global_enabled = True
            self.cfg.tun_enabled = True
            if self.cfg.auto_disable_sysproxy_on_tun:
                self.cfg.system_proxy_enabled = False
                if self._status.system_proxy_active:
                    self.sysproxy.disable()
                    self._status.system_proxy_active = False
            self.storage.save_config(self.cfg)
            self._status.proxy_mode = ProxyMode.RULE.value
            self._status.connection_profile = "strict_app"
            self._status.kill_switch_alert = ""
        return self.connect()

    def connect_web_rule(self) -> Dict[str, Any]:
        """Dedicated switch 2: Ordinary website Rule proxy via System Proxy (no TUN needed)."""
        with self._lock:
            self.cfg.proxy_mode = ProxyMode.RULE
            self.cfg.per_app_global_enabled = False
            self.cfg.tun_enabled = False
            self.cfg.system_proxy_enabled = True
            self.storage.save_config(self.cfg)
            self._status.proxy_mode = ProxyMode.RULE.value
            self._status.connection_profile = "web_rule"
            self._status.kill_switch_alert = ""
        return self.connect()

    def connect(self) -> Dict[str, Any]:
        """Strict Connect Gate: Kernel -> TUN/Per-App -> SpeedTest -> IP_PROBE -> HotSwitch -> Post-Verify."""
        with self._lock:
            if self._status.state == ConnectionState.CONNECTING:
                return {"ok": False, "error": "正在连接中，请稍候"}
            sub = self.storage.load_subscription(self.cfg.active_subscription_id)
            if not sub or not sub.proxies:
                return {"ok": False, "error": "请先在「订阅」页导入有效的订阅链接"}

            need_tun = self.cfg.tun_enabled or (
                self.cfg.proxy_mode == ProxyMode.RULE
                and self.cfg.per_app_global_enabled
                and any(r.enabled for r in self.cfg.app_rules)
            )
            if need_tun and not is_admin():
                return {
                    "ok": False,
                    "need_admin": True,
                    "error": "已启用 TUN / 指定软件全局代理，需要管理员权限才能创建虚拟网卡。",
                }

            self._status.state = ConnectionState.CONNECTING
            self._status.error_message = ""
            self._status.kill_switch_alert = ""
            if not self._status.connection_profile:
                self._status.connection_profile = "strict_app" if need_tun and self.cfg.per_app_global_enabled else "web_rule"
            self._status.step_message = "正在启动内置代理内核..."
            self._emit_status()

        try:
            ctrl_port = find_free_port(19090)
            mihomo_cfg, secret = generate_mihomo_config(self.cfg, sub, ctrl_port=ctrl_port)
            write_runtime_yaml(mihomo_cfg, self.kernel.runtime_yaml)
            ok, out = self.kernel.validate_config()
            if not ok:
                raise RuntimeError(f"配置文件校验失败: {out}")

            self.kernel.start(ctrl_port=ctrl_port, secret=secret)

            # Verify TUN if required
            if need_tun:
                self._status.step_message = "正在验证 TUN 虚拟网卡与指定软件全局规则..."
                self._emit_status()
                time.sleep(0.5)
                tun_ok, tun_msg = self.kernel.verify_tun_active()
                if not tun_ok:
                    self.kernel.stop()
                    raise RuntimeError(f"TUN 启动失败，已自动中止连接: {tun_msg}")
                self._status.tun_active = True
                self._status.per_app_global_active = bool(
                    self.cfg.proxy_mode == ProxyMode.RULE
                    and self.cfg.per_app_global_enabled
                    and any(r.enabled for r in self.cfg.app_rules)
                )
            else:
                self._status.tun_active = False
                self._status.per_app_global_active = False

            # Direct mode skips node speedtest / IP verification
            if self.cfg.proxy_mode == ProxyMode.DIRECT:
                if self.cfg.system_proxy_enabled:
                    self.sysproxy.enable(self.cfg.main_port)
                    self._status.system_proxy_active = True
                self._status.state = ConnectionState.CONNECTED
                self._status.step_message = "已连接（直连模式）"
                self.cfg.was_connected = True
                self.storage.save_config(self.cfg)
                self._emit_status()
                return {"ok": True}

            # Speed test + Strict IP Verification Gate
            res = self.select_best_and_switch(force=True, reason="首次连接")
            if not res.get("ok"):
                self.kernel.stop()
                self._status.tun_active = False
                self._status.per_app_global_active = False
                raise RuntimeError(res.get("error", "节点测速或严格 IP 校验未通过"))

            # Enable system proxy only after strict checks pass
            if self.cfg.system_proxy_enabled:
                sp_ok, sp_msg = self.sysproxy.enable(self.cfg.main_port)
                if not sp_ok:
                    self.kernel.stop()
                    raise RuntimeError(sp_msg)
                self._status.system_proxy_active = True

            self.cfg.was_connected = True
            self.storage.save_config(self.cfg)
            self._start_health_monitor()
            self._start_speed_probe_monitor()
            self._emit_status()
            return {"ok": True}

        except Exception as e:
            err_msg = str(e)
            self._status.state = ConnectionState.ERROR
            self._status.error_message = err_msg
            self._status.step_message = "连接失败"
            self.storage.append_log("ERROR", "connect", err_msg)
            if self._status.connection_profile == "strict_app":
                self._trigger_kill_switch(f"连接失败: {err_msg}")
            self._emit_status()
            return {"ok": False, "error": err_msg}

    def disconnect(self) -> Dict[str, Any]:
        with self._lock:
            self._stop_event.set()
            self._flush_monthly_traffic(force=True)
            if self._status.system_proxy_active:
                self.sysproxy.disable()
                self._status.system_proxy_active = False
            self.kernel.stop()
            self._status.state = ConnectionState.DISCONNECTED
            self._status.tun_active = False
            self._status.per_app_global_active = False
            self._status.kernel_running = False
            self._status.up_bps = 0
            self._status.down_bps = 0
            self._status.fastest_node_name = ""
            self._status.fastest_download_mbps = None
            self._status.last_dl_test_time = ""
            self._status.dl_testing = False
            self._status.session_up_bytes = 0
            self._status.session_down_bytes = 0
            self._status.connection_profile = ""
            self._status.step_message = "已断开连接"
            self._status.error_message = ""
            self.cfg.was_connected = False
            self.storage.save_config(self.cfg)
        self.storage.append_log("INFO", "connect", "用户主动断开连接")
        self._emit_status()
        return {"ok": True}

    def select_best_and_switch(self, force: bool = False, reason: str = "自动测速") -> Dict[str, Any]:
        """Filter region -> Concurrent speed test -> IP_PROBE pre-verify -> Hot-switch -> Post-verify."""
        sub = self.storage.load_subscription(self.cfg.active_subscription_id)
        if not sub:
            return {"ok": False, "error": "未找到订阅"}

        candidates = filter_region_nodes(
            sub.proxies,
            self.cfg.selected_region,
            self.cfg.custom_include_regex,
            self.cfg.custom_exclude_regex,
        )
        if not candidates:
            return {"ok": False, "error": f"当前地区（{self.cfg.selected_region}）没有匹配的可用节点"}

        self._status.step_message = f"正在并发测速 {len(candidates)} 个候选节点..."
        self._emit_status()

        speed_results = self.scheduler.test_candidates(candidates, self.cfg.speed_test)
        self._status.last_speed_results = [
            {"name": n, "delay_ms": d} for n, d in speed_results[:15]
        ]

        valid_candidates = [(n, d) for n, d in speed_results if d is not None]
        if not valid_candidates:
            return {"ok": False, "error": "所有候选节点延迟测速均超时"}

        # Check anti-flapping against current node
        best_name, best_delay = valid_candidates[0]
        can_switch, switch_msg = should_switch_node(
            current_node=self._status.current_node,
            current_delay_ms=self._status.current_delay_ms,
            best_node=best_name,
            best_delay_ms=best_delay,
            last_switch_ts=self.scheduler.last_switch_ts,
            cfg=self.cfg.speed_test,
            force=force,
        )
        if not can_switch:
            self.storage.append_log("INFO", "scheduler", f"保持当前节点「{self._status.current_node}」: {switch_msg}")
            return {"ok": True, "kept": True, "message": switch_msg}

        # Pre-flight IP verification via IP_PROBE listener
        expected_countries = self.scheduler.build_expected_countries(self.cfg)
        verify_cfg = IpVerifyConfig(
            strict_mode=self.cfg.ip_verify.strict_mode,
            expected_countries=expected_countries,
            allow_ips=self.cfg.ip_verify.allow_ips,
            deny_ips=self.cfg.ip_verify.deny_ips,
            allow_asns=self.cfg.ip_verify.allow_asns,
            deny_asns=self.cfg.ip_verify.deny_asns,
            timeout_ms=self.cfg.ip_verify.timeout_ms,
        )

        old_node = self._status.current_node
        with self._probe_lock:
            for cand_name, cand_delay in valid_candidates:
                self._status.step_message = f"正在校验节点「{cand_name}」的出口 IP..."
                self._emit_status()

                try:
                    self.kernel.select_proxy(PROBE_GROUP, cand_name)
                except Exception:
                    continue

                raw_ip = self.scheduler.query_exit_ip(self.cfg.probe_port, verify_cfg.timeout_ms)
                checked = self.scheduler.verify_ip(raw_ip, verify_cfg, self.cfg.selected_region)
                if not checked.verified:
                    self.scheduler.mark_blacklist(cand_name, self.cfg.speed_test.blacklist_sec)
                    self.storage.append_log("WARN", "ip_check", f"节点「{cand_name}」IP 校验失败已拉黑: {checked.reason}")
                    continue

                # Hot-switch ACTIVE_PROXY
                self.kernel.select_proxy(ACTIVE_GROUP, cand_name)
                group_info = self.kernel.get_proxy_group(ACTIVE_GROUP)
                if group_info.get("now") != cand_name:
                    self.storage.append_log("ERROR", "switch", f"热切换确认失败: 当前仍为 {group_info.get('now')}")
                    continue

                # Post-switch IP confirmation via main port (when not in direct mode)
                if self.cfg.proxy_mode != ProxyMode.DIRECT:
                    post_raw = self.scheduler.query_exit_ip(self.cfg.main_port, verify_cfg.timeout_ms)
                    post_checked = self.scheduler.verify_ip(post_raw, verify_cfg, self.cfg.selected_region)
                    if not post_checked.verified:
                        self.scheduler.mark_blacklist(cand_name, self.cfg.speed_test.blacklist_sec)
                        self.storage.append_log("WARN", "ip_check", f"切换后主出口 IP 复核失败: {post_checked.reason}")
                        continue
                    checked = post_checked

                # Success!
                self.scheduler.last_switch_ts = time.monotonic()
                self._consecutive_failures = 0
                self._status.current_node = cand_name
                self._status.current_delay_ms = cand_delay
                self._status.ip_info = checked.to_dict()
                self._status.state = ConnectionState.CONNECTED
                self._status.step_message = f"已连接 · {cand_name} ({cand_delay}ms)"
                self.cfg.last_node = cand_name
                self.storage.save_config(self.cfg)

                ev = SwitchEvent(
                    timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    reason=reason,
                    old_node=old_node or "-",
                    new_node=cand_name,
                    delay_ms=cand_delay,
                    ip_info=checked.to_dict(),
                    success=True,
                    message=f"IP 校验通过 ({checked.ip} / {checked.country_code})",
                )
                self.storage.append_switch_event(ev)
                self.storage.append_log("INFO", "switch", f"切换成功: {old_node or '-'} -> {cand_name} ({cand_delay}ms, {checked.ip} {checked.country_code})")
                self._emit_status()
                return {"ok": True, "node": cand_name, "delay_ms": cand_delay, "ip_info": checked.to_dict()}

        return {"ok": False, "error": "所有候选节点均未通过严格出口 IP 校验"}

    # ---- Background Health Monitor ----
    def _start_health_monitor(self) -> None:
        self._stop_event.clear()
        if self._health_thread and self._health_thread.is_alive():
            return
        self._health_thread = threading.Thread(target=self._health_loop, daemon=True)
        self._health_thread.start()

    def _start_speed_probe_monitor(self) -> None:
        self._stop_event.clear()
        if self._speed_probe_thread and self._speed_probe_thread.is_alive():
            return
        self._speed_probe_thread = threading.Thread(target=self._speed_probe_loop, daemon=True)
        self._speed_probe_thread.start()

    def _speed_probe_loop(self) -> None:
        # Initial probe 3s after connecting, then every 60s
        if self._stop_event.wait(3):
            return
        while not self._stop_event.is_set():
            if self._status.state == ConnectionState.CONNECTED and self.cfg.proxy_mode != ProxyMode.DIRECT and self.kernel.is_running():
                self._run_fastest_download_probe()
            if self._stop_event.wait(60):
                break

    def _run_fastest_download_probe(self) -> None:
        sub = self.storage.load_subscription(self.cfg.active_subscription_id)
        if not sub:
            return
        candidates = filter_region_nodes(
            sub.proxies,
            self.cfg.selected_region,
            self.cfg.custom_include_regex,
            self.cfg.custom_exclude_regex,
        )
        if not candidates:
            return

        self._status.dl_testing = True
        self._emit_status()
        try:
            latencies = self.scheduler.test_candidates(candidates, self.cfg.speed_test)
            latency_map: Dict[str, Optional[int]] = dict(latencies)
            top = [n for n, d in latencies if d is not None][:3]
            if self._status.current_node and self._status.current_node not in top and self._status.current_node in candidates:
                top.insert(0, self._status.current_node)
                top = top[:3]

            expected_countries = self.scheduler.build_expected_countries(self.cfg)
            verify_cfg = IpVerifyConfig(
                strict_mode=True,
                expected_countries=expected_countries,
                allow_ips=self.cfg.ip_verify.allow_ips,
                deny_ips=self.cfg.ip_verify.deny_ips,
                allow_asns=self.cfg.ip_verify.allow_asns,
                deny_asns=self.cfg.ip_verify.deny_asns,
                timeout_ms=self.cfg.ip_verify.timeout_ms,
            )

            best_name = ""
            best_mbps = -1.0
            best_delay: Optional[int] = None
            best_ip_info = None
            current_mbps: Optional[float] = None
            current_delay = latency_map.get(self._status.current_node) if self._status.current_node else None

            with self._probe_lock:
                for node in top:
                    if self._stop_event.is_set() or not self.kernel.is_running():
                        break
                    try:
                        self.kernel.select_proxy(PROBE_GROUP, node)
                    except Exception:
                        continue

                    # Must verify exit IP country matches user's selected region BEFORE speed test
                    raw_ip = self.scheduler.query_exit_ip(self.cfg.probe_port, verify_cfg.timeout_ms)
                    checked = self.scheduler.verify_ip(raw_ip, verify_cfg, self.cfg.selected_region)
                    if not checked.verified:
                        self.scheduler.mark_blacklist(node, self.cfg.speed_test.blacklist_sec)
                        self.storage.append_log("WARN", "speed_probe", f"测速跳过非目标地区节点「{node}」: {checked.reason}")
                        continue

                    mbps = self.scheduler.measure_download_mbps(self.cfg.probe_port, max_bytes=2_000_000, timeout_sec=5.0)
                    if node == self._status.current_node:
                        current_mbps = mbps
                    if mbps is not None and mbps > best_mbps:
                        best_mbps = mbps
                        best_name = node
                        best_delay = latency_map.get(node)
                        best_ip_info = checked

            if best_name and best_mbps >= 0:
                self._status.fastest_node_name = best_name
                self._status.fastest_download_mbps = best_mbps
                self._status.last_dl_test_time = datetime.now().strftime("%H:%M:%S")

                # Auto-switch ONLY if verified node has BOTH lower latency AND faster download speed (or current node failed)
                cur = self._status.current_node
                cooldown_ok = self.scheduler.cooldown_remaining(self.cfg.speed_test.cooldown_sec) == 0
                current_failed = (current_delay is None) or (current_mbps is None)
                lower_latency = (best_delay is not None and current_delay is not None and best_delay < current_delay)
                faster_download = (current_mbps is not None and best_mbps > current_mbps)
                dual_better = current_failed or (lower_latency and faster_download)

                if best_name != cur and cooldown_ok and dual_better and self.kernel.is_running():
                    try:
                        self.kernel.select_proxy(ACTIVE_GROUP, best_name)
                        group_info = self.kernel.get_proxy_group(ACTIVE_GROUP)
                        if group_info.get("now") == best_name and best_ip_info is not None:
                            post_raw = self.scheduler.query_exit_ip(self.cfg.main_port, verify_cfg.timeout_ms)
                            post_checked = self.scheduler.verify_ip(post_raw, verify_cfg, self.cfg.selected_region)
                            if post_checked.verified:
                                self.scheduler.last_switch_ts = time.monotonic()
                                self._status.current_node = best_name
                                self._status.current_delay_ms = best_delay
                                self._status.ip_info = post_checked.to_dict()
                                self.cfg.last_node = best_name
                                self.storage.save_config(self.cfg)
                                self.storage.append_switch_event(SwitchEvent(
                                    timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                    reason="双指标优选(低延迟+高下载)",
                                    old_node=cur or "-",
                                    new_node=best_name,
                                    delay_ms=best_delay,
                                    ip_info=post_checked.to_dict(),
                                    success=True,
                                    message=f"{best_delay}ms / {best_mbps} MB/s · IP {post_checked.ip} ({post_checked.country_code})",
                                ))
                                self.storage.append_log("INFO", "speed_probe", f"已切换至低延迟且更快节点「{best_name}」({best_delay}ms, {best_mbps} MB/s, {post_checked.country_code})")
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            self._status.dl_testing = False
            self._emit_status()

    def _health_loop(self) -> None:
        while not self._stop_event.is_set():
            interval = max(10, self.cfg.speed_test.health_interval_sec)
            if self._stop_event.wait(interval):
                break
            if self._status.state != ConnectionState.CONNECTED:
                continue
            if self.cfg.proxy_mode == ProxyMode.DIRECT:
                continue

            if not self.kernel.is_running():
                self.storage.append_log("ERROR", "health", "检测到内核意外退出，正在尝试恢复...")
                self.connect()
                continue

            node = self._status.current_node
            if not node:
                continue

            delay = self.kernel.test_node_delay(
                node, self.cfg.speed_test.test_url, self.cfg.speed_test.timeout_ms
            )
            if delay is None:
                self._consecutive_failures += 1
                self.storage.append_log(
                    "WARN",
                    "health",
                    f"节点「{node}」健康检测超时 ({self._consecutive_failures}/{self.cfg.speed_test.fail_threshold})",
                )
                if self._consecutive_failures >= self.cfg.speed_test.fail_threshold:
                    self.scheduler.mark_blacklist(node, self.cfg.speed_test.blacklist_sec)
                    self._status.state = ConnectionState.RECOVERING
                    self._status.step_message = "节点异常，正在自动切换..."
                    self._emit_status()
                    res = self.select_best_and_switch(force=True, reason="健康检查失败自动切换")
                    if not res.get("ok"):
                        if self._status.connection_profile == "strict_app":
                            self._trigger_kill_switch("健康巡检故障且所选地区无可用节点")
                            self.disconnect()
                        else:
                            self._status.state = ConnectionState.CONNECTED
                            self._status.error_message = "自动切换未找到更优可用节点，保留当前配置等待下次重试"
                            self._emit_status()
            else:
                self._consecutive_failures = 0
                self._status.current_delay_ms = delay
                self._emit_status()
