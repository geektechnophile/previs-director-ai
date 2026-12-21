from __future__ import annotations

from typing import Any


class MeshRefinementAgent:
    """Remeshing/smoothing/decimation hook."""

    def run(self, asset_id: str, **kwargs: Any) -> dict[str, Any]:
        return {
            "stage": "mesh_refinement",
            "asset_id": asset_id,
            "executed": False,
            "backend": "adapter_not_attached",
            "inputs": kwargs,
        }
