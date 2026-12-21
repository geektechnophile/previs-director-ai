from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from previs.agents.unified_pipeline import summarize_asset_gates
from previs.services.artifact_store import BASE_DATA_DIR, validate_safe_id


def check_all_gates(run_id: str) -> dict[str, Any]:
    """Returns a unified pass/fail matrix across evidence, dimensional, multi_view, geometry, and physics."""
    validate_safe_id(run_id, "run_id")
    summary = summarize_asset_gates(run_id)
    gates = ["evidence", "dimensional", "multi_view", "geometry", "physics"]
    failed_by_gate: dict[str, int] = {g: 0 for g in gates}
    for f in summary.get("failed_gates", []):
        g = f.get("gate")
        if g in failed_by_gate:
            failed_by_gate[g] += 1
    return {
        "run_id": run_id,
        "present": summary.get("present", False),
        "phase_status": summary.get("phase_status"),
        "total_assets": summary.get("total_assets", 0),
        "approved_count": summary.get("approved_count", 0),
        "failed_counts_by_gate": failed_by_gate,
        "all_gates_green": all(v == 0 for v in failed_by_gate.values()) and summary.get("total_assets", 0) > 0,
    }


def reset_run_artifacts(run_id: str) -> dict[str, Any]:
    """Safely wipes all persisted run artifacts (bible, geometry, cad, audit, state) under BASE_DATA_DIR."""
    validate_safe_id(run_id, "run_id")
    target = (BASE_DATA_DIR / run_id).resolve()
    if not str(target).startswith(str(BASE_DATA_DIR.resolve())):
        raise ValueError(f"Refusing to delete path outside BASE_DATA_DIR: {target}")
    existed = target.exists()
    if existed:
        shutil.rmtree(target)
    return {"run_id": run_id, "deleted": existed, "path": str(target)}
