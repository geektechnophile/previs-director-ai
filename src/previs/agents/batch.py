from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from previs.agents.audit import compare_agent_runs as _compare_persisted_runs
from previs.agents.batch_summary import classify_batch_outcomes
from previs.agents.controller import AgentController
from previs.agents.planner import default_dynamic_planner
from previs.agents.replay import reset_agent_run
from previs.agents.state import utc_now_iso


class BatchRunItemResult(BaseModel):
    run_id: str
    project_id: str
    status: str
    steps_executed: int = 0
    spent_budget_usd: float = 0.0
    animatic_ready: bool = False
    error: str | None = None


class BatchAgentRunReport(BaseModel):
    batch_id: str
    total_runs: int = 0
    completed_runs: int = 0
    failed_runs: int = 0
    outcome_counts: dict[str, int] = Field(default_factory=dict)
    total_spent_budget_usd: float = 0.0
    executed_at_utc: str = Field(default_factory=utc_now_iso)
    results: list[BatchRunItemResult] = Field(default_factory=list)


async def execute_batch_agent_runs(
    batch_id: str,
    runs: list[dict[str, Any]],
    default_max_steps: int = 8,
    default_max_budget_usd: float = 1.0,
) -> BatchAgentRunReport:
    results: list[BatchRunItemResult] = []
    total_cost = 0.0

    for item in runs:
        run_id = str(item.get("run_id") or "")
        project_id = str(item.get("project_id") or "default_project")
        max_steps = int(item.get("max_steps") or default_max_steps)
        max_budget = float(item.get("max_budget_usd") or default_max_budget_usd)
        try:
            ctrl = AgentController(
                run_id=run_id,
                project_id=project_id,
                max_steps=max_steps,
                max_budget_usd=max_budget,
                planner=default_dynamic_planner,
            )
            step_res = await ctrl.run_loop(
                goal=item.get("goal"),
                initial_args={
                    k: v
                    for k, v in item.items()
                    if k in {"screenplay_text", "default_frame_count"} and v is not None
                },
            )
            total_cost += step_res.spent_budget_usd
            results.append(
                BatchRunItemResult(
                    run_id=run_id,
                    project_id=project_id,
                    status=step_res.final_status,
                    steps_executed=step_res.steps_executed,
                    spent_budget_usd=step_res.spent_budget_usd,
                    animatic_ready=step_res.animatic_ready,
                )
            )
        except Exception as exc:
            results.append(
                BatchRunItemResult(
                    run_id=run_id,
                    project_id=project_id,
                    status="failed",
                    error=str(exc),
                )
            )

    # Only runs that finished with status "completed" count as completed;
    # escalated / budget-exhausted runs are reported in outcome_counts
    # instead of being silently lumped in (see batch_summary).
    outcomes = classify_batch_outcomes(
        [{"run_id": r.run_id, "status": r.status, "final_status": r.status} for r in results]
    )
    completed = int(outcomes["counts"]["completed"])
    return BatchAgentRunReport(
        batch_id=batch_id,
        total_runs=len(runs),
        completed_runs=completed,
        failed_runs=len(results) - completed,
        outcome_counts={k: int(v) for k, v in outcomes["counts"].items()},
        total_spent_budget_usd=round(total_cost, 6),
        results=results,
    )


class AgentBatchComparisonReport(BaseModel):
    batch_a_id: str = ""
    batch_b_id: str = ""
    completed_delta: int = 0
    budget_delta_usd: float = 0.0
    compared_at_utc: str = Field(default_factory=utc_now_iso)


async def compare_agent_batch_runs(
    batch_a: BatchAgentRunReport,
    batch_b: BatchAgentRunReport,
) -> AgentBatchComparisonReport:
    return AgentBatchComparisonReport(
        batch_a_id=batch_a.batch_id,
        batch_b_id=batch_b.batch_id,
        completed_delta=batch_b.completed_runs - batch_a.completed_runs,
        budget_delta_usd=round(batch_b.total_spent_budget_usd - batch_a.total_spent_budget_usd, 6),
    )


class AgentBatchPruneResult(BaseModel):
    batch_id: str = ""
    pruned_count: int = 0
    pruned_run_ids: list[str] = Field(default_factory=list)
    pruned_at_utc: str = Field(default_factory=utc_now_iso)


async def prune_agent_batch_runs(batch_id: str, run_ids: list[str]) -> AgentBatchPruneResult:
    pruned: list[str] = []
    for rid in run_ids:
        await reset_agent_run(rid)
        pruned.append(rid)
    return AgentBatchPruneResult(
        batch_id=batch_id,
        pruned_count=len(pruned),
        pruned_run_ids=pruned,
    )


async def compare_agent_runs(run_a_id: str, run_b_id: str) -> dict[str, Any]:
    """Compare two persisted runs; delegates to the real implementation in audit."""
    return _compare_persisted_runs(run_a_id, run_b_id)
