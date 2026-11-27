"""Unit tests for subscription parser."""
import base64
import json

from src.subscription import parse_subscription_content


def test_parse_clash_yaml():
    yaml_text = """
proxies:
  - { name: '🇯🇵 Tokyo 01', type: trojan, server: jp.example.com, port: 443, password: abc }
  - { name: '剩余流量：10GB', type: trojan, server: info.example.com, port: 443, password: abc }
rules:
  - GEOIP,CN,DIRECT
  - MATCH,PROXY
"""
    fmt, proxies, rules = parse_subscription_content(yaml_text)
    assert fmt == "clash_yaml"
    assert len(proxies) == 2
    assert proxies[0]["name"] == "🇯🇵 Tokyo 01"
    assert len(rules) == 2


def test_parse_base64_uris():
    vmess_obj = {"v": "2", "ps": "HK-Node", "add": "hk.example.com", "port": "443", "id": "11111111-1111-1111-1111-111111111111", "aid": "0", "net": "ws", "tls": "tls"}
    vmess_b64 = base64.b64encode(json.dumps(vmess_obj).encode()).decode()
    raw = "\n".join([
        f"vmess://{vmess_b64}",
        "trojan://pass123@jp.example.com:443?sni=jp.example.com#JP-Trojan",
        "vless://22222222-2222-2222-2222-222222222222@us.example.com:443?security=tls&type=tcp#US-VLESS",
        "hysteria2://hy2pass@sg.example.com:8443?sni=sg.example.com#SG-HY2",
        "tuic://33333333-3333-3333-3333-333333333333:tpass@tw.example.com:443#TW-TUIC",
    ])
    b64_sub = base64.b64encode(raw.encode()).decode()
    fmt, proxies, _ = parse_subscription_content(b64_sub)
    assert fmt == "base64_uri"
    assert [p["type"] for p in proxies] == ["vmess", "trojan", "vless", "hysteria2", "tuic"]


def test_parse_singbox_json():
    sb = {
        "outbounds": [
            {"type": "direct", "tag": "direct"},
            {"type": "trojan", "tag": "JP-SB", "server": "jp.example.com", "server_port": 443, "password": "pw", "tls": {"enabled": True, "server_name": "jp.example.com"}},
        ]
    }
    fmt, proxies, _ = parse_subscription_content(json.dumps(sb))
    assert fmt == "singbox_json"
    assert len(proxies) == 1
    assert proxies[0]["name"] == "JP-SB"
