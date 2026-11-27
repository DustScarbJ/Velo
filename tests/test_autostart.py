"""Tests for Windows Task Scheduler auto-start helper."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from src.autostart import TASK_NAME, build_task_xml, is_autostart_enabled, set_autostart


def test_build_task_xml_contains_required_elements():
    xml = build_task_xml(r"C:\Program Files\Velo\Velo & Test.exe", "--autostart", r"C:\Program Files\Velo")
    assert "<RunLevel>HighestAvailable</RunLevel>" in xml
    assert "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>" in xml
    assert "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>" in xml
    assert "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in xml
    assert "<LogonTrigger>" in xml
    assert "Velo &amp; Test.exe" in xml
    assert "--autostart" in xml


def test_is_autostart_enabled_true_and_false():
    with patch("src.autostart.subprocess.run", return_value=SimpleNamespace(returncode=0)) as m:
        assert is_autostart_enabled() is True
        assert m.call_args[0][0] == ["schtasks", "/Query", "/TN", TASK_NAME]

    with patch("src.autostart.subprocess.run", return_value=SimpleNamespace(returncode=1)):
        assert is_autostart_enabled() is False


def test_set_autostart_enable_and_disable():
    with patch("src.autostart.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")) as m:
        ok, msg = set_autostart(True)
        assert ok is True
        assert "已开启" in msg
        cmd = m.call_args[0][0]
        assert cmd[:4] == ["schtasks", "/Create", "/TN", TASK_NAME]
        assert "/XML" in cmd

    with (
        patch("src.autostart.is_autostart_enabled", return_value=True),
        patch("src.autostart.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")) as m,
    ):
        ok, msg = set_autostart(False)
        assert ok is True
        assert "已关闭" in msg
        assert m.call_args[0][0] == ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"]
