from __future__ import annotations

from typing import Any

from previs.domain.models.asset import UniversalAsset


def evaluate_environment_asset(asset: UniversalAsset) -> dict[str, Any]:
    return {
        "domain_specialist": "environment",
        "required_stages": [
            "evidence_research",
            "measurement",
            "concept_2d",
            "geometry_3d",
            "materials_pbr",
            "structural_graph",
        ],
        "dimensions_recorded": len(asset.geometry.dimensions),
        "defects": [] if asset.geometry.dimensions else ["No environment scale/footprint recorded"],
    }
