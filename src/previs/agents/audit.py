from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from previs.services.artifact_store import (
    atomic_write_text,
    resolve_contained_path,
    validate_safe_id,
)


class AgentAuditReport(BaseModel):
    run_id: str
    status: str = "recorded"
    entries: list[dict[str, Any]] = Field(default_factory=list)
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


def persist_audit_entry(run_id: str, entry: dict[str, Any]) -> None:
    validate_safe_id(run_id, "run_id")
    path = resolve_contained_path(run_id, "audit_log.json")
    existing: list[dict[str, Any]] = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = []
    entry.setdefault("timestamp_utc", datetime.now(UTC).isoformat())
    existing.append(entry)
    atomic_write_text(path, json.dumps(existing, indent=2))


def load_audit_log(run_id: str) -> list[dict[str, Any]]:
    validate_safe_id(run_id, "run_id")
    path = resolve_contained_path(run_id, "audit_log.json")
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def record_agent_run_audit(
    run_id: str, entry: dict[str, Any] | None = None, **kwargs: Any
) -> AgentAuditReport:
    payload: dict[str, Any] = dict(entry or {})
    payload.update(kwargs)
    persist_audit_entry(run_id, payload)
    return load_agent_run_audit(run_id)


def load_agent_run_audit(run_id: str) -> AgentAuditReport:
    entries = load_audit_log(run_id)
    return AgentAuditReport(run_id=run_id, status="loaded" if entries else "empty", entries=entries)


def compare_agent_runs(run_id_a: str, run_id_b: str) -> dict[str, Any]:
    """Loads both runs' persisted state/audit logs and computes real deltas."""
    validate_safe_id(run_id_a, "run_id_a")
    validate_safe_id(run_id_b, "run_id_b")

    def _load_summary(rid: str) -> dict[str, Any]:
        entries = load_audit_log(rid)
        state_path = resolve_contained_path(rid, "agent_state.json")
        state: dict[str, Any] = {}
        if state_path.exists():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                state = {}
        return {
            "run_id": rid,
            "status": state.get("status", "unknown"),
            "step_count": int(state.get("step_count", 0) or 0),
            "spent_budget_usd": float(state.get("spent_budget_usd", 0.0) or 0.0),
            "scenes_count": int(state.get("scenes_count", 0) or 0),
            "frames_count": int(state.get("frames_count", 0) or 0),
            "rejected_count": len(state.get("rejected_frames", []) or []),
            "animatic_ready": bool(state.get("animatic_ready", False)),
            "audit_entries_count": len(entries),
        }

    a = _load_summary(run_id_a)
    b = _load_summary(run_id_b)
    return {
        "status": "compared",
        "run_a": a,
        "run_b": b,
        "deltas": {
            "step_count_delta": b["step_count"] - a["step_count"],
            "spent_budget_usd_delta": round(b["spent_budget_usd"] - a["spent_budget_usd"], 6),
            "scenes_count_delta": b["scenes_count"] - a["scenes_count"],
            "frames_count_delta": b["frames_count"] - a["frames_count"],
            "rejected_count_delta": b["rejected_count"] - a["rejected_count"],
            "status_changed": a["status"] != b["status"],
        },
    }
