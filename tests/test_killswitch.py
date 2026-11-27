"""Unit tests for dual-criteria auto-switching, local network diagnostics, and app kill-switch."""
from src.controller import AppController
from src.models import AppMatchType, AppRule, ConnectionState, IpInfo, SubscriptionRecord
from src.storage import Storage


def test_kill_switch_distinguishes_local_vs_provider_outage(tmp_path, monkeypatch):
    st = Storage(tmp_path)
    ctrl = AppController(st)
    ctrl.cfg.app_rules = [
        AppRule(id="a1", display_name="TargetApp", exe_path=r"C:\Apps\Target\app.exe", match_type=AppMatchType.DIR_REGEX, enabled=True)
    ]
    ctrl.cfg.per_app_global_enabled = True
    ctrl.cfg.kill_switch_enabled = True
    ctrl._status.connection_profile = "strict_app"

    killed_calls = []
    monkeypatch.setattr("src.controller.terminate_app_rules", lambda rules: killed_calls.append(len(rules)) or ["app.exe (PID 1234)"])

    # Case 1: Local internet down
    monkeypatch.setattr("src.controller.check_local_internet", lambda timeout_sec=2.5: False)
    msg1 = ctrl._trigger_kill_switch("all_nodes_failed")
    assert "本机已断网" in msg1
    assert "app.exe (PID 1234)" in msg1

    # Case 2: Local internet OK -> provider issue
    monkeypatch.setattr("src.controller.check_local_internet", lambda timeout_sec=2.5: True)
    msg2 = ctrl._trigger_kill_switch("all_nodes_failed")
    assert "本机网络正常" in msg2 and "代理服务商" in msg2
    assert "app.exe (PID 1234)" in msg2
    assert len(killed_calls) == 2


def test_dual_criteria_requires_lower_latency_and_faster_download(tmp_path, monkeypatch):
    st = Storage(tmp_path)
    ctrl = AppController(st)
    sub = SubscriptionRecord(
        id="s1",
        name="Test",
        url="",
        updated_at="",
        node_count=2,
        source_format="clash_yaml",
        proxies=[
            {"name": "JP-1", "type": "trojan", "server": "1.1.1.1", "port": 443, "password": "p"},
            {"name": "JP-2", "type": "trojan", "server": "2.2.2.2", "port": 443, "password": "p"},
        ],
    )
    st.save_subscription(sub)
    ctrl.cfg.active_subscription_id = "s1"
    ctrl.cfg.selected_region = "JP"
    ctrl._status.state = ConnectionState.CONNECTED
    ctrl._status.current_node = "JP-1"
    ctrl._status.current_delay_ms = 100
    ctrl.scheduler.last_switch_ts = 0.0

    monkeypatch.setattr(ctrl.kernel, "is_running", lambda: True)
    monkeypatch.setattr(ctrl.kernel, "select_proxy", lambda grp, name: None)
    monkeypatch.setattr(ctrl.kernel, "get_proxy_group", lambda grp: {"now": "JP-2"})

    # JP-2 has higher download speed (5.0 vs 2.0) but HIGHER latency (150ms vs 100ms) -> must NOT switch
    monkeypatch.setattr(ctrl.scheduler, "test_candidates", lambda cands, cfg: [("JP-1", 100), ("JP-2", 150)])
    monkeypatch.setattr(ctrl.scheduler, "query_exit_ip", lambda port, timeout_ms=4000: IpInfo(ip="103.1.2.3", country_code="JP", verified=True))
    speeds = {"JP-1": 2.0, "JP-2": 5.0}
    probe_seq = iter(["JP-1", "JP-2"])
    monkeypatch.setattr(ctrl.scheduler, "measure_download_mbps", lambda port, max_bytes=2000000, timeout_sec=5.0: speeds[next(probe_seq)])

    ctrl._run_fastest_download_probe()
    assert ctrl._status.current_node == "JP-1"
    assert ctrl._status.fastest_node_name == "JP-2"

    # Now JP-2 has BOTH lower latency (60ms < 100ms) AND faster download (5.0 > 2.0) -> MUST switch
    monkeypatch.setattr(ctrl.scheduler, "test_candidates", lambda cands, cfg: [("JP-2", 60), ("JP-1", 100)])
    probe_seq2 = iter(["JP-2", "JP-1"])
    monkeypatch.setattr(ctrl.scheduler, "measure_download_mbps", lambda port, max_bytes=2000000, timeout_sec=5.0: speeds[next(probe_seq2)])

    ctrl._run_fastest_download_probe()
    assert ctrl._status.current_node == "JP-2"
    assert ctrl._status.current_delay_ms == 60


def test_connect_web_rule_profile_flags(tmp_path, monkeypatch):
    st = Storage(tmp_path)
    ctrl = AppController(st)
    monkeypatch.setattr(ctrl, "connect", lambda: {"ok": True})
    res = ctrl.connect_web_rule()
    assert res["ok"] is True
    assert ctrl.cfg.per_app_global_enabled is False
    assert ctrl.cfg.tun_enabled is False
    assert ctrl.cfg.system_proxy_enabled is True
    assert ctrl._status.connection_profile == "web_rule"
