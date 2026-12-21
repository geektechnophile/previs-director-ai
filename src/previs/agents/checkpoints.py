from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from previs.services.artifact_store import resolve_contained_path, validate_safe_id


def save_checkpoint(run_id: str, stage: str, payload: dict[str, Any]) -> str:
    validate_safe_id(run_id, "run_id")
    validate_safe_id(stage, "stage")
    cp_path = resolve_contained_path(run_id, "checkpoints", f"{stage}.json")
    cp_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "run_id": run_id,
        "stage": stage,
        "saved_at": datetime.now(UTC).isoformat(),
        "payload": payload,
    }
    tmp = cp_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, indent=2), encoding="utf-8")
    tmp.replace(cp_path)
    return str(cp_path)


def load_checkpoint(run_id: str, stage: str) -> dict[str, Any] | None:
    validate_safe_id(run_id, "run_id")
    validate_safe_id(stage, "stage")
    cp_path = resolve_contained_path(run_id, "checkpoints", f"{stage}.json")
    if not cp_path.exists():
        return None
    return json.loads(cp_path.read_text(encoding="utf-8"))
