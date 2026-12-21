from __future__ import annotations

from typing import Any


class ComponentDetectionAgent:
    """Builds hierarchical parent-child component graphs for complex machines/assets."""

    def build_hierarchy(self, asset_id: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "stage": "component_detection",
            "asset_id": asset_id,
            "root": asset_id,
            "components": parts,
            "relationships": [
                {"parent": asset_id, "child": p.get("name", f"part_{i}"), "relation": "contains"}
                for i, p in enumerate(parts)
            ],
        }
