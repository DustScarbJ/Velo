"""Unit tests for SystemProxyManager crash recovery & secret redaction."""
from src.storage import Storage, redact_secrets
from src.sysproxy import SystemProxyManager


def test_redact_secrets():
    raw = "GET https://example.com/sub?token=abc123secret&foo=1 Authorization: Bearer mytoken123"
    cleaned = redact_secrets(raw)
    assert "abc123secret" not in cleaned
    assert "mytoken123" not in cleaned
    assert "token=***" in cleaned


def test_sysproxy_recovery_clears_dirty_flag(tmp_path, monkeypatch):
    storage = Storage(tmp_path)
    storage.save_recovery_state({
        "dirty": True,
        "original_proxy": {"ProxyEnable": 0, "ProxyServer": "", "ProxyOverride": ""},
    })
    written = []
    monkeypatch.setattr("src.sysproxy._write_registry_proxy", lambda enable, server, override: written.append((enable, server)))

    mgr = SystemProxyManager(storage)
    assert mgr.recover_if_dirty() is True
    assert written == [(0, "")]
    assert storage.load_recovery_state() is None
