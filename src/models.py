"""Data models, enums, and configuration dataclasses for PureProxy."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class ProxyMode(str, Enum):
    RULE = "rule"
    GLOBAL = "global"
    DIRECT = "direct"


class AppMatchType(str, Enum):
    DIR_REGEX = "dir_regex"
    EXE_PATH = "exe_path"
    PROCESS_NAME = "process_name"


class ConnectionState(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECOVERING = "recovering"
    ERROR = "error"


DEFAULT_EXCLUDE_REGEX = r"剩余|到期|官网|套餐|流量|重置|倍率[3-9]|实验"


@dataclass
class RegionFilter:
    region_code: str
    label: str
    include_regex: str
    exclude_regex: str = DEFAULT_EXCLUDE_REGEX

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RegionFilter":
        return cls(
            region_code=data.get("region_code", "ALL"),
            label=data.get("label", "全部"),
            include_regex=data.get("include_regex", ".*"),
            exclude_regex=data.get("exclude_regex", DEFAULT_EXCLUDE_REGEX),
        )


REGION_PRESETS: Dict[str, RegionFilter] = {
    "JP": RegionFilter("JP", "日本", r"日本|JP|Japan|Tokyo|Osaka|东京|大阪|🇯🇵"),
    "HK": RegionFilter("HK", "香港", r"香港|HK|Hong\s?Kong|🇭🇰"),
    "SG": RegionFilter("SG", "新加坡", r"新加坡|狮城|SG|Singapore|🇸🇬"),
    "US": RegionFilter("US", "美国", r"美国|US|USA|United\s?States|America|Los\s?Angeles|San\s?Jose|Seattle|New\s?York|🇺🇸"),
    "TW": RegionFilter("TW", "台湾", r"台湾|TW|Taiwan|Taipei|台北|🇹🇼"),
    "ALL": RegionFilter("ALL", "自动 / 全部", r".*"),
}


@dataclass
class AppRule:
    id: str
    display_name: str
    exe_path: str
    match_type: AppMatchType = AppMatchType.DIR_REGEX
    enabled: bool = True
    block_quic: bool = False
    bypass_lan: bool = True

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["match_type"] = self.match_type.value
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppRule":
        mt = data.get("match_type", AppMatchType.DIR_REGEX.value)
        return cls(
            id=data["id"],
            display_name=data.get("display_name", ""),
            exe_path=data.get("exe_path", ""),
            match_type=AppMatchType(mt),
            enabled=bool(data.get("enabled", True)),
            block_quic=bool(data.get("block_quic", False)),
            bypass_lan=bool(data.get("bypass_lan", True)),
        )


@dataclass
class SpeedTestConfig:
    test_url: str = "https://www.gstatic.com/generate_204"
    timeout_ms: int = 3000
    concurrency: int = 6
    min_improve_ms: int = 80
    min_improve_ratio: float = 0.20
    cooldown_sec: int = 300
    health_interval_sec: int = 30
    fail_threshold: int = 2
    blacklist_sec: int = 600

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SpeedTestConfig":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class IpVerifyConfig:
    strict_mode: bool = True
    expected_countries: List[str] = field(default_factory=lambda: ["JP"])
    allow_ips: List[str] = field(default_factory=list)
    deny_ips: List[str] = field(default_factory=list)
    allow_asns: List[str] = field(default_factory=list)
    deny_asns: List[str] = field(default_factory=list)
    timeout_ms: int = 4000

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IpVerifyConfig":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class ProxyNode:
    name: str
    type: str
    region: str = "OTHER"
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProxyNode":
        return cls(
            name=data["name"],
            type=data.get("type", "unknown"),
            region=data.get("region", "OTHER"),
            raw=dict(data.get("raw", {})),
        )


@dataclass
class SubscriptionRecord:
    id: str
    name: str
    url: str
    updated_at: str
    node_count: int
    source_format: str
    proxies: List[Dict[str, Any]] = field(default_factory=list)
    rules: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SubscriptionRecord":
        return cls(
            id=data["id"],
            name=data.get("name", "默认订阅"),
            url=data.get("url", ""),
            updated_at=data.get("updated_at", ""),
            node_count=int(data.get("node_count", len(data.get("proxies", [])))),
            source_format=data.get("source_format", "clash_yaml"),
            proxies=list(data.get("proxies", [])),
            rules=list(data.get("rules", [])),
        )


@dataclass
class IpInfo:
    ip: str
    country_code: str = ""
    country_name: str = ""
    city: str = ""
    region: str = ""
    asn: str = ""
    org: str = ""
    provider: str = ""
    verified: bool = False
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SwitchEvent:
    timestamp: str
    reason: str
    old_node: str
    new_node: str
    delay_ms: Optional[int]
    ip_info: Optional[Dict[str, Any]]
    success: bool
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AppConfig:
    proxy_mode: ProxyMode = ProxyMode.RULE
    system_proxy_enabled: bool = False
    tun_enabled: bool = False
    per_app_global_enabled: bool = False
    auto_disable_sysproxy_on_tun: bool = True
    kill_switch_enabled: bool = True
    auto_start: bool = False
    language: str = "zh-CN"
    selected_region: str = "JP"
    custom_include_regex: str = ""
    custom_exclude_regex: str = DEFAULT_EXCLUDE_REGEX
    active_subscription_id: str = ""
    last_node: str = ""
    was_connected: bool = False
    main_port: int = 17890
    probe_port: int = 17891
    app_rules: List[AppRule] = field(default_factory=list)
    speed_test: SpeedTestConfig = field(default_factory=SpeedTestConfig)
    ip_verify: IpVerifyConfig = field(default_factory=IpVerifyConfig)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "proxy_mode": self.proxy_mode.value,
            "system_proxy_enabled": self.system_proxy_enabled,
            "tun_enabled": self.tun_enabled,
            "per_app_global_enabled": self.per_app_global_enabled,
            "auto_disable_sysproxy_on_tun": self.auto_disable_sysproxy_on_tun,
            "kill_switch_enabled": self.kill_switch_enabled,
            "auto_start": self.auto_start,
            "language": self.language,
            "selected_region": self.selected_region,
            "custom_include_regex": self.custom_include_regex,
            "custom_exclude_regex": self.custom_exclude_regex,
            "active_subscription_id": self.active_subscription_id,
            "last_node": self.last_node,
            "was_connected": self.was_connected,
            "main_port": self.main_port,
            "probe_port": self.probe_port,
            "app_rules": [r.to_dict() for r in self.app_rules],
            "speed_test": self.speed_test.to_dict(),
            "ip_verify": self.ip_verify.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppConfig":
        pm = data.get("proxy_mode", ProxyMode.RULE.value)
        return cls(
            proxy_mode=ProxyMode(pm),
            system_proxy_enabled=bool(data.get("system_proxy_enabled", False)),
            tun_enabled=bool(data.get("tun_enabled", False)),
            per_app_global_enabled=bool(data.get("per_app_global_enabled", False)),
            auto_disable_sysproxy_on_tun=bool(data.get("auto_disable_sysproxy_on_tun", True)),
            kill_switch_enabled=bool(data.get("kill_switch_enabled", True)),
            auto_start=bool(data.get("auto_start", False)),
            language=data.get("language", "zh-CN"),
            selected_region=data.get("selected_region", "JP"),
            custom_include_regex=data.get("custom_include_regex", ""),
            custom_exclude_regex=data.get("custom_exclude_regex", DEFAULT_EXCLUDE_REGEX),
            active_subscription_id=data.get("active_subscription_id", ""),
            last_node=data.get("last_node", ""),
            was_connected=bool(data.get("was_connected", False)),
            main_port=int(data.get("main_port", 17890)),
            probe_port=int(data.get("probe_port", 17891)),
            app_rules=[AppRule.from_dict(r) for r in data.get("app_rules", [])],
            speed_test=SpeedTestConfig.from_dict(data.get("speed_test", {})),
            ip_verify=IpVerifyConfig.from_dict(data.get("ip_verify", {})),
        )


@dataclass
class RuntimeStatus:
    state: ConnectionState = ConnectionState.DISCONNECTED
    step_message: str = "未连接"
    error_message: str = ""
    proxy_mode: str = ProxyMode.RULE.value
    system_proxy_active: bool = False
    tun_active: bool = False
    per_app_global_active: bool = False
    is_admin: bool = False
    auto_start_enabled: bool = False
    kernel_running: bool = False
    current_node: str = ""
    current_delay_ms: Optional[int] = None
    subscription_name: str = ""
    selected_region: str = "JP"
    ip_info: Optional[Dict[str, Any]] = None
    last_speed_results: List[Dict[str, Any]] = field(default_factory=list)
    blacklisted_count: int = 0
    cooldown_remaining_sec: int = 0
    conflict_warning: str = ""
    up_bps: int = 0
    down_bps: int = 0
    fastest_node_name: str = ""
    fastest_download_mbps: Optional[float] = None
    last_dl_test_time: str = ""
    dl_testing: bool = False
    session_up_bytes: int = 0
    session_down_bytes: int = 0
    monthly_up_bytes: int = 0
    monthly_down_bytes: int = 0
    app_status_items: List[Dict[str, Any]] = field(default_factory=list)
    connection_profile: str = ""
    kill_switch_alert: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        return d
