from __future__ import annotations

import shutil
from typing import Any

from previs.agents.asset_bible import load_bible
from previs.agents.validation.gates import gate_engine
from previs.config.runtime_paths import get_runtime_paths
from previs.services.artifact_store import validate_safe_id

GATES = ["evidence", "dimensional", "multi_view", "geometry", "material", "domain", "physics", "export"]


def check_all_gates(run_id: str) -> dict[str, Any]:
    """Return a unified approval-gate matrix for a run.

    Evaluates every asset through the single GateEngine at approval stage
    (without mutating stored reports) and honours bible waivers.
    """

    validate_safe_id(run_id, "run_id")
    bible = load_bible(run_id)
    if not bible:
        return {
            "run_id": run_id,
            "present": False,
            "phase_status": None,
            "total_assets": 0,
            "approved_count": 0,
            "failed_counts_by_gate": {g: 0 for g in GATES},
            "all_gates_green": False,
        }
    failed_by_gate: dict[str, int] = {g: 0 for g in GATES}
    approval_failed: list[dict[str, Any]] = []
    for asset in bible.assets:
        reports = gate_engine.evaluate(asset, stage="approval", run_id=run_id, waivers=bible.waivers, replace=False)
        for report in reports:
            if not report.passed and not report.waived:
                if report.gate in failed_by_gate:
                    failed_by_gate[report.gate] += 1
                approval_failed.append(
                    {"asset_id": asset.identity.asset_id, "gate": report.gate, "defects": report.defects}
                )
    return {
        "run_id": run_id,
        "present": True,
        "phase_status": bible.phase_status,
        "total_assets": len(bible.assets),
        "approved_count": sum(1 for a in bible.assets if a.status == "approved"),
        "failed_counts_by_gate": failed_by_gate,
        "approval_failed_gates": approval_failed,
        "approval_all_passed": not approval_failed,
        "all_gates_green": not approval_failed and len(bible.assets) > 0,
    }


def reset_run_artifacts(run_id: str) -> dict[str, Any]:
    """Safely wipe persisted run artefacts under the configured data root."""
    try:
        from previs.api.pause_state import clear_control_flags

        clear_control_flags(run_id)
    except Exception:
        pass

    validate_safe_id(run_id, "run_id")
    base = get_runtime_paths().root.resolve()
    target = (base / run_id).resolve()
    if base not in target.parents and target != base:
        raise ValueError(f"Refusing to delete path outside data root: {target}")
    existed = target.exists()
    if existed:
        shutil.rmtree(target)
    return {"run_id": run_id, "deleted": existed, "path": str(target)}
