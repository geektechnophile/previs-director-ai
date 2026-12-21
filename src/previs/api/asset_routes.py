from __future__ import annotations

from typing import Any
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from previs.agents.asset_bible import AssetExtractorAgent, load_bible, render_master_sheet, save_bible
from previs.services.artifact_store import resolve_contained_path, validate_safe_id
from previs.services.job_queue import job_queue

router = APIRouter(prefix="/runs/{run_id}/assets", tags=["Phase 1 Universal Asset Bible"])


class ExtractAssetsRequest(BaseModel):
    project_id: str = "proj_live"
    screenplay_text: str
    model_name: str | None = None
    image_style: str = "storyboard"
    generate_sheets: bool = True
    async_job: bool = False


class RegenerateAssetRequest(BaseModel):
    reviewer_note: str | None = None
    image_style: str | None = None


from previs.api.pause_state import is_paused, set_paused, wait_if_paused

@router.post("/extract-and-generate")
def extract_and_generate_assets(run_id: str, req: ExtractAssetsRequest) -> dict[str, Any]:
    try:
        validate_safe_id(run_id, "run_id")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    def _run_sync() -> dict[str, Any]:
        bible = AssetExtractorAgent().extract(
            run_id=run_id,
            project_id=req.project_id,
            screenplay_text=req.screenplay_text,
            image_style=req.image_style,
        )
        if req.generate_sheets:
            for asset in bible.assets:
                wait_if_paused(run_id)
                try:
                    render_master_sheet(run_id=run_id, asset=asset, image_style=req.image_style, model_name=req.model_name)
                except Exception as exc:
                    asset.status = "failed"
                    asset.reviewer_note = f"Render failed: {exc}"
                save_bible(bible)
        return bible.model_dump()

    if req.async_job:
        async def _job_coro(job) -> dict[str, Any]:
            return _run_sync()
        job = job_queue.submit(run_id=run_id, job_type="phase1_extract_and_generate", coro_factory=_job_coro)
        return {"queued": True, "job": job.model_dump()}

    return _run_sync()


@router.get("")
def get_assets(run_id: str) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="No AssetBible found for this run_id")
    return bible.model_dump()


@router.post("/{asset_id}/approve")
def approve_asset(run_id: str, asset_id: str) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    for asset in bible.assets:
        if asset.identity.asset_id == asset_id:
            img = asset.latest_image_artefact()
            if not img or img.is_placeholder or asset.status == "failed":
                raise HTTPException(
                    status_code=409,
                    detail="Approval blocked: asset has no verified non-placeholder image artefact.",
                )
            asset.status = "approved"
            save_bible(bible)
            return {"approved": True, "asset": asset.model_dump(), "phase_status": bible.phase_status}
    raise HTTPException(status_code=404, detail=f"Asset {asset_id} not found")


@router.post("/{asset_id}/regenerate")
def regenerate_asset(run_id: str, asset_id: str, req: RegenerateAssetRequest) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    style = req.image_style or bible.image_style
    for asset in bible.assets:
        if asset.identity.asset_id == asset_id:
            asset.revision += 1
            asset.reviewer_note = req.reviewer_note
            render_master_sheet(run_id=run_id, asset=asset, image_style=style)
            bible.phase_status = "awaiting_asset_approval"
            save_bible(bible)
            return {"regenerated": True, "asset": asset.model_dump(), "phase_status": bible.phase_status}
    raise HTTPException(status_code=404, detail=f"Asset {asset_id} not found")


@router.post("/approve-all")
def approve_all_assets(run_id: str) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    blocked: list[str] = []
    for asset in bible.assets:
        img = asset.latest_image_artefact()
        if not img or img.is_placeholder or asset.status == "failed":
            blocked.append(asset.identity.asset_id)
        else:
            asset.status = "approved"
    save_bible(bible)
    return {
        "approved_count": len(bible.assets) - len(blocked),
        "blocked_asset_ids": blocked,
        "phase_status": bible.phase_status,
    }


@router.get("/artifacts/{filename}")
def get_asset_artifact(run_id: str, filename: str):
    try:
        validate_safe_id(run_id, "run_id")
        validate_safe_id(filename, "filename")
        path = resolve_contained_path(run_id, "assets", filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not path.exists():
        raise HTTPException(status_code=404, detail="Asset image not found")
    return FileResponse(path, media_type="image/png")


@router.post("/pause")
def pause_run(run_id: str) -> dict[str, object]:
    set_paused(run_id, True)
    return {"run_id": run_id, "paused": True}


@router.post("/resume")
def resume_run(run_id: str) -> dict[str, object]:
    set_paused(run_id, False)
    return {"run_id": run_id, "paused": False}


@router.get("/pause-status")
def get_pause_status(run_id: str) -> dict[str, object]:
    return {"run_id": run_id, "paused": is_paused(run_id)}


@router.get("/governance-report")
def get_governance_report(run_id: str) -> dict[str, Any]:
    """Return Rule B.13 5-gate validation status + Page 1 / Page 2 sheet status for all assets."""
    from previs.agents.governance_validator import validate_master_sheet

    bible = load_bible(run_id)
    if not bible:
        return {"run_id": run_id, "assets": [], "all_approved": False}

    import json as _json
    from pathlib import Path as _Path
    _bible_file = _Path("/tmp/previs_data") / run_id / "asset_bible.json"
    if _bible_file.is_file():
        _raw_assets = _json.loads(_bible_file.read_text(encoding="utf-8")).get("assets", [])
    else:
        _raw_assets = [a.model_dump() for a in bible.assets]
    reports = [validate_master_sheet(run_id, a) for a in _raw_assets]
    return {
        "run_id": run_id,
        "image_style": getattr(bible, "image_style", None),
        "total_assets": len(reports),
        "approved_count": sum(1 for r in reports if r["all_passed"]),
        "all_approved": bool(reports) and all(r["all_passed"] for r in reports),
        "assets": reports,
    }
