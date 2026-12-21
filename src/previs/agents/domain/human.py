from __future__ import annotations

from typing import Any

from previs.domain.models.asset import UniversalAsset


def evaluate_human_asset(asset: UniversalAsset) -> dict[str, Any]:
    dims = asset.geometry.dimensions
    has_height = any("height" in k.lower() for k in dims)
    return {
        "domain_specialist": "human",
        "required_stages": [
            "evidence_research",
            "measurement",
            "concept_2d",
            "geometry_3d",
            "materials_pbr",
            "biological_anatomy",
            "rigging",
        ],
        "has_height_spec": has_height,
        "anatomy_verified": False,
        "rig_ready": False,
        "defects": []
        if has_height
        else ["Missing nominal stature/height measurement for human asset"],
    }
