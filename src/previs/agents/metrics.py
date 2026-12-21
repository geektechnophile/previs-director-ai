from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from previs.agents.state import AgentRunState
from previs.flow_adapters.registry import resolve_persistence_adapter


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentRunMetrics(BaseModel):
    run_id: str
    project_id: str
    status: str
    steps_executed: int
    max_steps: int
    spent_budget_usd: float
    max_budget_usd: float
    remaining_budget_usd: float
    budget_utilization_pct: float
    animatic_ready: bool
    frame_regenerations_count: int = 0
    continuity_locks_count: int = 0
    tool_calls_by_name: dict[str, int] = Field(default_factory=dict)
    steps_by_quality_tier: dict[str, int] = Field(default_factory=dict)
    computed_at_utc: str = Field(default_factory=_utc_now_iso)


def compute_agent_metrics_from_state(state: AgentRunState) -> AgentRunMetrics:
    """Compute tool counts, quality tier usage, regeneration count, and budget metrics."""
    tool_counts: dict[str, int] = {}
    tier_counts: dict[str, int] = {}
    regen_count = 0
    lock_count = 0

    for rec in state.history:
        tool_name = rec.decision.action.tool_name if rec.decision.action else None
        if tool_name:
            tool_counts[tool_name] = tool_counts.get(tool_name, 0) + 1
            if tool_name == "generate_or_regen_frame":
                regen_count += 1
            elif tool_name == "lock_scene_continuity":
                lock_count += 1

        obs_candidate = getattr(rec, "observation_summary", None)
        if not isinstance(obs_candidate, dict):
            obs_candidate = getattr(rec, "observation", None)
        obs: dict[str, Any] = obs_candidate if isinstance(obs_candidate, dict) else {}
        policy_raw = obs.get("policy")
        policy: dict[str, Any] = policy_raw if isinstance(policy_raw, dict) else {}
        tier = str(policy.get("quality_tier") or "none")
        tier_counts[tier] = tier_counts.get(tier, 0) + 1

    spent = float(state.spent_budget_usd or 0.0)
    cap = float(state.max_budget_usd or 0.0)
    remaining = round(max(0.0, cap - spent), 6)
    utilization_pct = round((spent / cap) * 100.0, 2) if cap > 0 else 0.0

    return AgentRunMetrics(
        run_id=state.run_id,
        project_id=state.project_id,
        status=state.status,
        steps_executed=state.step_count,
        max_steps=state.max_steps,
        spent_budget_usd=round(spent, 6),
        max_budget_usd=round(cap, 6),
        remaining_budget_usd=remaining,
        budget_utilization_pct=utilization_pct,
        animatic_ready=bool(state.animatic_ready),
        frame_regenerations_count=regen_count,
        continuity_locks_count=lock_count,
        tool_calls_by_name=tool_counts,
        steps_by_quality_tier=tier_counts,
        computed_at_utc=_utc_now_iso(),
    )


async def load_agent_run_metrics(run_id: str) -> AgentRunMetrics | None:
    """Load persisted AgentRunState and compute run metrics."""
    store = resolve_persistence_adapter()
    raw = await store.get_record(namespace="agent_runs", record_id=run_id)
    if not isinstance(raw, dict):
        return None
    state = AgentRunState.model_validate(raw)
    return compute_agent_metrics_from_state(state)