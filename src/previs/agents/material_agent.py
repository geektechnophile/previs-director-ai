from __future__ import annotations

from datetime import datetime, timezone
from previs.domain.models.asset import MaterialAsset, UniversalAsset
from previs.services.model_registry import model_registry


class MaterialAgent:
    """Manages PBR material definitions, texture map slots, and physical material metadata."""

    def run(self, asset: UniversalAsset) -> dict[str, object]:
        if not asset.materials:
            asset.materials.append(
                MaterialAsset(
                    material_id=f"mat_{asset.identity.asset_id}_default",
                    physical_material="unspecified_matte",
                    base_color="#808080",
                    roughness=0.65,
                    metallic=0.0,
                )
            )
        cap = model_registry.get("pbr_procedural_maps")
        return {
            "stage": "materials_pbr",
            "executed": bool(cap and cap.available),
            "materials_count": len(asset.materials),
            "maps_present": sum(len(m.maps) for m in asset.materials),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
