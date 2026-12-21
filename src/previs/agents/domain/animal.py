from __future__ import annotations

from typing import Any

from previs.domain.models.asset import UniversalAsset


def evaluate_animal_asset(asset: UniversalAsset) -> dict[str, Any]:
    return {
        "domain_specialist": "animal",
        "required_stages": [
            "evidence_research",
            "measurement",
            "concept_2d",
            "geometry_3d",
            "materials_pbr",
            "biological_anatomy",
            "rigging",
        ],
        "morphology_verified": False,
        "rig_ready": False,
        "defects": [
            "Species morphology and joint hierarchy not verified against anatomical reference"
        ],
    }
