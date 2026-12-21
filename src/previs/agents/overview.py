from __future__ import annotations

from pydantic import BaseModel

from previs.agents.continuity import ContinuityAuditReport, inspect_agent_continuity
from previs.agents.replay import AgentReplayReport, build_agent_replay
from previs.agents.state import AgentRunState
from previs.flow_adapters.registry import resolve_persistence_adapter


class AgentRunOverview(BaseModel):
    run_id: str
    project_id: str
    status: str
    step_count: int
    spent_budget_usd: float
    animatic_ready: bool
    continuity: ContinuityAuditReport
    replay_steps_count: int = 0


async def build_agent_run_overview(run_id: str) -> AgentRunOverview | None:
    store = resolve_persistence_adapter()
    raw = await store.get_record(namespace="agent_runs", record_id=run_id)
    if not isinstance(raw, dict):
        return None
    state = AgentRunState.model_validate(raw)
    continuity = await inspect_agent_continuity(run_id=run_id)
    replay: AgentReplayReport | None = await build_agent_replay(run_id=run_id)
    return AgentRunOverview(
        run_id=state.run_id,
        project_id=state.project_id,
        status=state.status,
        step_count=state.step_count,
        spent_budget_usd=state.spent_budget_usd,
        animatic_ready=state.animatic_ready,
        continuity=continuity,
        replay_steps_count=replay.steps_count if replay else 0,
    )
