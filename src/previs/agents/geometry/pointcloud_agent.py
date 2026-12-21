from __future__ import annotations

from typing import Any


class PointCloudAgent:
    """Open3D point-cloud filtering/registration hook."""

    def run(self, asset_id: str, **kwargs: Any) -> dict[str, Any]:
        return {
            "stage": "pointcloud",
            "asset_id": asset_id,
            "executed": False,
            "backend": "adapter_not_attached",
            "inputs": kwargs,
        }
