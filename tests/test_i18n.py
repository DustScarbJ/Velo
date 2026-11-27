"""Tests for UI language persistence in AppConfig and AppController."""
from __future__ import annotations

from src.controller import AppController
from src.models import AppConfig
from src.storage import Storage


def test_app_config_language_default_and_roundtrip():
    cfg = AppConfig()
    assert cfg.language == "zh-CN"

    cfg_en = AppConfig.from_dict({"language": "en"})
    assert cfg_en.language == "en"
    assert cfg_en.to_dict()["language"] == "en"


def test_controller_set_language_persists(tmp_path):
    storage = Storage(base_dir=tmp_path)
    ctrl = AppController(storage=storage)
    assert ctrl.cfg.language == "zh-CN"

    res_en = ctrl.set_language("en")
    assert res_en == {"ok": True, "language": "en"}
    assert storage.load_config().language == "en"

    res_zh = ctrl.set_language("zh-CN")
    assert res_zh == {"ok": True, "language": "zh-CN"}
    assert storage.load_config().language == "zh-CN"
