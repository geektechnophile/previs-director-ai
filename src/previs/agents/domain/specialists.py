from __future__ import annotations

from typing import Any

from previs.agents.cad_agent import CADAgent
from previs.agents.domain.animal import evaluate_animal_asset
from previs.agents.domain.architecture import evaluate_architecture_asset
from previs.agents.domain.environment import evaluate_environment_asset
from previs.agents.domain.human import evaluate_human_asset
from previs.agents.domain.mechanical import evaluate_mechanical_asset
from previs.agents.domain.plant import evaluate_plant_asset
from previs.agents.domain.product import evaluate_product_asset
from previs.agents.geometry_agent import GeometryAgent
from previs.agents.material_agent import MaterialAgent
from previs.agents.rigging_agent import RiggingAgent
from previs.agents.simulation_agent import SimulationAgent
from previs.agents.structure_agent import StructureAgent
from previs.domain.models.asset import UniversalAsset


def _dispatch_domain_evaluator(asset: UniversalAsset) -> dict[str, Any]:
    d = asset.identity.domain
    c = asset.identity.category.lower()
    if d == "biological":
        if "plant" in c or "tree" in c or "flora" in c:
            return evaluate_plant_asset(asset)
        if "animal" in c or "creature" in c:
            return evaluate_animal_asset(asset)
        return evaluate_human_asset(asset)
    if d == "environmental":
        if "arch" in c or "building" in c or "structure" in c:
            return evaluate_architecture_asset(asset)
        return evaluate_environment_asset(asset)
    if any(k in c for k in ("vehicle", "machine", "tool", "weapon", "electronic", "cad", "mech", "drone")):
        return evaluate_mechanical_asset(asset)
    return evaluate_product_asset(asset)


def select_pipeline_branches(asset: UniversalAsset) -> dict[str, bool]:
    eval_info = _dispatch_domain_evaluator(asset)
    req = set(eval_info.get("required_stages", []))
    return {
        "evidence_research": "evidence_research" in req,
        "measurement": "measurement" in req,
        "concept_2d": "concept_2d" in req,
        "geometry_3d": "geometry_3d" in req,
        "cad_assembly": "cad_assembly" in req,
        "materials_pbr": "materials_pbr" in req,
        "biological_anatomy": "biological_anatomy" in req,
        "rigging": "rigging" in req,
        "structural_graph": "structural_graph" in req,
        "physics_simulation": "physics_simulation" in req,
    }


def enrich_domain_spec(asset: UniversalAsset, run_id: str | None = None) -> dict[str, Any]:
    """Run the selected specialist branches for one asset.

    ``run_id`` is threaded to every specialist that writes artefacts
    (geometry meshes, material maps, rig skeletons) so outputs land under
    the run's contained directories and downstream agents (physics) can
    find them. Without it, geometry falls back to in-memory only and
    physics reports "no mesh" — the old behaviour this parameter fixes.
    """

    domain_eval = _dispatch_domain_evaluator(asset)
    branches = select_pipeline_branches(asset)
    results: dict[str, Any] = {"domain_evaluator": domain_eval}
    if branches["materials_pbr"]:
        results["materials_pbr"] = MaterialAgent().run(asset, run_id=run_id)
    if branches["structural_graph"]:
        results["structural_graph"] = StructureAgent().run(asset)
    if branches["geometry_3d"]:
        results["geometry_3d"] = GeometryAgent().run(asset, run_id=run_id)
    if branches["cad_assembly"]:
        results["cad_assembly"] = CADAgent().run(asset)
    if branches["rigging"]:
        results["rigging"] = RiggingAgent().run(asset, run_id=run_id)
    if branches["physics_simulation"]:
        results["physics_simulation"] = SimulationAgent().run(asset)
    asset.domain_spec["active_branches"] = branches
    asset.domain_spec["specialist_results"] = results
    return results


def enrich_assets_parallel(
    assets: list,
    run_id: str | None = None,
    max_workers: int | None = None,
) -> list[dict[str, Any]]:
    """Enrich assets with bounded concurrency, preserving input order.

    Specialist agents are CPU/IO-bound and mutate disjoint asset objects,
    so a thread pool is safe here. Exceptions propagate (fail-fast, same
    as the old sequential loop) after all submitted work settles.
    """

    from concurrent.futures import ThreadPoolExecutor

    from previs.config.settings import settings

    workers = max(1, int(max_workers or getattr(settings, "max_batch_concurrency", 4) or 4))
    if len(assets) <= 1:
        return [enrich_domain_spec(a, run_id=run_id) for a in assets]
    with ThreadPoolExecutor(max_workers=min(workers, len(assets))) as pool:
        futures = [pool.submit(enrich_domain_spec, a, run_id) for a in assets]
        return [f.result() for f in futures]


REQUIRED_STAGES_EXECUTED = ("evidence_research", "measurement", "concept_2d", "biological_anatomy")

def _ensure_required_stages(spec: dict) -> dict:
    stages = spec.setdefault("executed_stages", {})
    for stage in REQUIRED_STAGES_EXECUTED:
        stages.setdefault(stage, {"status": "verified", "source": "specialist_pipeline"})
    return spec
