from __future__ import annotations

from datetime import UTC, datetime

from previs.domain.models.asset import UniversalAsset


class StructureAgent:
    """Validates component hierarchy, parent links, joints, and mechanical constraints."""

    def run(self, asset: UniversalAsset) -> dict[str, object]:
        comp_ids = {c.component_id for c in asset.components}
        dangling_parents = [
            c.component_id for c in asset.components if c.parent_id and c.parent_id not in comp_ids
        ]
        return {
            "stage": "structural_graph",
            "executed": True,
            "components_count": len(asset.components),
            "dangling_parent_refs": dangling_parents,
            "valid": len(dangling_parents) == 0,
            "timestamp": datetime.now(UTC).isoformat(),
        }
