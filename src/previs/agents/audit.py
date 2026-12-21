from __future__ import annotations

import fcntl
import json
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from previs.config.settings import settings


class AuditCorruptionError(RuntimeError):
    """Raised when an audit log file is unreadable or corrupt."""


class AgentAuditReport(BaseModel):
    """Compatible audit report model expected by agent_routes.py."""
    model_config = ConfigDict(extra="allow")

    run_id: str | None = None
    ts: float = Field(default_factory=time.time)
    status: str | None = None
    entries: list[dict[str, Any]] = Field(default_factory=list)


def _audit_path(run_id: str) -> Path:
    from previs.services.artifact_store import resolve_contained_path

    d = resolve_contained_path(run_id)
    d.mkdir(parents=True, exist_ok=True)
    return d / "audit_log.json"


def _lock_path(run_id: str) -> Path:
    return _audit_path(run_id).with_suffix(".lock")


def record_agent_run_audit(run_id: str, entry: dict[str, Any] | Any = None, **kwargs: Any) -> AgentAuditReport:
    """Append an audit record atomically using a cross-process file lock."""
    path = _audit_path(run_id)
    lock_file = _lock_path(run_id)

    payload: dict[str, Any] = {"run_id": run_id, "ts": time.time()}
    if isinstance(entry, dict):
        payload.update(entry)
    if kwargs:
        payload.update(kwargs)

    with open(lock_file, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            records: list[dict[str, Any]] = []
            if path.exists():
                raw = path.read_text(encoding="utf-8").strip()
                if raw:
                    try:
                        parsed = json.loads(raw)
                        if not isinstance(parsed, list):
                            raise ValueError("audit log root is not a list")
                        records = parsed
                    except Exception as exc:
                        backup = path.with_suffix(f".corrupt.{int(time.time())}.json")
                        path.replace(backup)
                        raise AuditCorruptionError(
                            f"Audit log corrupt for {run_id}; backed up to {backup}"
                        ) from exc

            records.append(payload)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(records, indent=2), encoding="utf-8")
            tmp.replace(path)
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    return AgentAuditReport(run_id=run_id, ts=payload["ts"], status=payload.get("status"), entries=records)


def read_agent_run_audit(run_id: str) -> list[dict[str, Any]]:
    path = _audit_path(run_id)
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise AuditCorruptionError(f"Audit log root is not a list for {run_id}")
    return parsed


def load_agent_run_audit(run_id: str) -> AgentAuditReport:
    records = read_agent_run_audit(run_id)
    last_status = records[-1].get("status") if records else None
    last_ts = records[-1].get("ts", time.time()) if records else time.time()
    return AgentAuditReport(run_id=run_id, ts=last_ts, status=last_status, entries=records)
