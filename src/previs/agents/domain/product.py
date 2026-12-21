from __future__ import annotations

from typing import Any

from previs.domain.models.asset import UniversalAsset


def evaluate_product_asset(asset: UniversalAsset) -> dict[str, Any]:
    return {
        "domain_specialist": "product",
        "required_stages": [
            "evidence_research",
            "measurement",
            "concept_2d",
            "geometry_3d",
            "materials_pbr",
        ],
        "materials_count": len(asset.materials),
        "defects": [] if asset.materials else ["No PBR material definition attached"],
    }
