"""Unit tests for region filtering, anti-flapping, and strict IP verification."""
import time

from src.kernel import MihomoKernel
from src.models import IpInfo, IpVerifyConfig, SpeedTestConfig
from src.scheduler import Scheduler, filter_region_nodes, should_switch_node
from src.storage import Storage


def test_filter_region_nodes_excludes_pseudo_nodes():
    proxies = [
        {"name": "剩余流量：34.08 GB"},
        {"name": "套餐到期：长期有效"},
        {"name": "🇯🇵|日本-中转 01"},
        {"name": "🇭🇰|香港-中转 01"},
        {"name": "Tokyo-IEPL-02"},
    ]
    jp = filter_region_nodes(proxies, "JP")
    assert jp == ["🇯🇵|日本-中转 01", "Tokyo-IEPL-02"]


def test_anti_flapping_thresholds():
    cfg = SpeedTestConfig(min_improve_ms=80, min_improve_ratio=0.20, cooldown_sec=300)
    now = time.monotonic()
    ok, _ = should_switch_node("JP-1", 150, "JP-2", 120, now - 10, cfg, force=False)
    assert ok is False  # in cooldown

    ok2, _ = should_switch_node("JP-1", 150, "JP-2", 130, now - 400, cfg, force=False)
    assert ok2 is False  # 20ms < 80ms and < 20%

    ok3, _ = should_switch_node("JP-1", 200, "JP-2", 100, now - 400, cfg, force=False)
    assert ok3 is True


def test_strict_ip_verification(tmp_path):
    sched = Scheduler(MihomoKernel(Storage(tmp_path)))
    cfg = IpVerifyConfig(strict_mode=True, expected_countries=["JP"], deny_ips=["1.1.1.1"])

    bad_country = sched.verify_ip(IpInfo(ip="8.8.8.8", country_code="US"), cfg, "JP")
    assert bad_country.verified is False

    denied = sched.verify_ip(IpInfo(ip="1.1.1.1", country_code="JP"), cfg, "JP")
    assert denied.verified is False

    good = sched.verify_ip(IpInfo(ip="103.1.2.3", country_code="JP"), cfg, "JP")
    assert good.verified is True


def test_measure_download_mbps_and_status_fields(tmp_path, monkeypatch):
    import time as _t
    from src.models import RuntimeStatus

    st = RuntimeStatus()
    d = st.to_dict()
    assert "up_bps" in d and "down_bps" in d
    assert "fastest_node_name" in d and "fastest_download_mbps" in d

    class _FakeResp:
        status_code = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def iter_bytes(self, chunk_size=32768):
            _t.sleep(0.08)
            yield b"x" * 131072

    class _FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def stream(self, *a, **kw): return _FakeResp()

    monkeypatch.setattr("src.scheduler.httpx.Client", _FakeClient)
    sched = Scheduler(MihomoKernel(Storage(tmp_path)))
    mbps = sched.measure_download_mbps(17891, max_bytes=131072, timeout_sec=2.0)
    assert mbps is not None and mbps > 0


def test_monthly_traffic_and_icon_extractor(tmp_path):
    import sys
    from src.models import RuntimeStatus
    from src.process_scanner import extract_exe_icon_data_uri

    st = Storage(tmp_path)
    t1 = st.add_monthly_traffic(1024, 2048)
    assert t1["up_bytes"] == 1024 and t1["down_bytes"] == 2048
    t2 = st.add_monthly_traffic(512, 512)
    assert t2["up_bytes"] == 1536 and t2["down_bytes"] == 2560

    rs = RuntimeStatus().to_dict()
    for key in ("session_up_bytes", "session_down_bytes", "monthly_up_bytes", "monthly_down_bytes", "app_status_items"):
        assert key in rs

    # Icon extraction on python.exe should succeed or cleanly return string without raising
    uri = extract_exe_icon_data_uri(sys.executable)
    assert isinstance(uri, str)
    if uri:
        assert uri.startswith("data:image/png;base64,")
