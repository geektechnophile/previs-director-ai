from __future__ import annotations

from typing import Any


class DepthEstimationAgent:
    """Depth-Anything V2 depth estimation hook."""

    def run(self, asset_id: str, **kwargs: Any) -> dict[str, Any]:
        return {
            "stage": "depth_estimation",
            "asset_id": asset_id,
            "executed": False,
            "backend": "adapter_not_attached",
            "inputs": kwargs,
        }
