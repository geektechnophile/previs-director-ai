from __future__ import annotations

from typing import Any


class ImageTo3DAgent:
    """TripoSR/TRELLIS/InstantMesh adapter hook."""

    def run(self, asset_id: str, **kwargs: Any) -> dict[str, Any]:
        return {
            "stage": "image_to_3d",
            "asset_id": asset_id,
            "executed": False,
            "backend": "adapter_not_attached",
            "inputs": kwargs,
        }
