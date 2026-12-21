from __future__ import annotations

import shutil
from typing import Any

from pydantic import BaseModel, Field

from previs.agents.state import AgentRunState, utc_now_iso
from previs.flow_adapters.registry import resolve_persistence_adapter
from previs.services.artifact_store import resolve_contained_path


class AgentReplayStep(BaseModel):
    step_number: int
    timestamp_utc: str
    phase: str
    decision_status: str
    tool_name: str | None = None
    reason: str = ""
    cost_delta_usd: float = 0.0


ReplayStepEntry = AgentReplayStep


class AgentReplayReport(BaseModel):
    run_id: str
    project_id: str
    final_status: str
    steps_count: int = 0
    spent_budget_usd: float = 0.0
    animatic_ready: bool = False
    replayed_at_utc: str = Field(default_factory=utc_now_iso)
    steps: list[AgentReplayStep] = Field(default_factory=list)


async def build_agent_replay(run_id: str) -> AgentReplayReport | None:
    store = resolve_persistence_adapter()
    raw = await store.get_record(namespace="agent_runs", record_id=run_id)
    if not isinstance(raw, dict):
        return None
    state = AgentRunState.model_validate(raw)
    steps = [
        AgentReplayStep(
            step_number=rec.step_number,
            timestamp_utc=rec.timestamp_utc,
            phase=rec.phase,
            decision_status=rec.decision.status,
            tool_name=rec.decision.action.tool_name if rec.decision.action else None,
            reason=rec.decision.reason,
            cost_delta_usd=rec.cost_delta_usd,
        )
        for rec in state.history
    ]
    return AgentReplayReport(
        run_id=state.run_id,
        project_id=state.project_id,
        final_status=state.status,
        steps_count=len(steps),
        spent_budget_usd=state.spent_budget_usd,
        animatic_ready=state.animatic_ready,
        steps=steps,
    )


async def reset_agent_run(run_id: str) -> dict[str, Any]:
    store = resolve_persistence_adapter()
    await store.delete_record(namespace="agent_runs", record_id=run_id)
    # Clear every scene record in vault:<run_id> (SC_001..SC_N)
    scenes = await store.list_records(namespace=f"vault:{run_id}") or []
    for sc in scenes:
        if isinstance(sc, dict) and sc.get("scene_id"):
            await store.delete_record(namespace=f"vault:{run_id}", record_id=str(sc["scene_id"]))
    await store.delete_record(namespace=f"animatic:{run_id}", record_id=f"animatic_{run_id}")
    await store.delete_record(namespace=f"frame_reviews:{run_id}", record_id="rev_test_1")

    art_dir = resolve_contained_path(run_id)
    if art_dir.exists():
        shutil.rmtree(art_dir, ignore_errors=True)

    return {"run_id": run_id, "reset": True, "cleared_scenes": len(scenes)}
