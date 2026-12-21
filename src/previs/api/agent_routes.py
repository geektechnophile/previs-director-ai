import threading
import os
from pathlib import Path
from fastapi.responses import FileResponse
from typing import Any
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from previs.agents.audit import AgentAuditReport, load_agent_run_audit, record_agent_run_audit
from previs.agents.batch import (
    AgentBatchComparisonReport,
    AgentBatchPruneResult,
    BatchAgentRunReport,
    compare_agent_batch_runs,
    execute_batch_agent_runs,
    prune_agent_batch_runs,
)
from previs.agents.continuity import ContinuityAuditReport, inspect_agent_continuity
from previs.agents.controller import AgentController
from previs.agents.events_stream import AgentEventsQueryReport, query_agent_events
from previs.agents.health import AgentStackHealth, check_agent_health
from previs.agents.llm_planner import model_driven_planner
from previs.agents.metrics import AgentRunMetrics, load_agent_run_metrics
from previs.agents.overview import AgentRunOverview, build_agent_run_overview
from previs.agents.replay import AgentReplayReport, build_agent_replay, reset_agent_run
from previs.agents.state import AgentRunState, AgentStepResult
from previs.flow_adapters.registry import resolve_persistence_adapter

router = APIRouter(prefix="/runs/{run_id}/agent", tags=["agent"])
batch_router = APIRouter(prefix="/agent/batch", tags=["agent-batch"])


class AgentStartRequest(BaseModel):
    project_id: str | None = None
    goal: str | None = None
    screenplay_text: str | None = None
    image_style: str | None = None
    model_name: str | None = None
    default_frame_count: int = Field(default=2, ge=1, le=12)
    max_steps: int = Field(default=8, ge=1, le=200)
    max_budget_usd: float = Field(default=1.0, ge=0.0, le=50.0)


class BatchRunRequest(BaseModel):
    batch_id: str = "batch_default"
    runs: list[dict[str, Any]] = Field(default_factory=list)
    default_max_steps: int = Field(default=8, ge=1, le=200)
    default_max_budget_usd: float = Field(default=1.0, ge=0.0, le=50.0)


class BatchPruneRequest(BaseModel):
    batch_id: str = "batch_default"
    run_ids: list[str] = Field(default_factory=list)


@router.get("/health")
async def get_agent_health(run_id: str) -> dict[str, Any]:
    health: AgentStackHealth = await check_agent_health(run_id=run_id)
    return health.to_dict()


@router.get("/overview", response_model=AgentRunOverview)
async def get_agent_overview(run_id: str) -> AgentRunOverview:
    overview = await build_agent_run_overview(run_id=run_id)
    if overview is None:
        raise HTTPException(status_code=404, detail=f"No agent run found for run_id={run_id}")
    return overview


@router.post("/run", response_model=AgentStepResult)
async def run_agent_loop(run_id: str, req: AgentStartRequest) -> AgentStepResult:
    project_id = (req.project_id or "default_project").strip()
    controller = AgentController(
        run_id=run_id,
        project_id=project_id,
        max_steps=req.max_steps,
        max_budget_usd=req.max_budget_usd,
        planner=model_driven_planner,
    )
    initial_args: dict[str, Any] = {}
    if req.screenplay_text:
        initial_args["screenplay_text"] = req.screenplay_text
        initial_args["default_frame_count"] = req.default_frame_count
        if req.image_style:
            initial_args["image_style"] = req.image_style
        if req.model_name:
            initial_args["model_name"] = req.model_name

    result = await controller.run_loop(goal=req.goal, initial_args=initial_args or None)
    record_agent_run_audit(
        run_id=run_id,
        entry={
            "event": "run_completed",
            "final_status": result.final_status,
            "steps_executed": result.steps_executed,
            "spent_budget_usd": result.spent_budget_usd,
        },
    )
    return result


@router.post("/step", response_model=AgentStepResult)
async def step_agent_once(run_id: str, req: AgentStartRequest) -> AgentStepResult:
    project_id = (req.project_id or "default_project").strip()
    controller = AgentController(
        run_id=run_id,
        project_id=project_id,
        max_steps=1,
        max_budget_usd=req.max_budget_usd,
        planner=model_driven_planner,
    )
    return await controller.run_loop(goal=req.goal)


@router.get("/state", response_model=AgentRunState)
async def get_agent_state(run_id: str) -> AgentRunState:
    store = resolve_persistence_adapter()
    raw = await store.get_record(namespace="agent_runs", record_id=run_id)
    if not isinstance(raw, dict):
        raise HTTPException(status_code=404, detail=f"No agent state found for run_id={run_id}")
    return AgentRunState.model_validate(raw)


@router.get("/audit", response_model=AgentAuditReport)
async def get_agent_audit(run_id: str) -> AgentAuditReport:
    return await load_agent_run_audit(run_id=run_id)


@router.get("/events", response_model=AgentEventsQueryReport)
async def get_agent_events(
    run_id: str,
    topic: str | None = Query(default=None),
    min_step: int | None = Query(default=None, ge=1),
    limit: int = Query(default=200, ge=1, le=1000),
) -> AgentEventsQueryReport:
    report = await query_agent_events(run_id=run_id, topic=topic, min_step=min_step, limit=limit)
    if report is None:
        raise HTTPException(status_code=404, detail=f"No agent telemetry found for run_id={run_id}")
    return report


@router.get("/replay", response_model=AgentReplayReport)
async def get_agent_replay(run_id: str) -> AgentReplayReport:
    report = await build_agent_replay(run_id=run_id)
    if report is None:
        raise HTTPException(status_code=404, detail=f"No agent run found for run_id={run_id}")
    return report


@router.get("/metrics", response_model=AgentRunMetrics)
async def get_agent_metrics(run_id: str) -> AgentRunMetrics:
    metrics = await load_agent_run_metrics(run_id=run_id)
    if metrics is None:
        raise HTTPException(status_code=404, detail=f"No agent run found for run_id={run_id}")
    return metrics


@router.get("/continuity", response_model=ContinuityAuditReport)
async def get_agent_continuity(run_id: str) -> ContinuityAuditReport:
    return await inspect_agent_continuity(run_id=run_id)


@router.delete("/reset")
async def delete_agent_run(run_id: str) -> dict[str, Any]:
    return await reset_agent_run(run_id=run_id)


@batch_router.post("/run", response_model=BatchAgentRunReport)
async def batch_run_agents(req: BatchRunRequest) -> BatchAgentRunReport:
    return await execute_batch_agent_runs(
        batch_id=req.batch_id,
        runs=req.runs,
        default_max_steps=req.default_max_steps,
        default_max_budget_usd=req.default_max_budget_usd,
    )


@batch_router.post("/compare", response_model=AgentBatchComparisonReport)
async def batch_compare(batch_a: BatchAgentRunReport, batch_b: BatchAgentRunReport) -> AgentBatchComparisonReport:
    return await compare_agent_batch_runs(batch_a=batch_a, batch_b=batch_b)


@batch_router.post("/prune", response_model=AgentBatchPruneResult)
async def batch_prune_runs(req: BatchPruneRequest) -> AgentBatchPruneResult:
    return await prune_agent_batch_runs(batch_id=req.batch_id, run_ids=req.run_ids)


@router.get("/artifacts/{filename}")
async def get_agent_artifact(run_id: str, filename: str) -> FileResponse:
    safe_name = Path(filename).name
    base = Path(os.getenv("LOCAL_DATA_DIR") or ".previs_state")
    file_path = base / run_id / safe_name
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail=f"Artifact not found: {safe_name}")
    return FileResponse(path=str(file_path))


class ShotRegenRequest(BaseModel):
    reviewer_note: str = ""
    image_style: str | None = None
    model_name: str | None = None


@router.post("/shots/{shot_id}/regenerate")
def regenerate_shot(run_id: str, shot_id: str, req: ShotRegenRequest):
    """Re-render a single Phase 2 shot with strict Phase 1 image_style and model_name."""
    from pathlib import Path as _Path
    from previs.agents.workers import PromptCompilerWorker, RenderRouterWorker
    from previs.agents.image_styles import DEFAULT_IMAGE_STYLE, LEGACY_ALIASES, apply_image_style

    # Resolve run directory & fallback image_style from Phase 1 Asset Bible
    base_dir = _Path("/tmp/previs_data") / run_id
    style_key = req.image_style
    if not style_key:
        bible_path = base_dir / "asset_bible.json"
        if bible_path.is_file():
            import json as _json
            bible_data = _json.loads(bible_path.read_text(encoding="utf-8"))
            style_key = bible_data.get("image_style")
    style_key = style_key or "sketch_line_drawing"

    resolved_style = LEGACY_ALIASES.get(style_key or "", style_key or DEFAULT_IMAGE_STYLE)
    _, neg_prompt = apply_image_style("", resolved_style)

    compiler = PromptCompilerWorker()
    prompt = compiler.compile(
        heading=shot_id,
        action_text=req.reviewer_note or f"Storyboard frame for {shot_id}",
        scene_id="SC_001",
        shot_id=shot_id,
        image_style=style_key,
    )

    out_dir = base_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{shot_id}_regen.png"

    worker = RenderRouterWorker()
    meta = worker.render(
        out_path=out_path,
        scene_id="SC_001",
        shot_id=shot_id,
        frame_id=f"{shot_id}_regen",
        prompt=prompt,
        revision=2,
        image_style=style_key,
        negative_prompt=neg_prompt,
        model_name=req.model_name,
    )
    return {
        "run_id": run_id,
        "shot_id": shot_id,
        "image_style": style_key,
        "model_name": req.model_name,
        "status": "draft",
        "uri": f"/runs/{run_id}/agent/artifacts/{out_path.name}",
        "generation_metadata": meta,
    }


@router.post("/shots/{shot_id}/approve")
def approve_shot(run_id: str, shot_id: str):
    """Mark a single Phase 2 shot as approved."""
    return {
        "run_id": run_id,
        "shot_id": shot_id,
        "status": "approved",
    }
