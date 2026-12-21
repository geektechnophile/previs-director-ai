from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from previs.agents.asset_bible import (
    AssetExtractorAgent,
    load_bible,
    render_master_sheet,
    save_bible,
)
from previs.agents.validation.gates import gate_engine
from previs.api.pause_state import is_paused, set_paused, wait_if_paused
from previs.domain.models.asset import AssetBible, AssetIdentity, UniversalAsset
from previs.domain.models.evidence import EvidenceSource, TrackedProperty
from previs.model_adapters.registry import AdapterUnavailableError
from previs.services.artifact_store import resolve_contained_path, validate_safe_id
from previs.services.job_queue import job_queue

router = APIRouter(prefix="/runs/{run_id}/assets", tags=["Phase 1 Universal Asset Bible"])

GATE_NAMES = {"evidence", "dimensional", "geometry", "multi_view", "material", "domain", "physics", "export"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _approval_reports(bible: AssetBible, asset: UniversalAsset, run_id: str):
    return gate_engine.evaluate(asset, stage="approval", run_id=run_id, waivers=bible.waivers)


def _failed(reports) -> list[dict[str, Any]]:
    return [
        {"gate": r.gate, "defects": r.defects}
        for r in reports
        if not r.passed and not r.waived
    ]


def _get_asset(bible: AssetBible, asset_id: str) -> UniversalAsset:
    for asset in bible.assets:
        if asset.identity.asset_id == asset_id:
            return asset
    raise HTTPException(status_code=404, detail=f"Asset {asset_id} not found")


class ExtractAssetsRequest(BaseModel):
    project_id: str = "proj_live"
    screenplay_text: str
    model_name: str | None = None
    image_style: str = "storyboard"
    generate_sheets: bool = True
    async_job: bool = False
    # "comfyui" (or "placeholder"). When ComfyUI is explicitly requested but
    # unreachable, the endpoint returns 502 instead of placeholder sheets.
    image_backend: str | None = None


class RegenerateAssetRequest(BaseModel):
    reviewer_note: str | None = None
    image_style: str | None = None
    model_name: str | None = None
    image_backend: str | None = None


class ApproveAssetRequest(BaseModel):
    waive_gates: list[str] = Field(default_factory=list)
    waiver_reason: str = ""
    recorded_by: str = ""


class WaiverRequest(BaseModel):
    gate: str
    reason: str
    recorded_by: str = ""


class AssetPatchRequest(BaseModel):
    canonical_name: str | None = None
    aliases: list[str] | None = None
    description: str | None = None
    reviewer_note: str | None = None


class MergeAssetsRequest(BaseModel):
    source_asset_id: str
    target_asset_id: str


class SplitAssetRequest(BaseModel):
    new_name: str


class EvidenceRequest(BaseModel):
    source_type: str = "datasheet"
    uri: str | None = None
    licence: str | None = None
    authority: str | None = None
    text: str | None = None
    properties: dict[str, dict[str, Any]] = Field(default_factory=dict)



@router.post("/extract-and-generate", response_model=None)
def extract_and_generate_assets(run_id: str, req: ExtractAssetsRequest) -> dict[str, Any] | JSONResponse:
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
        backend_failure: str | None = None
        if req.generate_sheets:
            for asset in bible.assets:
                wait_if_paused(run_id)
                try:
                    render_master_sheet(
                        run_id=run_id,
                        asset=asset,
                        image_style=req.image_style,
                        model_name=req.model_name,
                        adapter_override=req.image_backend,
                        raise_on_unavailable=True,
                    )
                except AdapterUnavailableError as exc:
                    # Requested backend is unavailable: do NOT mask this as a
                    # rendered sheet. Record it and surface a 502 below.
                    asset.status = "failed"
                    asset.reviewer_note = f"Image backend unavailable: {exc}"
                    backend_failure = str(exc)
                except Exception as exc:
                    asset.status = "failed"
                    asset.reviewer_note = f"Render failed: {exc}"
                save_bible(bible)
        payload = bible.model_dump()
        if backend_failure:
            payload["backend_error"] = f"Image backend unavailable: {backend_failure}"
            payload["requested_backend"] = req.image_backend or "comfyui"
        return payload

    if req.async_job:
        async def _job_coro(job) -> dict[str, Any]:
            return _run_sync()

        job = job_queue.submit(run_id=run_id, job_type="phase1_extract_and_generate", coro_factory=_job_coro)
        return {"queued": True, "job": job.model_dump()}

    payload = _run_sync()
    if payload.get("backend_error"):
        return JSONResponse(
            status_code=502,
            content={
                "detail": payload["backend_error"],
                "requested_backend": payload.get("requested_backend"),
                "assets": payload.get("assets", []),
            },
        )
    return payload


@router.get("")
def get_assets(run_id: str) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="No AssetBible found for this run_id")
    return bible.model_dump()


@router.post("/{asset_id}/approve")
def approve_asset(run_id: str, asset_id: str, req: ApproveAssetRequest | None = None) -> dict[str, Any]:
    """Approve only when the stage-aware approval gates pass (or are waived)."""

    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    asset = _get_asset(bible, asset_id)
    if req is not None:
        for gate in req.waive_gates:
            if gate not in GATE_NAMES:
                raise HTTPException(status_code=400, detail=f"Unknown gate {gate!r}")
            bible.waivers.append(
                {
                    "gate": gate,
                    "asset_id": asset_id,
                    "reason": req.waiver_reason or "human waiver",
                    "recorded_by": req.recorded_by or "unknown",
                    "created_at": _now(),
                }
            )
    reports = _approval_reports(bible, asset, run_id)
    failed = _failed(reports)
    if failed:
        save_bible(bible)
        raise HTTPException(
            status_code=409,
            detail={"message": "Approval blocked by gates", "failed_gates": failed},
        )
    asset.status = "approved"
    save_bible(bible)
    return {
        "approved": True,
        "asset": asset.model_dump(),
        "phase_status": bible.phase_status,
        "gate_reports": [r.model_dump(mode="json") for r in reports],
    }


@router.post("/{asset_id}/regenerate")
def regenerate_asset(run_id: str, asset_id: str, req: RegenerateAssetRequest) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    style = req.image_style or bible.image_style
    asset = _get_asset(bible, asset_id)
    asset.revision += 1
    asset.reviewer_note = req.reviewer_note
    asset.revision_history.append(
        {"action": "regenerate", "at": _now(), "revision": asset.revision, "reviewer_note": req.reviewer_note}
    )
    if asset.status == "approved":
        asset.status = "awaiting_approval"
    try:
        render_master_sheet(
            run_id=run_id,
            asset=asset,
            image_style=style,
            model_name=req.model_name,
            adapter_override=req.image_backend,
            raise_on_unavailable=True,
        )
    except AdapterUnavailableError as exc:
        raise HTTPException(status_code=502, detail=f"Image backend unavailable: {exc}") from exc
    bible.phase_status = "awaiting_asset_approval" if not bible.all_approved() else "approved"
    save_bible(bible)
    return {"regenerated": True, "asset": asset.model_dump(), "phase_status": bible.phase_status}


@router.patch("/{asset_id}")
def patch_asset(run_id: str, asset_id: str, req: AssetPatchRequest) -> dict[str, Any]:
    """Human edit of a reviewable asset; every change joins the audit trail."""

    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    asset = _get_asset(bible, asset_id)
    changes: dict[str, Any] = {}
    if req.canonical_name is not None:
        changes["canonical_name"] = req.canonical_name
        asset.identity.canonical_name = req.canonical_name
    if req.aliases is not None:
        changes["aliases"] = req.aliases
        asset.identity.aliases = req.aliases
    if req.description is not None:
        changes["description"] = req.description
        asset.identity.description = req.description
    if req.reviewer_note is not None:
        changes["reviewer_note"] = req.reviewer_note
        asset.reviewer_note = req.reviewer_note
    asset.revision += 1
    asset.revision_history.append({"action": "edit", "at": _now(), "revision": asset.revision, "changes": changes})
    if asset.status == "approved":
        asset.status = "awaiting_approval"
        bible.phase_status = "awaiting_asset_approval"
    save_bible(bible)
    return {"patched": True, "asset": asset.model_dump(), "phase_status": bible.phase_status}


@router.post("/{asset_id}/waivers")
def add_waiver(run_id: str, asset_id: str, req: WaiverRequest) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    asset = _get_asset(bible, asset_id)
    if req.gate not in GATE_NAMES:
        raise HTTPException(status_code=400, detail=f"Unknown gate {req.gate!r}")
    waiver = {
        "gate": req.gate,
        "asset_id": asset_id,
        "reason": req.reason,
        "recorded_by": req.recorded_by or "unknown",
        "created_at": _now(),
    }
    bible.waivers.append(waiver)
    reports = _approval_reports(bible, asset, run_id)
    save_bible(bible)
    return {
        "waiver": waiver,
        "asset_id": asset_id,
        "approval_passed": not _failed(reports),
        "failed_gates": _failed(reports),
    }


@router.post("/merge")
def merge_assets(run_id: str, req: MergeAssetsRequest) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    source = _get_asset(bible, req.source_asset_id)
    target = _get_asset(bible, req.target_asset_id)
    if source.identity.asset_id == target.identity.asset_id:
        raise HTTPException(status_code=400, detail="Cannot merge an asset into itself")
    for alias in [source.identity.canonical_name, *source.identity.aliases]:
        if alias.lower() != target.identity.canonical_name.lower() and alias.lower() not in {
            a.lower() for a in target.identity.aliases
        }:
            target.identity.aliases.append(alias)
    present = {o.scene_id for o in target.identity.scene_occurrences}
    for occ in source.identity.scene_occurrences:
        if occ.scene_id not in present:
            target.identity.scene_occurrences.append(occ)
    for span in source.identity.source_spans:
        if span not in target.identity.source_spans and len(target.identity.source_spans) < 8:
            target.identity.source_spans.append(span)
    target.identity.mentions += source.identity.mentions
    target.revision += 1
    target.revision_history.append(
        {"action": "merge", "at": _now(), "revision": target.revision, "merged_from": source.identity.asset_id}
    )
    bible.assets = [a for a in bible.assets if a.identity.asset_id != source.identity.asset_id]
    save_bible(bible)
    return {"merged": True, "asset": target.model_dump(), "removed_asset_id": source.identity.asset_id}


@router.post("/{asset_id}/split")
def split_asset(run_id: str, asset_id: str, req: SplitAssetRequest) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    source = _get_asset(bible, asset_id)
    base_id = "AST_" + "".join(c if c.isalnum() else "_" for c in req.new_name.upper()).strip("_")[:40]
    new_id = base_id
    counter = 2
    existing_ids = {a.identity.asset_id for a in bible.assets}
    while new_id in existing_ids:
        new_id = f"{base_id}_{counter}"
        counter += 1
    copy = source.model_copy(deep=True)
    copy.identity = AssetIdentity(
        asset_id=new_id,
        canonical_name=req.new_name,
        aliases=[],
        domain=source.identity.domain,
        category=source.identity.category,
        subcategory=source.identity.subcategory,
        real_world_or_fictional=source.identity.real_world_or_fictional,
        intended_use=source.identity.intended_use,
        scene_occurrences=list(source.identity.scene_occurrences),
        description=f"Split from {asset_id} by human reviewer.",
        source_spans=list(source.identity.source_spans),
        confidence=0.7,
        mentions=1,
    )
    copy.status = "draft"
    copy.revision = 1
    copy.artefacts = []
    copy.validation_reports = []
    copy.revision_history = [{"action": "split_from", "at": _now(), "source_asset_id": asset_id}]
    bible.assets.append(copy)
    source.revision_history.append({"action": "split", "at": _now(), "new_asset_id": new_id})
    save_bible(bible)
    return {"split": True, "asset": copy.model_dump(), "source_asset_id": asset_id}


class EvidenceSearchRequest(BaseModel):
    query: str
    max_results: int = 5


@router.post("/{asset_id}/evidence/search")
def search_asset_evidence(run_id: str, asset_id: str, req: EvidenceSearchRequest) -> dict[str, Any]:
    """Find candidate evidence sources for an asset (nothing is applied).

    Returns labelled candidates from the configured search provider;
    attaching a chosen source still goes through POST .../evidence.
    """

    from previs.agents.evidence_search import EvidenceSearchUnavailable, search_evidence

    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    _get_asset(bible, asset_id)
    try:
        return search_evidence(req.query, max_results=max(1, min(int(req.max_results or 5), 20)))
    except EvidenceSearchUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/{asset_id}/evidence")
def attach_evidence(run_id: str, asset_id: str, req: EvidenceRequest) -> dict[str, Any]:
    """Attach evidence (datasheet text and/or explicit properties) and resolve conflicts."""

    from previs.agents.evidence_resolver import (
        extract_properties_from_text,
        resolve_asset_evidence,
    )

    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    asset = _get_asset(bible, asset_id)
    allowed_types = {"photo", "scan", "blueprint", "datasheet", "standard", "screenplay", "user_input", "web"}
    stype = req.source_type if req.source_type in allowed_types else "user_input"
    src_id = f"src_{asset_id}_{len(asset.evidence) + 1:02d}"
    evidence = EvidenceSource(
        source_id=src_id,
        source_type=stype,  # type: ignore[arg-type]
        uri=req.uri or f"inline://evidence/{asset_id}/{src_id}",
        authority=req.authority or "user_supplied",
        license=req.licence or "unknown",
        fetched_at=_now(),
        notes="Attached via asset evidence API.",
    )
    new_props: list[TrackedProperty] = []
    if req.text:
        new_props.extend(
            extract_properties_from_text(req.text, source_type=stype, evidence_ref=src_id, asset_id=asset_id)
        )
    for name, spec in (req.properties or {}).items():
        if not isinstance(spec, dict) or "value" not in spec:
            continue
        new_props.append(
            TrackedProperty(
                property_id=f"prop_{asset_id}_{name}_{len(asset.properties) + len(new_props) + 1}",
                name=name,
                value=spec["value"],
                unit=spec.get("unit"),
                provenance="sourced",
                confidence=float(spec.get("confidence", 0.85)),
                method=str(spec.get("method", "evidence_api")),
                evidence_refs=[src_id],
                resolution_note=str(spec.get("resolution_note") or "Supplied via evidence API."),
            )
        )
    evidence.supports_property_ids = [p.property_id for p in new_props]
    asset.properties.extend(new_props)
    result = resolve_asset_evidence(asset, [evidence])
    asset.revision_history.append(
        {"action": "evidence_attached", "at": _now(), "source_id": src_id, "properties": len(new_props)}
    )
    save_bible(bible)
    return {"attached": True, "source_id": src_id, "resolution": result, "asset": asset.model_dump()}


@router.post("/approve-all")
def approve_all_assets(run_id: str) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        raise HTTPException(status_code=404, detail="AssetBible not found")
    blocked: list[str] = []
    for asset in bible.assets:
        reports = _approval_reports(bible, asset, run_id)
        if _failed(reports):
            blocked.append(asset.identity.asset_id)
        else:
            asset.status = "approved"
    save_bible(bible)
    return {
        "approved_count": len(bible.assets) - len(blocked),
        "blocked_asset_ids": blocked,
        "phase_status": bible.phase_status,
    }


@router.get("/artifacts/{filepath:path}")
def get_asset_artifact(run_id: str, filepath: str):
    try:
        validate_safe_id(run_id, "run_id")
        path = resolve_contained_path(run_id, "assets", *filepath.split("/"))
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
    """Return unified GateEngine governance status for all assets."""

    from previs.agents.governance_validator import validate_master_sheet

    bible = load_bible(run_id)
    if not bible:
        return {"run_id": run_id, "assets": [], "all_approved": False}
    reports = [validate_master_sheet(run_id, a.model_dump(mode="json")) for a in bible.assets]
    return {
        "run_id": run_id,
        "image_style": getattr(bible, "image_style", None),
        "total_assets": len(reports),
        "approved_count": sum(1 for r in reports if r["all_passed"]),
        "all_approved": bool(reports) and all(r["all_passed"] for r in reports),
        "assets": reports,
    }
