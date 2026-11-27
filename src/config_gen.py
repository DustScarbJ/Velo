"""Dynamic Mihomo runtime.yaml generator with Per-App Global+TUN & IP_PROBE listener."""
from __future__ import annotations

import re
import secrets
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

from src.models import AppConfig, AppMatchType, AppRule, ProxyMode, SubscriptionRecord

ACTIVE_GROUP = "ACTIVE_PROXY"
PROBE_GROUP = "IP_PROBE"

_BUILTIN_FALLBACK_RULES = [
    "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
    "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "GEOIP,CN,DIRECT,no-resolve",
    f"MATCH,{ACTIVE_GROUP}",
]


def _escape_regex_path(path_str: str) -> str:
    return re.escape(path_str.rstrip("\\/"))


def build_app_rules(app_rules: List[AppRule]) -> List[str]:
    """Generate top-priority Mihomo rules for per-app Global Proxy + TUN."""
    enabled_apps = [r for r in app_rules if r.enabled and r.exe_path.strip()]
    if not enabled_apps:
        return []

    rules: List[str] = []
    # If any app wants LAN bypass, keep RFC1918 direct before forced proxy rules
    if any(r.bypass_lan for r in enabled_apps):
        rules.extend([
            "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
            "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
            "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
        ])

    for app in enabled_apps:
        exe = app.exe_path.strip()
        proc_name = Path(exe).name
        if app.match_type == AppMatchType.DIR_REGEX:
            parent_dir = str(Path(exe).parent)
            escaped_dir = _escape_regex_path(parent_dir)
            matcher = f"PROCESS-PATH-REGEX,(?i)^{escaped_dir}\\\\.*"
        elif app.match_type == AppMatchType.EXE_PATH:
            matcher = f"PROCESS-PATH,{exe}"
        else:
            matcher = f"PROCESS-NAME,{proc_name}"

        if app.block_quic:
            rules.append(f"AND,(({matcher}),(NETWORK,UDP),(DST-PORT,443)),REJECT")

        rules.append(f"{matcher},{ACTIVE_GROUP}")

    return rules


def _rewrite_subscription_rules(raw_rules: List[str]) -> List[str]:
    """Normalize subscription rules to target ACTIVE_PROXY, keeping DIRECT/REJECT."""
    out: List[str] = []
    for line in raw_rules:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        # Skip RULE-SET unless provider exists; we don't emit external rule-providers in standalone mode
        if s.upper().startswith("RULE-SET,"):
            continue
        parts = [p.strip() for p in s.split(",")]
        if len(parts) < 2:
            continue
        if parts[0].upper() == "MATCH":
            target = parts[1].upper()
            if target not in ("DIRECT", "REJECT"):
                parts[1] = ACTIVE_GROUP
            out.append(",".join(parts))
            continue
        if len(parts) >= 3:
            target = parts[2].upper()
            if target not in ("DIRECT", "REJECT", "REJECT-DROP", "PASS"):
                parts[2] = ACTIVE_GROUP
            out.append(",".join(parts))
    if not any(r.upper().startswith("MATCH,") for r in out):
        out.append(f"MATCH,{ACTIVE_GROUP}")
    return out


def generate_mihomo_config(
    cfg: AppConfig,
    sub: SubscriptionRecord,
    ctrl_port: int,
    secret: str | None = None,
) -> Tuple[Dict[str, Any], str]:
    """Build complete Mihomo config dict and return (config_dict, secret)."""
    api_secret = secret or secrets.token_hex(24)
    node_names = [str(p["name"]) for p in sub.proxies if p.get("name")]
    if not node_names:
        raise ValueError("订阅中没有可用节点")

    # Build ordered rules
    rules: List[str] = [
        "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,::1/128,DIRECT,no-resolve",
    ]
    if cfg.proxy_mode == ProxyMode.RULE and cfg.per_app_global_enabled:
        rules.extend(build_app_rules(cfg.app_rules))

    if sub.rules:
        rules.extend(_rewrite_subscription_rules(sub.rules))
    else:
        rules.extend(_BUILTIN_FALLBACK_RULES)

    tun_enable = cfg.tun_enabled or (
        cfg.proxy_mode == ProxyMode.RULE and cfg.per_app_global_enabled and any(r.enabled for r in cfg.app_rules)
    )

    mihomo_cfg: Dict[str, Any] = {
        "mixed-port": cfg.main_port,
        "allow-lan": False,
        "bind-address": "127.0.0.1",
        "mode": cfg.proxy_mode.value,
        "log-level": "info",
        "ipv6": False,
        "find-process-mode": "always",
        "external-controller": f"127.0.0.1:{ctrl_port}",
        "secret": api_secret,
        "listeners": [
            {
                "name": "ip-probe-in",
                "type": "http",
                "port": cfg.probe_port,
                "listen": "127.0.0.1",
                "proxy": PROBE_GROUP,
            }
        ],
        "dns": {
            "enable": True,
            "ipv6": False,
            "listen": "127.0.0.1:1053",
            "enhanced-mode": "fake-ip",
            "fake-ip-range": "198.18.0.1/16",
            "default-nameserver": ["223.5.5.5", "119.29.29.29"],
            "nameserver": [
                "https://223.5.5.5/dns-query",
                "https://120.53.53.53/dns-query",
            ],
            "proxy-server-nameserver": ["223.5.5.5", "119.29.29.29"],
        },
        "tun": {
            "enable": bool(tun_enable),
            "stack": "mixed",
            "auto-route": True,
            "auto-detect-interface": True,
            "strict-route": True,
            "dns-hijack": ["any:53", "tcp://any:53"],
            "route-exclude-address": ["127.0.0.0/8"],
        },
        "proxies": sub.proxies,
        "proxy-groups": [
            {
                "name": ACTIVE_GROUP,
                "type": "select",
                "proxies": node_names,
            },
            {
                "name": PROBE_GROUP,
                "type": "select",
                "proxies": node_names,
            },
        ],
        "rules": rules,
    }
    return mihomo_cfg, api_secret


def write_runtime_yaml(mihomo_cfg: Dict[str, Any], target_path: Path) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(mihomo_cfg, allow_unicode=True, sort_keys=False)
    tmp = target_path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(target_path)
    return target_path
