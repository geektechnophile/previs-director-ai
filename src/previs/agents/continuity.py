from __future__ import annotations

from pydantic import BaseModel, Field

from previs.agents.state import AgentRunState
from previs.flow_adapters.registry import resolve_persistence_adapter


class ContinuityAuditReport(BaseModel):
    run_id: str
    total_scenes: int = 0
    unlocked_scenes: list[str] = Field(default_factory=list)
    rejected_frames_count: int = 0
    healthy: bool = True


async def inspect_agent_continuity(run_id: str) -> ContinuityAuditReport:
    store = resolve_persistence_adapter()
    raw = await store.get_record(namespace="agent_runs", record_id=run_id)
    if not isinstance(raw, dict):
        return ContinuityAuditReport(run_id=run_id, healthy=False)
    state = AgentRunState.model_validate(raw)
    unlocked = list(state.unlocked_continuity_scenes or [])
    return ContinuityAuditReport(
        run_id=run_id,
        total_scenes=max(state.scenes_count, len(unlocked)),
        unlocked_scenes=unlocked,
        rejected_frames_count=len(state.rejected_frames or []),
        healthy=len(unlocked) == 0 and len(state.rejected_frames or []) == 0,
    )
