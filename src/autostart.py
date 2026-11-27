"""Windows Task Scheduler auto-start helper for Velo (supports UAC elevated launch)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Tuple
from xml.sax.saxutils import escape

TASK_NAME = "VeloAutoStart"


def get_launch_command() -> Tuple[str, str, str]:
    """Return (executable, arguments, working_dir) for the current runtime."""
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        return str(exe_path), "--autostart", str(exe_path.parent)

    root = Path(__file__).resolve().parent.parent
    py_exe = Path(sys.executable)
    pythonw = py_exe.with_name("pythonw.exe")
    exe = str(pythonw if pythonw.exists() else py_exe)
    run_py = root / "run.py"
    return exe, f'"{run_py}" --autostart', str(root)


def build_task_xml(exe_path: str, arguments: str, working_dir: str) -> str:
    """Build a Task Scheduler XML definition with HighestAvailable run level."""
    cmd_xml = escape(exe_path)
    args_xml = escape(arguments)
    dir_xml = escape(working_dir)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Velo Auto-Start with Administrator privileges</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{cmd_xml}</Command>
      <Arguments>{args_xml}</Arguments>
      <WorkingDirectory>{dir_xml}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _creation_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_autostart_enabled() -> bool:
    """Return True if the VeloAutoStart scheduled task exists."""
    try:
        res = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=_creation_flags(),
        )
        return res.returncode == 0
    except Exception:
        return False


def set_autostart(enabled: bool) -> Tuple[bool, str]:
    """Create or delete the VeloAutoStart scheduled task."""
    if not enabled:
        if not is_autostart_enabled():
            return True, "开机自启已关闭"
        try:
            res = subprocess.run(
                ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                creationflags=_creation_flags(),
            )
            if res.returncode == 0:
                return True, "开机自启已关闭"
            err = (res.stderr or res.stdout or "").strip()
            return False, f"关闭开机自启失败: {err or res.returncode}"
        except Exception as e:
            return False, f"关闭开机自启失败: {e}"

    exe_path, arguments, working_dir = get_launch_command()
    xml_content = build_task_xml(exe_path, arguments, working_dir)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".xml", encoding="utf-16", delete=False
        ) as f:
            f.write(xml_content)
            tmp_path = f.name

        res = subprocess.run(
            ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", tmp_path, "/F"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=_creation_flags(),
        )
        if res.returncode == 0:
            return True, "开机自启已开启（管理员权限）"
        err = (res.stderr or res.stdout or "").strip()
        return False, f"开启开机自启失败: {err or res.returncode}"
    except Exception as e:
        return False, f"开启开机自启失败: {e}"
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
