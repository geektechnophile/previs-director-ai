from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from previs.domain.models.asset import UniversalAsset
from previs.services.artifact_store import resolve_contained_path, validate_safe_id
from previs.services.model_registry import model_registry


class GeometryAgent:
    """Generates explicit proxy-box meshes via Trimesh and validates topology.

    The output is a bounding-volume proxy (``geometry.mode == "proxy_box"``),
    NOT an image-to-3D reconstruction. Reconstruction requires the optional
    image-to-3D service profile.
    """

    def _extract_extents(self, asset: UniversalAsset) -> tuple[float, float, float]:
        dims = asset.geometry.dimensions or {}
        def _val(key: str, default: float) -> float:
            raw = dims.get(key)
            if isinstance(raw, dict) and raw.get("value") is not None:
                return max(0.05, float(raw["value"]))
            if isinstance(raw, (int, float)):
                return max(0.05, float(raw))
            return default

        if asset.identity.domain == "environmental":
            w = _val("width_estimate", 12.0)
            return (w, w * 0.6, 4.0)
        if asset.identity.domain == "biological":
            h = _val("height_estimate", 1.7)
            return (0.5, 0.35, h)
        s = _val("bounding_size_estimate", 0.3)
        return (s, s, s)

    def run(self, asset: UniversalAsset, run_id: str | None = None) -> dict[str, Any]:
        cap = model_registry.get("trimesh_procedural")
        if not (cap and cap.available):
            return {
                "stage": "geometry_3d",
                "executed": False,
                "reason": "trimesh_procedural backend disabled in model_registry.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        try:
            import trimesh
        except ImportError:
            return {
                "stage": "geometry_3d",
                "executed": False,
                "reason": "trimesh package not installed in container.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        extents = self._extract_extents(asset)
        asset.geometry.mode = "proxy_box"
        mesh = trimesh.creation.box(extents=extents)
        try:
            mesh.fix_normals()
        except ModuleNotFoundError:
            pass  # trimesh.creation.box() is already watertight with outward normals

        topo = {
            "vertices": int(len(mesh.vertices)),
            "faces": int(len(mesh.faces)),
            "is_watertight": bool(mesh.is_watertight),
            "is_winding_consistent": bool(mesh.is_winding_consistent),
            "extents_m": [round(float(x), 4) for x in mesh.extents],
            "volume_m3": round(float(mesh.volume), 6),
        }

        out_glb: Path | None = None
        out_obj: Path | None = None
        checksum = ""
        if run_id:
            validate_safe_id(run_id, "run_id")
            validate_safe_id(asset.identity.asset_id, "asset_id")
            out_glb = resolve_contained_path(run_id, "geometry", f"{asset.identity.asset_id}_rev{asset.revision}.glb")
            out_obj = resolve_contained_path(run_id, "geometry", f"{asset.identity.asset_id}_rev{asset.revision}.obj")
            out_glb.parent.mkdir(parents=True, exist_ok=True)
            glb_bytes = mesh.export(file_type="glb")
            out_glb.write_bytes(glb_bytes)
            out_obj.write_text(mesh.export(file_type="obj"), encoding="utf-8")
            checksum = hashlib.sha256(glb_bytes).hexdigest()
            asset.geometry.mesh_uri = str(out_glb)

        report: dict[str, Any] = {
            "stage": "geometry_3d",
            "executed": True,
            "backend": "trimesh_procedural",
            "geometry_mode": "proxy_box",
            "mesh_uri": str(out_glb) if out_glb else None,
            "obj_uri": str(out_obj) if out_obj else None,
            "checksum_sha256": checksum,
            "topology": topo,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        asset.geometry.topology_report["last_geometry_run"] = report
        return report
