from __future__ import annotations

from typing import Any

from previs.agents.asset_bible import AssetExtractorAgent, load_bible, save_bible
from previs.agents.domain.specialists import enrich_domain_spec
from previs.agents.measurement import MeasurementAgent
from previs.agents.validation.gates import run_all_validation_gates
from previs.domain.models.asset import AssetBible


def ensure_assets_extracted(run_id: str, project_id: str, screenplay_text: str, image_style: str = "storyboard") -> AssetBible:
    """Single entry point: ensures Phase 1 AssetBible exists, has honest estimates, domain runs, and gate reports."""
    bible = load_bible(run_id)
    if bible and bible.assets:
        return bible
    bible = AssetExtractorAgent().extract(
        run_id=run_id,
        project_id=project_id,
        screenplay_text=screenplay_text,
        image_style=image_style,
    )
    measurer = MeasurementAgent()
    for asset in bible.assets:
        # Populate honest baseline nominal estimate only if no dimension exists yet
        if not asset.geometry.dimensions:
            if asset.identity.domain == "environmental":
                measurer.set_dimension(asset, "width_estimate", 12.0, "m", "estimated", 0.25, 4.0, "default_env_estimate")
            elif asset.identity.domain == "biological":
                measurer.set_dimension(asset, "height_estimate", 1.7, "m", "estimated", 0.25, 0.2, "default_bio_estimate")
            else:
                measurer.set_dimension(asset, "bounding_size_estimate", 0.3, "m", "estimated", 0.25, 0.15, "default_prop_estimate")

    def _process_asset(asset) -> None:
        # One enrich pass with contained run paths (geometry artefacts land
        # under this run, so the physics branch inside enrich can load them).
        enrich_domain_spec(asset, run_id=run_id)
        if not asset.geometry.mesh_uri:
            from previs.agents.geometry_agent import GeometryAgent

            GeometryAgent().run(asset, run_id=run_id)
        from previs.agents.simulation_agent import SimulationAgent

        SimulationAgent().run(asset)
        # Draft-stage gates: estimates are recorded, not approval-blocking.
        run_all_validation_gates(asset, stage="draft", run_id=run_id)

    # Bounded parallelism across independent assets; order is preserved by
    # the per-asset objects themselves (bible.assets order is untouched).
    from concurrent.futures import ThreadPoolExecutor

    from previs.config.settings import settings

    _workers = max(1, int(getattr(settings, "max_batch_concurrency", 4) or 4))
    if len(bible.assets) > 1:
        with ThreadPoolExecutor(max_workers=min(_workers, len(bible.assets))) as _pool:
            list(_pool.map(_process_asset, bible.assets))
    else:
        for _asset in bible.assets:
            _process_asset(_asset)
    save_bible(bible)
    return bible


def summarize_asset_gates(run_id: str) -> dict[str, Any]:
    bible = load_bible(run_id)
    if not bible:
        return {"present": False, "total_assets": 0, "approved_count": 0, "failed_gates": []}
    failed_gates: list[dict[str, Any]] = []
    for a in bible.assets:
        for r in a.validation_reports:
            if not r.passed and not r.waived:
                failed_gates.append(
                    {"asset_id": a.identity.asset_id, "gate": r.gate, "stage": getattr(r, "stage", "approval"), "defects": r.defects}
                )
    return {
        "present": True,
        "phase_status": bible.phase_status,
        "total_assets": len(bible.assets),
        "approved_count": sum(1 for a in bible.assets if a.status == "approved"),
        "all_approved": bible.all_approved(),
        "failed_gates": failed_gates,
    }


def get_primary_reference_png(run_id: str) -> str | None:
    """Fetches an approved Phase 1 asset master sheet PNG for Phase 2 IP-Adapter conditioning."""
    from previs.model_adapters.comfyui_ipadapter import (
        find_approved_asset_reference_png,
    )
    return find_approved_asset_reference_png(run_id)
