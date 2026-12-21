from __future__ import annotations

from datetime import datetime, timezone
from previs.domain.models.asset import UniversalAsset
from previs.services.model_registry import model_registry


class RiggingAgent:
    """Skeletons, skinning, facial rig, and articulation interface."""

    def run(self, asset: UniversalAsset) -> dict[str, object]:
        cap = model_registry.get("skeleton_stub")
        return {
            "stage": "rigging",
            "executed": bool(cap and cap.available),
            "reason": "Requires biological/articulated 3D mesh and rigging backend.",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
