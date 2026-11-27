"""Unit tests for dynamic Mihomo config generator & Per-App Global+TUN rules."""
from src.config_gen import ACTIVE_GROUP, PROBE_GROUP, generate_mihomo_config
from src.models import AppConfig, AppMatchType, AppRule, ProxyMode, SubscriptionRecord


def test_per_app_global_tun_rule_precedence():
    cfg = AppConfig(
        proxy_mode=ProxyMode.RULE,
        per_app_global_enabled=True,
        tun_enabled=True,
        app_rules=[
            AppRule(
                id="a1",
                display_name="TargetApp",
                exe_path=r"C:\Apps\TargetApp\app.exe",
                match_type=AppMatchType.DIR_REGEX,
                enabled=True,
                block_quic=True,
                bypass_lan=True,
            )
        ],
    )
    sub = SubscriptionRecord(
        id="s1",
        name="Test",
        url="",
        updated_at="",
        node_count=1,
        source_format="clash_yaml",
        proxies=[{"name": "JP-01", "type": "trojan", "server": "1.2.3.4", "port": 443, "password": "p"}],
        rules=["GEOIP,CN,DIRECT", "MATCH,PROXY"],
    )
    mcfg, secret = generate_mihomo_config(cfg, sub, ctrl_port=19090)
    assert len(secret) >= 32
    assert mcfg["mode"] == "rule"
    assert mcfg["find-process-mode"] == "always"
    assert mcfg["tun"]["enable"] is True
    assert mcfg["listeners"][0]["proxy"] == PROBE_GROUP

    rules = mcfg["rules"]
    app_rule_idx = next(i for i, r in enumerate(rules) if "PROCESS-PATH-REGEX," in r and f",{ACTIVE_GROUP}" in r)
    cn_idx = next(i for i, r in enumerate(rules) if r == "GEOIP,CN,DIRECT")
    assert app_rule_idx < cn_idx
    assert any("REJECT" in r and "DST-PORT,443" in r for r in rules[:cn_idx])
