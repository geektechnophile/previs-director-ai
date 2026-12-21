from typing import Any

from pydantic import BaseModel, Field

from previs.agents.controller import AgentController
from previs.agents.planner import default_dynamic_planner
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
    total_spent_budget_usd: float = 0.0
    executed_at_utc: str = Field(default_factory=utc_now_iso)
    results: list[BatchRunItemResult] = Field(default_factory=list)


async def execute_batch_agent_runs(
    batch_id: str,
    runs: list[dict[str, Any]],
    default_max_steps: int = 8,
    default_max_budget_usd: float = 1.0,
    max_concurrency: int | None = None,
) -> BatchAgentRunReport:
    """Run a batch of agent runs with bounded parallelism.

    Concurrency is capped by ``settings.max_batch_concurrency`` (or the
    explicit ``max_concurrency`` argument); result order matches input order.
    """

    import asyncio

    from previs.config.settings import settings

    limit = max(1, int(max_concurrency or settings.max_batch_concurrency or 1))
    semaphore = asyncio.Semaphore(limit)

    async def _run_one(item: dict[str, Any]) -> BatchRunItemResult:
        run_id = str(item.get("run_id") or "")
        project_id = str(item.get("project_id") or "default_project")
        max_steps = int(item.get("max_steps") or default_max_steps)
        max_budget = float(item.get("max_budget_usd") or default_max_budget_usd)
        async with semaphore:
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
                        if k in {"screenplay_text", "default_frame_count", "image_style"} and v is not None
                    },
                )
                return BatchRunItemResult(
                    run_id=run_id,
                    project_id=project_id,
                    status=step_res.final_status,
                    steps_executed=step_res.steps_executed,
                    spent_budget_usd=step_res.spent_budget_usd,
                    animatic_ready=step_res.animatic_ready,
                )
            except Exception as exc:
                return BatchRunItemResult(
                    run_id=run_id,
                    project_id=project_id,
                    status="failed",
                    error=str(exc),
                )

    results = list(await asyncio.gather(*(_run_one(item) for item in runs)))
    completed = sum(1 for r in results if r.status in {"completed", "escalated", "budget_exhausted", "max_steps_reached"})
    failed = len(results) - completed
    total_cost = sum(r.spent_budget_usd for r in results)
    return BatchAgentRunReport(
        batch_id=batch_id,
        total_runs=len(runs),
        completed_runs=completed,
        failed_runs=failed,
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
    from previs.agents.replay import reset_agent_run

    pruned: list[str] = []
    for rid in run_ids:
        await reset_agent_run(rid)
        pruned.append(rid)
    return AgentBatchPruneResult(
        batch_id=batch_id,
        pruned_count=len(pruned),
        pruned_run_ids=pruned,
    )


async def compare_agent_runs(run_a_id: str, run_b_id: str) -> dict[str, str]:
    return {"run_a_id": run_a_id, "run_b_id": run_b_id, "status": "compared"}
