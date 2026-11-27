"""Unified subscription fetcher & parser (Clash YAML, Base64/URI, sing-box JSON)."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import yaml

from src.models import REGION_PRESETS, SubscriptionRecord

SUPPORTED_URI_SCHEMES = ("vmess://", "vless://", "trojan://", "ss://", "hysteria2://", "hy2://", "tuic://")


def infer_region(name: str) -> str:
    for code, preset in REGION_PRESETS.items():
        if code == "ALL":
            continue
        if re.search(preset.include_regex, name, re.IGNORECASE):
            return code
    return "OTHER"


def _b64_decode(data: str) -> str:
    s = data.strip()
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s.encode("utf-8")).decode("utf-8", errors="replace")


def _parse_vmess(uri: str) -> Optional[Dict[str, Any]]:
    raw = uri[len("vmess://"):].strip()
    try:
        payload = json.loads(_b64_decode(raw))
    except Exception:
        return None
    name = str(payload.get("ps") or payload.get("add") or "vmess-node").strip()
    proxy: Dict[str, Any] = {
        "name": name,
        "type": "vmess",
        "server": payload["add"],
        "port": int(payload["port"]),
        "uuid": payload["id"],
        "alterId": int(payload.get("aid", 0)),
        "cipher": payload.get("scy", "auto"),
        "udp": True,
    }
    if str(payload.get("tls", "")).lower() in ("tls", "1", "true"):
        proxy["tls"] = True
        if payload.get("sni"):
            proxy["servername"] = payload["sni"]
    net = payload.get("net", "tcp")
    if net and net != "tcp":
        proxy["network"] = net
    if net == "ws":
        ws_opts: Dict[str, Any] = {"path": payload.get("path") or "/"}
        if payload.get("host"):
            ws_opts["headers"] = {"Host": payload["host"]}
        proxy["ws-opts"] = ws_opts
    elif net == "grpc" and payload.get("path"):
        proxy["grpc-opts"] = {"grpc-service-name": payload["path"]}
    return proxy


def _parse_vless(uri: str) -> Optional[Dict[str, Any]]:
    p = urlparse(uri)
    if not p.hostname or not p.port:
        return None
    qs = parse_qs(p.query)
    name = unquote(p.fragment) if p.fragment else f"{p.hostname}:{p.port}"
    proxy: Dict[str, Any] = {
        "name": name.strip(),
        "type": "vless",
        "server": p.hostname,
        "port": int(p.port),
        "uuid": unquote(p.username or ""),
        "udp": True,
    }
    if qs.get("flow"):
        proxy["flow"] = qs["flow"][0]
    sec = qs.get("security", [""])[0].lower()
    if sec in ("tls", "reality"):
        proxy["tls"] = True
    if qs.get("sni"):
        proxy["servername"] = qs["sni"][0]
    if qs.get("fp"):
        proxy["client-fingerprint"] = qs["fp"][0]
    if sec == "reality":
        ropts: Dict[str, Any] = {}
        if qs.get("pbk"):
            ropts["public-key"] = qs["pbk"][0]
        if qs.get("sid"):
            ropts["short-id"] = qs["sid"][0]
        if ropts:
            proxy["reality-opts"] = ropts
    net = qs.get("type", ["tcp"])[0]
    if net and net != "tcp":
        proxy["network"] = net
    if net == "ws":
        ws_opts: Dict[str, Any] = {"path": qs.get("path", ["/"])[0]}
        if qs.get("host"):
            ws_opts["headers"] = {"Host": qs["host"][0]}
        proxy["ws-opts"] = ws_opts
    elif net == "grpc" and qs.get("serviceName"):
        proxy["grpc-opts"] = {"grpc-service-name": qs["serviceName"][0]}
    return proxy


def _parse_trojan(uri: str) -> Optional[Dict[str, Any]]:
    p = urlparse(uri)
    if not p.hostname or not p.port:
        return None
    qs = parse_qs(p.query)
    name = unquote(p.fragment) if p.fragment else f"{p.hostname}:{p.port}"
    proxy: Dict[str, Any] = {
        "name": name.strip(),
        "type": "trojan",
        "server": p.hostname,
        "port": int(p.port),
        "password": unquote(p.username or ""),
        "udp": True,
    }
    if qs.get("sni"):
        proxy["sni"] = qs["sni"][0]
    if qs.get("allowInsecure", ["0"])[0] in ("1", "true"):
        proxy["skip-cert-verify"] = True
    net = qs.get("type", ["tcp"])[0]
    if net and net != "tcp":
        proxy["network"] = net
    if net == "ws":
        ws_opts: Dict[str, Any] = {"path": qs.get("path", ["/"])[0]}
        if qs.get("host"):
            ws_opts["headers"] = {"Host": qs["host"][0]}
        proxy["ws-opts"] = ws_opts
    return proxy


def _parse_ss(uri: str) -> Optional[Dict[str, Any]]:
    body = uri[len("ss://"):]
    name = ""
    if "#" in body:
        body, frag = body.split("#", 1)
        name = unquote(frag).strip()
    if "?" in body:
        body, _ = body.split("?", 1)
    if "@" in body:
        userinfo, hostport = body.rsplit("@", 1)
        if ":" not in userinfo:
            userinfo = _b64_decode(userinfo)
        method, password = userinfo.split(":", 1)
    else:
        decoded = _b64_decode(body)
        userinfo, hostport = decoded.rsplit("@", 1)
        method, password = userinfo.split(":", 1)
    host, port_str = hostport.rsplit(":", 1)
    host = host.strip("[]")
    return {
        "name": name or f"{host}:{port_str}",
        "type": "ss",
        "server": host,
        "port": int(port_str),
        "cipher": method,
        "password": password,
        "udp": True,
    }


def _parse_hysteria2(uri: str) -> Optional[Dict[str, Any]]:
    norm = uri.replace("hy2://", "hysteria2://", 1)
    p = urlparse(norm)
    if not p.hostname or not p.port:
        return None
    qs = parse_qs(p.query)
    name = unquote(p.fragment) if p.fragment else f"{p.hostname}:{p.port}"
    proxy: Dict[str, Any] = {
        "name": name.strip(),
        "type": "hysteria2",
        "server": p.hostname,
        "port": int(p.port),
        "password": unquote(p.username or ""),
    }
    if qs.get("sni"):
        proxy["sni"] = qs["sni"][0]
    if qs.get("insecure", ["0"])[0] in ("1", "true"):
        proxy["skip-cert-verify"] = True
    if qs.get("obfs"):
        proxy["obfs"] = qs["obfs"][0]
    if qs.get("obfs-password"):
        proxy["obfs-password"] = qs["obfs-password"][0]
    return proxy


def _parse_tuic(uri: str) -> Optional[Dict[str, Any]]:
    p = urlparse(uri)
    if not p.hostname or not p.port:
        return None
    qs = parse_qs(p.query)
    name = unquote(p.fragment) if p.fragment else f"{p.hostname}:{p.port}"
    proxy: Dict[str, Any] = {
        "name": name.strip(),
        "type": "tuic",
        "server": p.hostname,
        "port": int(p.port),
        "uuid": unquote(p.username or ""),
        "password": unquote(p.password or ""),
        "udp": True,
    }
    if qs.get("sni"):
        proxy["sni"] = qs["sni"][0]
    if qs.get("congestion_control"):
        proxy["congestion-controller"] = qs["congestion_control"][0]
    if qs.get("alpn"):
        proxy["alpn"] = qs["alpn"][0].split(",")
    return proxy


def parse_uri_line(line: str) -> Optional[Dict[str, Any]]:
    line = line.strip()
    if not line:
        return None
    try:
        if line.startswith("vmess://"):
            return _parse_vmess(line)
        if line.startswith("vless://"):
            return _parse_vless(line)
        if line.startswith("trojan://"):
            return _parse_trojan(line)
        if line.startswith("ss://"):
            return _parse_ss(line)
        if line.startswith(("hysteria2://", "hy2://")):
            return _parse_hysteria2(line)
        if line.startswith("tuic://"):
            return _parse_tuic(line)
    except Exception:
        return None
    return None


def _parse_singbox_json(data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    proxies: List[Dict[str, Any]] = []
    for ob in data.get("outbounds", []):
        if not isinstance(ob, dict):
            continue
        otype = ob.get("type", "")
        tag = ob.get("tag") or ob.get("server") or ""
        if otype in ("direct", "block", "dns", "selector", "urltest") or not tag:
            continue
        if otype == "shadowsocks":
            proxies.append({
                "name": tag,
                "type": "ss",
                "server": ob["server"],
                "port": int(ob["server_port"]),
                "cipher": ob.get("method", "aes-256-gcm"),
                "password": ob.get("password", ""),
                "udp": True,
            })
        elif otype in ("vmess", "vless", "trojan", "hysteria2", "tuic"):
            p: Dict[str, Any] = {
                "name": tag,
                "type": otype,
                "server": ob["server"],
                "port": int(ob["server_port"]),
                "udp": True,
            }
            if ob.get("uuid"):
                p["uuid"] = ob["uuid"]
            if ob.get("password"):
                p["password"] = ob["password"]
            tls = ob.get("tls", {})
            if isinstance(tls, dict) and tls.get("enabled"):
                p["tls"] = True
                if tls.get("server_name"):
                    p["sni"] = tls["server_name"]
                if tls.get("insecure"):
                    p["skip-cert-verify"] = True
            proxies.append(p)
    return proxies, []


def _dedupe_names(proxies: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: Dict[str, int] = {}
    out: List[Dict[str, Any]] = []
    for p in proxies:
        if not isinstance(p, dict) or not p.get("name") or not p.get("type"):
            continue
        name = str(p["name"]).strip()
        if name in seen:
            seen[name] += 1
            name = f"{name} #{seen[name]}"
        else:
            seen[name] = 1
        item = dict(p)
        item["name"] = name
        out.append(item)
    return out


def parse_subscription_content(raw_text: str) -> Tuple[str, List[Dict[str, Any]], List[str]]:
    """Parse Clash YAML, sing-box JSON, Base64 URI list, or raw URI lines."""
    text = raw_text.strip()
    if not text:
        raise ValueError("订阅内容为空")

    # 1. Try sing-box JSON
    if text.startswith("{"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict) and "outbounds" in obj:
                proxies, rules = _parse_singbox_json(obj)
                if proxies:
                    return "singbox_json", _dedupe_names(proxies), rules
        except Exception:
            pass

    # 2. Try raw URI lines
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines and any(ln.startswith(SUPPORTED_URI_SCHEMES) for ln in lines[:10]):
        proxies = [p for ln in lines if (p := parse_uri_line(ln)) is not None]
        if proxies:
            return "uri_list", _dedupe_names(proxies), []

    # 3. Try Clash YAML
    if "proxies:" in text or "proxy-groups:" in text:
        try:
            obj = yaml.safe_load(text)
            if isinstance(obj, dict) and isinstance(obj.get("proxies"), list):
                proxies = _dedupe_names(obj["proxies"])
                rules = [str(r) for r in obj.get("rules", []) if isinstance(r, str)]
                if proxies:
                    return "clash_yaml", proxies, rules
        except Exception:
            pass

    # 4. Try Base64 encoded URI list or Base64 Clash YAML
    try:
        decoded = _b64_decode(text)
        dlines = [ln.strip() for ln in decoded.splitlines() if ln.strip()]
        if dlines and any(ln.startswith(SUPPORTED_URI_SCHEMES) for ln in dlines[:10]):
            proxies = [p for ln in dlines if (p := parse_uri_line(ln)) is not None]
            if proxies:
                return "base64_uri", _dedupe_names(proxies), []
        if "proxies:" in decoded:
            obj = yaml.safe_load(decoded)
            if isinstance(obj, dict) and isinstance(obj.get("proxies"), list):
                proxies = _dedupe_names(obj["proxies"])
                rules = [str(r) for r in obj.get("rules", []) if isinstance(r, str)]
                if proxies:
                    return "clash_yaml", proxies, rules
    except Exception:
        pass

    raise ValueError("无法识别的订阅格式，请确认链接或内容为 Clash YAML / Base64 / 节点链接 / sing-box JSON")


def fetch_and_parse_subscription(
    source: str,
    name: str = "",
    sub_id: str = "",
    timeout_sec: int = 20,
) -> SubscriptionRecord:
    """Fetch subscription from URL or parse pasted content directly."""
    src = source.strip()
    is_url = src.startswith(("http://", "https://"))
    if is_url:
        headers = {"User-Agent": "clash-verge/v1.7.7"}
        with httpx.Client(timeout=timeout_sec, follow_redirects=True, verify=True) as client:
            resp = client.get(src, headers=headers)
            resp.raise_for_status()
            raw_text = resp.text
        url_to_store = src
        default_name = name or urlparse(src).netloc or "在线订阅"
    else:
        raw_text = src
        url_to_store = ""
        default_name = name or "本地导入订阅"

    fmt, proxies, rules = parse_subscription_content(raw_text)
    sid = sub_id or hashlib.sha256((url_to_store or default_name).encode("utf-8")).hexdigest()[:12]
    return SubscriptionRecord(
        id=sid,
        name=name or default_name,
        url=url_to_store,
        updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        node_count=len(proxies),
        source_format=fmt,
        proxies=proxies,
        rules=rules,
    )
