from typing import Any

from pydantic import BaseModel, Field

from previs.agents.state import AgentRunState, utc_now_iso
from previs.flow_adapters.registry import resolve_persistence_adapter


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
    """Reset a run: agent state, scenes, reviews, animatic and on-disk artefacts."""

    from previs.agents.run_control import reset_run_artifacts

    store = resolve_persistence_adapter()
    await store.delete_record(namespace="agent_runs", record_id=run_id)
    scenes = await store.list_records_with_ids(namespace=f"vault:{run_id}")
    for record_id, _doc in scenes:
        await store.delete_record(namespace=f"vault:{run_id}", record_id=record_id)
    await store.delete_record(namespace=f"animatic:{run_id}", record_id=f"animatic_{run_id}")
    reviews = await store.list_records_with_ids(namespace=f"frame_reviews:{run_id}")
    for record_id, _rec in reviews:
        await store.delete_record(namespace=f"frame_reviews:{run_id}", record_id=record_id)
    disk = reset_run_artifacts(run_id)
    return {
        "run_id": run_id,
        "reset": True,
        "cleared_scenes": len(scenes),
        "cleared_reviews": len(reviews),
        "disk": disk,
    }
