from __future__ import annotations

from typing import Any

from previs.domain.models.asset import UniversalAsset


def evaluate_architecture_asset(asset: UniversalAsset) -> dict[str, Any]:
    return {
        "domain_specialist": "architecture",
        "required_stages": [
            "evidence_research",
            "measurement",
            "concept_2d",
            "geometry_3d",
            "materials_pbr",
            "structural_graph",
        ],
        "has_bounds": asset.geometry.bounds is not None,
        "defects": []
        if asset.geometry.bounds is not None
        else ["No architectural bounding envelope recorded"],
    }
