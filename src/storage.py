"""Persistent storage, subscription history snapshots, and secret redaction."""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.models import AppConfig, SubscriptionRecord, SwitchEvent

_SECRET_PATTERNS = [
    (re.compile(r"([?&](?:token|key|secret|auth|password|uuid)=)([^&\s'\"]+)", re.IGNORECASE), r"\1***"),
    (re.compile(r"(Bearer\s+)([A-Za-z0-9._\-]+)", re.IGNORECASE), r"\1***"),
    (re.compile(r'(["\']?(?:password|secret|uuid)["\']?\s*[:=]\s*["\']?)([^"\'\s,}]+)', re.IGNORECASE), r"\1***"),
]


def redact_secrets(text: str) -> str:
    """Mask tokens, passwords, and Bearer secrets in logs or error messages."""
    if not text:
        return text
    result = text
    for pattern, repl in _SECRET_PATTERNS:
        result = pattern.sub(repl, result)
    return result


def get_app_data_dir() -> Path:
    override = os.environ.get("PUREPROXY_DATA_DIR")
    if override:
        base = Path(override)
    else:
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        base = Path(appdata) / "PureProxy"
    base.mkdir(parents=True, exist_ok=True)
    return base


class Storage:
    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = base_dir or get_app_data_dir()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.base_dir / "config.json"
        self.subs_dir = self.base_dir / "subscriptions"
        self.subs_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir = self.base_dir / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.workdir = self.base_dir / "workdir"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.recovery_path = self.base_dir / "recovery_state.json"
        self.traffic_path = self.base_dir / "traffic_stats.json"
        self.log_file = self.logs_dir / "pureproxy.jsonl"
        self.switch_file = self.logs_dir / "switches.jsonl"

    # ---- AppConfig ----
    def load_config(self) -> AppConfig:
        if not self.config_path.exists():
            cfg = AppConfig()
            self.save_config(cfg)
            return cfg
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            return AppConfig.from_dict(data)
        except Exception:
            return AppConfig()

    def save_config(self, cfg: AppConfig) -> None:
        tmp = self.config_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.config_path)

    # ---- Subscriptions & History Rollback ----
    def _sub_dir(self, sub_id: str) -> Path:
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", sub_id)
        d = self.subs_dir / safe
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save_subscription(self, record: SubscriptionRecord, max_history: int = 3) -> None:
        sub_dir = self._sub_dir(record.id)
        current_file = sub_dir / "current.json"
        history_dir = sub_dir / "history"
        history_dir.mkdir(parents=True, exist_ok=True)

        if current_file.exists():
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup = history_dir / f"{ts}.json"
            shutil.copy2(current_file, backup)
            backups = sorted(history_dir.glob("*.json"))
            while len(backups) > max_history:
                backups.pop(0).unlink(missing_ok=True)

        tmp = current_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(record.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(current_file)

    def load_subscription(self, sub_id: str) -> Optional[SubscriptionRecord]:
        if not sub_id:
            return None
        current_file = self._sub_dir(sub_id) / "current.json"
        if not current_file.exists():
            return None
        data = json.loads(current_file.read_text(encoding="utf-8"))
        return SubscriptionRecord.from_dict(data)

    def list_subscriptions(self) -> List[SubscriptionRecord]:
        items: List[SubscriptionRecord] = []
        for d in sorted(self.subs_dir.iterdir()):
            if not d.is_dir():
                continue
            cur = d / "current.json"
            if cur.exists():
                try:
                    data = json.loads(cur.read_text(encoding="utf-8"))
                    items.append(SubscriptionRecord.from_dict(data))
                except Exception:
                    pass
        return items

    def has_subscription_history(self, sub_id: str) -> bool:
        history_dir = self._sub_dir(sub_id) / "history"
        return history_dir.exists() and any(history_dir.glob("*.json"))

    def rollback_subscription(self, sub_id: str) -> Optional[SubscriptionRecord]:
        sub_dir = self._sub_dir(sub_id)
        history_dir = sub_dir / "history"
        if not history_dir.exists():
            return None
        backups = sorted(history_dir.glob("*.json"))
        if not backups:
            return None
        latest = backups.pop()
        data = json.loads(latest.read_text(encoding="utf-8"))
        current_file = sub_dir / "current.json"
        tmp = current_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(current_file)
        latest.unlink(missing_ok=True)
        return SubscriptionRecord.from_dict(data)

    # ---- Recovery State ----
    def load_recovery_state(self) -> Optional[Dict[str, Any]]:
        if not self.recovery_path.exists():
            return None
        try:
            return json.loads(self.recovery_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def save_recovery_state(self, state: Dict[str, Any]) -> None:
        tmp = self.recovery_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.recovery_path)

    def clear_recovery_state(self) -> None:
        self.recovery_path.unlink(missing_ok=True)

    # ---- Monthly Traffic Stats ----
    def load_monthly_traffic(self) -> Dict[str, int]:
        month = datetime.now().strftime("%Y-%m")
        if self.traffic_path.exists():
            try:
                data = json.loads(self.traffic_path.read_text(encoding="utf-8"))
                if data.get("month") == month:
                    return {
                        "up_bytes": int(data.get("up_bytes", 0)),
                        "down_bytes": int(data.get("down_bytes", 0)),
                    }
            except Exception:
                pass
        return {"up_bytes": 0, "down_bytes": 0}

    def add_monthly_traffic(self, up_delta: int, down_delta: int) -> Dict[str, int]:
        month = datetime.now().strftime("%Y-%m")
        cur = self.load_monthly_traffic()
        cur["up_bytes"] += max(0, int(up_delta))
        cur["down_bytes"] += max(0, int(down_delta))
        payload = {"month": month, **cur}
        tmp = self.traffic_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.traffic_path)
        return cur

    # ---- Logging ----
    def append_log(self, level: str, component: str, message: str) -> None:
        entry = {
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "level": level.upper(),
            "component": component,
            "msg": redact_secrets(message),
        }
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._trim_jsonl(self.log_file, max_lines=1000)

    def read_logs(self, limit: int = 120) -> List[Dict[str, Any]]:
        if not self.log_file.exists():
            return []
        lines = self.log_file.read_text(encoding="utf-8").splitlines()
        out: List[Dict[str, Any]] = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
        return list(reversed(out))

    def append_switch_event(self, event: SwitchEvent) -> None:
        with open(self.switch_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
        self._trim_jsonl(self.switch_file, max_lines=300)

    def read_switch_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        if not self.switch_file.exists():
            return []
        lines = self.switch_file.read_text(encoding="utf-8").splitlines()
        out: List[Dict[str, Any]] = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
        return list(reversed(out))

    @staticmethod
    def _trim_jsonl(path: Path, max_lines: int) -> None:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            if len(lines) > max_lines:
                path.write_text("\n".join(lines[-max_lines:]) + "\n", encoding="utf-8")
        except Exception:
            pass
