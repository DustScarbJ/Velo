"""Region filtering, concurrent latency testing, anti-flapping, and strict IP verification."""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple

import httpx

from src.kernel import MihomoKernel
from src.models import (
    DEFAULT_EXCLUDE_REGEX,
    REGION_PRESETS,
    AppConfig,
    IpInfo,
    IpVerifyConfig,
    SpeedTestConfig,
)


def filter_region_nodes(
    proxies: List[Dict[str, Any]],
    region_code: str,
    custom_include: str = "",
    custom_exclude: str = DEFAULT_EXCLUDE_REGEX,
) -> List[str]:
    """Filter proxy node names by region preset / custom regex and exclude keywords."""
    preset = REGION_PRESETS.get(region_code, REGION_PRESETS["ALL"])
    inc_pattern = custom_include.strip() or preset.include_regex
    exc_pattern = custom_exclude.strip()

    inc_re = re.compile(inc_pattern, re.IGNORECASE)
    exc_re = re.compile(exc_pattern, re.IGNORECASE) if exc_pattern else None

    matched: List[str] = []
    for p in proxies:
        name = str(p.get("name", "")).strip()
        if not name:
            continue
        if exc_re and exc_re.search(name):
            continue
        if inc_re.search(name):
            matched.append(name)
    return matched


def should_switch_node(
    current_node: str,
    current_delay_ms: Optional[int],
    best_node: str,
    best_delay_ms: int,
    last_switch_ts: float,
    cfg: SpeedTestConfig,
    force: bool = False,
) -> Tuple[bool, str]:
    """Check cooldown and minimum improvement threshold to avoid flapping."""
    if not current_node or current_node == best_node or force:
        return True, "初始连接或故障切换"
    if current_delay_ms is None or current_delay_ms <= 0:
        return True, "当前节点无有效延迟"

    now = time.monotonic()
    elapsed = now - last_switch_ts
    if elapsed < cfg.cooldown_sec:
        rem = int(cfg.cooldown_sec - elapsed)
        return False, f"冷却中（剩余 {rem}s）"

    diff = current_delay_ms - best_delay_ms
    ratio = diff / float(current_delay_ms)
    if diff >= cfg.min_improve_ms or ratio >= cfg.min_improve_ratio:
        return True, f"延迟优化 {current_delay_ms}ms -> {best_delay_ms}ms"
    return False, f"提升未达阈值（当前 {current_delay_ms}ms vs 候选 {best_delay_ms}ms）"


class Scheduler:
    def __init__(self, kernel: MihomoKernel) -> None:
        self.kernel = kernel
        self.blacklist: Dict[str, float] = {}  # node_name -> expire_monotonic_ts
        self.last_switch_ts: float = 0.0

    def is_blacklisted(self, node_name: str) -> bool:
        exp = self.blacklist.get(node_name)
        if exp is None:
            return False
        if time.monotonic() >= exp:
            self.blacklist.pop(node_name, None)
            return False
        return True

    def mark_blacklist(self, node_name: str, duration_sec: int) -> None:
        self.blacklist[node_name] = time.monotonic() + duration_sec

    def active_blacklist_count(self) -> int:
        now = time.monotonic()
        expired = [k for k, v in self.blacklist.items() if now >= v]
        for k in expired:
            self.blacklist.pop(k, None)
        return len(self.blacklist)

    def cooldown_remaining(self, cooldown_sec: int) -> int:
        if self.last_switch_ts <= 0:
            return 0
        rem = cooldown_sec - (time.monotonic() - self.last_switch_ts)
        return max(0, int(rem))

    def test_candidates(
        self,
        candidates: List[str],
        cfg: SpeedTestConfig,
    ) -> List[Tuple[str, Optional[int]]]:
        """Concurrently test candidate nodes and return sorted list of (name, delay_ms)."""
        active = [n for n in candidates if not self.is_blacklisted(n)]
        if not active:
            # If all candidates were blacklisted, allow retrying all
            active = list(candidates)

        workers = max(1, min(cfg.concurrency, len(active), 8))
        results: List[Tuple[str, Optional[int]]] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fut_map = {
                pool.submit(self.kernel.test_node_delay, name, cfg.test_url, cfg.timeout_ms): name
                for name in active
            }
            for fut in as_completed(fut_map):
                name = fut_map[fut]
                try:
                    delay = fut.result()
                except Exception:
                    delay = None
                results.append((name, delay))

        # Sort valid delays ascending, failed (None) at end
        results.sort(key=lambda x: (x[1] is None, x[1] if x[1] is not None else 999999))
        return results

    def query_exit_ip(self, proxy_port: int, timeout_ms: int = 4000) -> Optional[IpInfo]:
        """Query exit IP via multiple GeoIP providers through the specified local proxy port."""
        proxy_url = f"http://127.0.0.1:{proxy_port}"
        timeout = max(2.0, timeout_ms / 1000.0)
        headers = {"User-Agent": "curl/8.5.0"}

        providers = [
            ("api.ip.sb", "https://api.ip.sb/geoip"),
            ("ipwho.is", "https://ipwho.is/"),
            ("ipinfo.io", "https://ipinfo.io/json"),
            ("cloudflare", "https://cloudflare.com/cdn-cgi/trace"),
        ]

        with httpx.Client(proxy=proxy_url, timeout=timeout, trust_env=False) as client:
            for pname, url in providers:
                try:
                    resp = client.get(url, headers=headers)
                    if resp.status_code != 200:
                        continue
                    if pname == "cloudflare":
                        kv = dict(
                            line.split("=", 1)
                            for line in resp.text.splitlines()
                            if "=" in line
                        )
                        ip = kv.get("ip", "").strip()
                        loc = kv.get("loc", "").strip().upper()
                        if ip:
                            return IpInfo(ip=ip, country_code=loc, country_name=loc, provider=pname)
                        continue

                    data = resp.json()
                    if pname == "api.ip.sb":
                        ip = str(data.get("ip", "")).strip()
                        cc = str(data.get("country_code", "")).strip().upper()
                        if ip:
                            return IpInfo(
                                ip=ip,
                                country_code=cc,
                                country_name=str(data.get("country", cc)),
                                city=str(data.get("city", "") or ""),
                                region=str(data.get("region", "") or ""),
                                asn=str(data.get("asn", "")),
                                org=str(data.get("organization", "")),
                                provider=pname,
                            )
                    elif pname == "ipwho.is":
                        if data.get("success") is False:
                            continue
                        ip = str(data.get("ip", "")).strip()
                        cc = str(data.get("country_code", "")).strip().upper()
                        conn = data.get("connection") or {}
                        if ip:
                            return IpInfo(
                                ip=ip,
                                country_code=cc,
                                country_name=str(data.get("country", cc)),
                                city=str(data.get("city", "") or ""),
                                region=str(data.get("region", "") or ""),
                                asn=str(conn.get("asn", "")),
                                org=str(conn.get("org", "")),
                                provider=pname,
                            )
                    elif pname == "ipinfo.io":
                        ip = str(data.get("ip", "")).strip()
                        cc = str(data.get("country", "")).strip().upper()
                        if ip:
                            return IpInfo(
                                ip=ip,
                                country_code=cc,
                                country_name=cc,
                                city=str(data.get("city", "") or ""),
                                region=str(data.get("region", "") or ""),
                                org=str(data.get("org", "")),
                                provider=pname,
                            )
                except Exception:
                    continue
        return None

    def verify_ip(self, info: Optional[IpInfo], cfg: IpVerifyConfig, selected_region: str) -> IpInfo:
        """Strictly validate exit IP against expected region/country, allow/deny IPs & ASNs."""
        if info is None or not info.ip:
            return IpInfo(ip="", verified=False, reason="无法获取出口 IP（所有检测源均超时或失败）")

        if info.ip in cfg.deny_ips:
            info.verified = False
            info.reason = f"出口 IP {info.ip} 位于黑名单"
            return info

        if cfg.allow_ips and info.ip not in cfg.allow_ips:
            info.verified = False
            info.reason = f"出口 IP {info.ip} 不在白名单内"
            return info

        if info.asn and any(a == info.asn for a in cfg.deny_asns):
            info.verified = False
            info.reason = f"出口 ASN {info.asn} 位于黑名单"
            return info

        if cfg.allow_asns and info.asn not in cfg.allow_asns:
            info.verified = False
            info.reason = f"出口 ASN {info.asn or '未知'} 不在白名单内"
            return info

        expected = list(cfg.expected_countries)
        if selected_region and selected_region != "ALL" and selected_region not in expected:
            expected = [selected_region]

        if cfg.strict_mode and selected_region != "ALL" and expected:
            if not info.country_code or info.country_code.upper() not in [c.upper() for c in expected]:
                info.verified = False
                info.reason = f"出口地区不符：期望 {'/'.join(expected)}，实际为 {info.country_code or '未知'} ({info.ip})"
                return info

        info.verified = True
        info.reason = "IP 校验通过"
        return info

    @staticmethod
    def build_expected_countries(cfg: AppConfig) -> List[str]:
        if cfg.selected_region and cfg.selected_region != "ALL":
            return [cfg.selected_region]
        return []

    def measure_download_mbps(
        self,
        proxy_port: int,
        max_bytes: int = 2_000_000,
        timeout_sec: float = 6.0,
    ) -> Optional[float]:
        """Stream up to max_bytes through local proxy port and return speed in MB/s."""
        proxy_url = f"http://127.0.0.1:{proxy_port}"
        urls = [
            f"https://speed.cloudflare.com/__down?bytes={max_bytes}",
            "https://cachefly.cachefly.net/10mb.test",
        ]
        timeout = httpx.Timeout(connect=3.5, read=timeout_sec, write=3.5, pool=3.5)
        with httpx.Client(proxy=proxy_url, timeout=timeout, trust_env=False, follow_redirects=True) as client:
            for url in urls:
                bytes_read = 0
                t0 = time.monotonic()
                try:
                    with client.stream("GET", url, headers={"User-Agent": "curl/8.5.0"}) as resp:
                        if resp.status_code != 200:
                            continue
                        for chunk in resp.iter_bytes(chunk_size=32768):
                            if not chunk:
                                continue
                            bytes_read += len(chunk)
                            elapsed = time.monotonic() - t0
                            if bytes_read >= max_bytes or elapsed >= timeout_sec:
                                break
                    elapsed = time.monotonic() - t0
                    if bytes_read >= 65536 and elapsed > 0.05:
                        return round((bytes_read / elapsed) / (1024 * 1024), 2)
                except Exception:
                    elapsed = time.monotonic() - t0
                    if bytes_read >= 65536 and elapsed > 0.05:
                        return round((bytes_read / elapsed) / (1024 * 1024), 2)
                    continue
        return None
