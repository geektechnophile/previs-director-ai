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
        mesh = None
        geometry_mode = "proxy_box"
        backend = "trimesh_procedural"
        image3d_attempt: dict[str, Any] = {"attempted": False}
        if run_id:
            mesh, geometry_mode, backend, image3d_attempt = self._try_image_to_3d(
                asset, run_id=run_id, extents=extents, trimesh=trimesh
            )
        if mesh is None:
            mesh = trimesh.creation.box(extents=extents)
            geometry_mode = "proxy_box"
            backend = "trimesh_procedural"
        asset.geometry.mode = geometry_mode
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
            "backend": backend,
            "geometry_mode": geometry_mode,
            "image3d_attempt": image3d_attempt,
            "mesh_uri": str(out_glb) if out_glb else None,
            "obj_uri": str(out_obj) if out_obj else None,
            "checksum_sha256": checksum,
            "topology": topo,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        asset.geometry.topology_report["last_geometry_run"] = report
        return report

    def _find_source_image(self, run_id: str, asset: UniversalAsset) -> Path | None:
        """Locate the front master-sheet rendezvous image for reconstruction."""

        from previs.services.artifact_store import resolve_contained_path

        candidates = [
            resolve_contained_path(run_id, "assets", asset.identity.asset_id, f"front_rev{asset.revision}.png"),
            resolve_contained_path(run_id, "assets", f"{asset.identity.asset_id}_rev{asset.revision}.png"),
        ]
        for cand in candidates:
            if cand.is_file():
                return cand
        return None

    def _try_image_to_3d(self, asset: UniversalAsset, run_id: str, extents, trimesh):  # type: ignore[no-untyped-def]
        """Route A: reconstruct via the configured image-to-3D service.

        Returns (mesh, mode, backend, attempt_info). On any failure the
        caller falls back to the labelled proxy box and the reason is
        preserved in attempt_info — never silent.
        """

        from previs.model_adapters.image3d import (
            ImageTo3DHttpAdapter,
            ImageTo3DUnavailableError,
            LocalTripoSRAdapter,
        )

        attempt: dict[str, Any] = {"attempted": True, "configured": False, "adapter": None}
        # Priority: local TripoSR (bundled runtime) -> HTTP service.
        local = LocalTripoSRAdapter()
        http_adapter = ImageTo3DHttpAdapter()
        if local.configured:
            adapter = local
            attempt["configured"] = True
            attempt["adapter"] = "image3d_local_triposr"
        elif http_adapter.configured:
            adapter = http_adapter
            attempt["configured"] = True
            attempt["adapter"] = "image3d_http"
            attempt["base_url"] = http_adapter.base_url or None
        else:
            attempt["attempted"] = False
            attempt["reason"] = (
                "image-to-3D not configured (TripoSR runtime absent and PREVIS_IMAGE3D_URL unset); "
                "proxy_box used"
            )
            return None, "proxy_box", "trimesh_procedural", attempt
        source = self._find_source_image(run_id, asset)
        attempt["source_image"] = str(source) if source else None
        if source is None:
            attempt["reason"] = "no master-sheet source image for asset; proxy_box used"
            return None, "proxy_box", "trimesh_procedural", attempt
        try:
            import io

            target_max = float(max(extents))
            glb_bytes = adapter.generate_glb_bytes(source, scale_m=target_max)
            loaded = trimesh.load(io.BytesIO(glb_bytes), file_type="glb", force="mesh")
            if hasattr(loaded, "dump"):  # Scene -> single mesh
                loaded = loaded.dump(concatenate=True)
            if not hasattr(loaded, "extents") or float(max(loaded.extents)) <= 0:
                raise ValueError("reconstructed mesh has no positive extents")
            factor = target_max / float(max(loaded.extents))
            if abs(factor - 1.0) > 1e-9:
                loaded.apply_scale(factor)
            attempt.update({"ok": True, "scale_factor": round(float(factor), 6), "target_max_extent_m": target_max})
            return loaded, "image_to_3d", attempt.get("adapter") or "image3d_http", attempt
        except ImageTo3DUnavailableError as exc:
            attempt["ok"] = False
            attempt["reason"] = f"image-to-3D unavailable ({exc}); proxy_box used"
            return None, "proxy_box", "trimesh_procedural", attempt
        except Exception as exc:  # malformed GLB etc. — labelled fallback
            attempt["ok"] = False
            attempt["reason"] = f"image-to-3D result unusable ({exc}); proxy_box used"
            return None, "proxy_box", "trimesh_procedural", attempt
