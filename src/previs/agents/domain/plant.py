from __future__ import annotations

from typing import Any

from previs.domain.models.asset import UniversalAsset


def evaluate_plant_asset(asset: UniversalAsset) -> dict[str, Any]:
    return {
        "domain_specialist": "plant",
        "required_stages": [
            "evidence_research",
            "measurement",
            "concept_2d",
            "geometry_3d",
            "materials_pbr",
        ],
        "botanical_structure_verified": False,
        "rig_ready": False,  # wind sway/foliage sim handled separately if needed
        "defects": ["Canopy/branching dimensions not verified against botanical reference"],
    }
