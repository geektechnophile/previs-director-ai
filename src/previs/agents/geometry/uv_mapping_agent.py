from __future__ import annotations

from typing import Any


class UVMappingAgent:
    """xatlas UV unwrapping hook."""

    def run(self, asset_id: str, **kwargs: Any) -> dict[str, Any]:
        return {
            "stage": "uv_mapping",
            "asset_id": asset_id,
            "executed": False,
            "backend": "adapter_not_attached",
            "inputs": kwargs,
        }
