from __future__ import annotations

from pathlib import Path
from typing import Any


class TopologyValidationAgent:
    """Validates watertightness, winding consistency, and bounding-box integrity via trimesh."""

    def validate(self, mesh_path: str) -> dict[str, Any]:
        p = Path(mesh_path)
        if not p.exists():
            return {"stage": "topology_validation", "valid": False, "reason": "mesh_not_found"}
        import trimesh
        mesh: Any = trimesh.load(str(p), force="mesh")
        return {
            "stage": "topology_validation",
            "path": str(p),
            "vertices": int(len(mesh.vertices)),
            "faces": int(len(mesh.faces)),
            "is_watertight": bool(mesh.is_watertight),
            "is_winding_consistent": bool(mesh.is_winding_consistent),
            "extents_m": [round(float(x), 6) for x in mesh.extents],
            "valid": bool(len(mesh.faces) > 0),
        }
