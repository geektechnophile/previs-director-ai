from datetime import UTC
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from previs.agents.audit import (
    AgentAuditReport,
    load_agent_run_audit,
    record_agent_run_audit,
)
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
from previs.agents.planner import default_dynamic_planner
from previs.agents.replay import AgentReplayReport, build_agent_replay, reset_agent_run
from previs.agents.state import AgentRunState, AgentStepResult
from previs.config.settings import settings as _settings
from previs.flow_adapters.registry import resolve_persistence_adapter
from previs.services.artifact_store import validate_safe_id

router = APIRouter(prefix="/runs/{run_id}/agent", tags=["agent"])
batch_router = APIRouter(prefix="/agent/batch", tags=["agent-batch"])


def _planner_for_request():
    """Deterministic planner by default; LLM only when PLANNER_BACKEND=llm."""

    if (_settings.planner_backend or "deterministic").strip().lower() == "llm":
        return model_driven_planner
    return default_dynamic_planner


class AgentStartRequest(BaseModel):
    project_id: str | None = None
    goal: str | None = None
    screenplay_text: str | None = None
    image_style: str | None = None
    model_name: str | None = None
    image_backend: str | None = None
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
    health: AgentStackHealth = check_agent_health(run_id=run_id)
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
        planner=_planner_for_request(),
    )
    initial_args: dict[str, Any] = {}
    if req.screenplay_text:
        initial_args["screenplay_text"] = req.screenplay_text
        initial_args["default_frame_count"] = req.default_frame_count
        if req.image_style:
            initial_args["image_style"] = req.image_style
        if req.model_name:
            initial_args["model_name"] = req.model_name
    if req.image_backend:
        initial_args["image_backend"] = req.image_backend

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


@router.post("/cancel")
async def cancel_agent_run(run_id: str) -> dict[str, Any]:
    """Cooperative stop: the controller loop checks this flag between steps
    and finishes as status 'cancelled' (a long in-flight render still
    completes its current step)."""
    from previs.api.pause_state import request_cancel

    request_cancel(run_id)
    return {"run_id": run_id, "cancel_requested": True, "status": "cancelling"}


@router.post("/step", response_model=AgentStepResult)
async def step_agent_once(run_id: str, req: AgentStartRequest) -> AgentStepResult:
    """Execute exactly one planner decision and persist it."""
    project_id = (req.project_id or "default_project").strip()
    controller = AgentController(
        run_id=run_id,
        project_id=project_id,
        max_steps=max(req.max_steps, 1),
        max_budget_usd=req.max_budget_usd,
        planner=_planner_for_request(),
    )
    initial_args: dict[str, Any] = {}
    if req.screenplay_text:
        initial_args["screenplay_text"] = req.screenplay_text
        initial_args["default_frame_count"] = req.default_frame_count
        if req.image_style:
            initial_args["image_style"] = req.image_style
        if req.model_name:
            initial_args["model_name"] = req.model_name
    if req.image_backend:
        initial_args["image_backend"] = req.image_backend
    result = await controller.run_step(goal=req.goal, initial_args=initial_args or None)
    record_agent_run_audit(
        run_id=run_id,
        entry={
            "event": "step_completed",
            "final_status": result.final_status,
            "steps_executed": result.steps_executed,
            "spent_budget_usd": result.spent_budget_usd,
        },
    )
    return result


@router.get("/jobs")
async def list_run_jobs(run_id: str) -> dict[str, Any]:
    """Persisted job records for this run (survive process restarts)."""

    from previs.services.job_queue import job_queue

    jobs = job_queue.list_for_run(run_id)
    return {"run_id": run_id, "jobs": [j.model_dump() for j in jobs], "persistent": job_queue.persistent}


@router.get("/jobs/{job_id}")
async def get_run_job(run_id: str, job_id: str) -> dict[str, Any]:
    from previs.services.job_queue import job_queue

    job = job_queue.get(job_id)
    if job is None or job.run_id != run_id:
        raise HTTPException(status_code=404, detail="Job not found for this run")
    return job.model_dump()


@router.post("/jobs/{job_id}/cancel")
async def cancel_run_job(run_id: str, job_id: str) -> dict[str, Any]:
    from previs.services.job_queue import job_queue

    job = job_queue.get(job_id)
    if job is None or job.run_id != run_id:
        raise HTTPException(status_code=404, detail="Job not found for this run")
    cancelled = job_queue.cancel(job_id)
    return {"job_id": job_id, "cancel_requested": cancelled, "status": job.status}


@router.get("/state", response_model=AgentRunState)
async def get_agent_state(run_id: str) -> AgentRunState:
    store = resolve_persistence_adapter()
    raw = await store.get_record(namespace="agent_runs", record_id=run_id)
    if not isinstance(raw, dict):
        raise HTTPException(status_code=404, detail=f"No agent state found for run_id={run_id}")
    return AgentRunState.model_validate(raw)


@router.get("/audit", response_model=AgentAuditReport)
async def get_agent_audit(run_id: str) -> AgentAuditReport:
    return load_agent_run_audit(run_id=run_id)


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


@router.get("/artifacts/{filepath:path}")
async def get_agent_artifact(run_id: str, filepath: str) -> FileResponse:
    from previs.services.artifact_store import resolve_contained_path

    try:
        validate_safe_id(run_id, "run_id")
        run_dir = resolve_contained_path(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # Serve contained paths first, then fall back to a basename search in the
    # known artifact subdirectories for legacy flat URLs.
    candidates = []
    try:
        candidates.append(resolve_contained_path(run_id, *filepath.split("/")))
    except ValueError:
        pass
    name = Path(filepath).name
    for sub in ("frames", "assets", "exports", ""):
        candidates.append(run_dir / sub / name if sub else run_dir / name)
    for cand in candidates:
        resolved = cand.resolve()
        if run_dir in resolved.parents and resolved.is_file():
            return FileResponse(path=str(resolved))
    raise HTTPException(status_code=404, detail=f"Artifact not found: {filepath}")


@router.get("/exports/{filename}")
async def get_agent_export(run_id: str, filename: str) -> FileResponse:
    from previs.services.artifact_store import resolve_contained_path

    try:
        validate_safe_id(run_id, "run_id")
        path = resolve_contained_path(run_id, "exports", filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Export not found: {filename}")
    media = "video/mp4" if filename.endswith(".mp4") else "application/zip" if filename.endswith(".zip") else "application/json"
    return FileResponse(path=str(path), media_type=media, filename=filename)


async def _find_frame_by_shot(run_id: str, shot_id: str):
    """Locate (scene_id, scene_doc, frame_record) for a shot_id, or Nones."""

    store = resolve_persistence_adapter()
    scenes = await store.list_records(namespace=f"vault:{run_id}")
    for doc in scenes or []:
        if not isinstance(doc, dict):
            continue
        for frame in doc.get("frames") or []:
            if str(frame.get("shot_id") or "") == shot_id:
                return str(doc.get("scene_id") or ""), doc, frame
    return None, None, None


async def _save_frame(run_id: str, scene_id: str, scene_doc: dict, frame: dict) -> None:
    frames = list(scene_doc.get("frames") or [])
    for idx, existing in enumerate(frames):
        if str(existing.get("shot_id") or "") == str(frame.get("shot_id") or "") and str(existing.get("frame_id") or "") == str(frame.get("frame_id") or ""):
            frames[idx] = frame
            break
    else:
        frames.append(frame)
    scene_doc["frames"] = frames
    store = resolve_persistence_adapter()
    await store.upsert_record(namespace=f"vault:{run_id}", record_id=scene_id, data=scene_doc)


class ShotRegenRequest(BaseModel):
    reviewer_note: str = ""
    image_style: str | None = None
    model_name: str | None = None
    image_backend: str | None = None


class ShotReviewRequest(BaseModel):
    decision: str  # "approved" | "rejected"
    note: str = ""


@router.post("/shots/{shot_id}/regenerate")
async def regenerate_shot(run_id: str, shot_id: str, req: ShotRegenRequest):
    """Re-render a persisted shot as a new revision (persisted, not SC_001-hardcoded)."""
    from previs.agents.controller import DynamicToolExecutor
    from previs.agents.state import AgentRunState

    scene_id, scene_doc, frame = await _find_frame_by_shot(run_id, shot_id)
    if frame is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found for run {run_id}; run the agent loop first")
    store = resolve_persistence_adapter()
    raw_state = await store.get_record(namespace="agent_runs", record_id=run_id)
    state = AgentRunState.model_validate(raw_state) if isinstance(raw_state, dict) else AgentRunState(run_id=run_id, project_id=str(frame.get("project_id") or "default_project"))
    executor = DynamicToolExecutor(run_id=run_id, project_id=state.project_id, image_backend=req.image_backend, model_name=req.model_name)
    args: dict[str, Any] = {
        "scene_id": scene_id,
        "shot_id": shot_id,
        "frame_id": str(frame.get("frame_id") or f"{shot_id}_FRM"),
        "prompt": str(frame.get("prompt") or req.reviewer_note or f"Storyboard frame for {shot_id}"),
        "constraint_note": req.reviewer_note,
    }
    if req.image_style:
        args["image_style"] = req.image_style
    if req.model_name:
        args["model_name"] = req.model_name
    result = await executor.execute("generate_or_regen_frame", args, state)
    return {
        "run_id": run_id,
        "shot_id": shot_id,
        "scene_id": scene_id,
        "frame_id": result.get("frame_id"),
        "revision": result.get("revision"),
        "status": result.get("status"),
        "image_url": result.get("image_url"),
        "critic": result.get("critic"),
        "defect_reason": result.get("defect_reason"),
    }


@router.post("/shots/{shot_id}/approve")
async def approve_shot(run_id: str, shot_id: str):
    """Persist a human approval for a shot's current frame revision."""
    from datetime import datetime

    scene_id, scene_doc, frame = await _find_frame_by_shot(run_id, shot_id)
    if frame is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found for run {run_id}")
    frame["status"] = "approved"
    frame["human_review"] = {
        "decision": "approved",
        "note": "",
        "reviewed_at": datetime.now(UTC).isoformat(),
    }
    await _save_frame(run_id, scene_id, scene_doc, frame)
    store = resolve_persistence_adapter()
    await store.upsert_record(
        namespace=f"frame_reviews:{run_id}",
        record_id=str(frame.get("frame_id") or shot_id),
        data={
            "frame_id": frame.get("frame_id"),
            "shot_id": shot_id,
            "scene_id": scene_id,
            "decision": "approved",
            "note": "",
        },
    )
    return {"run_id": run_id, "shot_id": shot_id, "scene_id": scene_id, "frame_id": frame.get("frame_id"), "status": "approved", "revision": frame.get("revision")}


@router.post("/shots/{shot_id}/review")
async def review_shot(run_id: str, shot_id: str, req: ShotReviewRequest):
    """Persist a human approve/reject decision for a shot."""
    from datetime import datetime

    decision = req.decision.strip().lower()
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="decision must be 'approved' or 'rejected'")
    scene_id, scene_doc, frame = await _find_frame_by_shot(run_id, shot_id)
    if frame is None:
        raise HTTPException(status_code=404, detail=f"Shot {shot_id} not found for run {run_id}")
    frame["status"] = decision
    frame["human_review"] = {
        "decision": decision,
        "note": req.note,
        "reviewed_at": datetime.now(UTC).isoformat(),
    }
    await _save_frame(run_id, scene_id, scene_doc, frame)
    store = resolve_persistence_adapter()
    await store.upsert_record(
        namespace=f"frame_reviews:{run_id}",
        record_id=str(frame.get("frame_id") or shot_id),
        data={
            "frame_id": frame.get("frame_id"),
            "shot_id": shot_id,
            "scene_id": scene_id,
            "decision": decision,
            "note": req.note,
            "defect_reason": req.note,
        },
    )
    return {"run_id": run_id, "shot_id": shot_id, "scene_id": scene_id, "frame_id": frame.get("frame_id"), "status": decision, "revision": frame.get("revision")}

