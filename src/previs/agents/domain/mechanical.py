from __future__ import annotations

from typing import Any

from previs.domain.models.asset import UniversalAsset


def evaluate_mechanical_asset(asset: UniversalAsset) -> dict[str, Any]:
    return {
        "domain_specialist": "mechanical",
        "required_stages": [
            "evidence_research",
            "measurement",
            "concept_2d",
            "geometry_3d",
            "cad_assembly",
            "materials_pbr",
            "structural_graph",
            "physics_simulation",
        ],
        "components_count": len(asset.components),
        "cad_step_present": bool(asset.geometry.topology_report.get("cad_step_uri")),
        "tolerances_declared": len(asset.geometry.tolerances),
        "defects": []
        if asset.components
        else ["No mechanical component/joint breakdown defined yet"],
    }
