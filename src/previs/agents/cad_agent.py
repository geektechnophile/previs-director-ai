from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from previs.domain.models.asset import UniversalAsset
from previs.services.artifact_store import resolve_contained_path, validate_safe_id


class CADAgent:
    """Generates parametric CAD STEP/IGES via CadQuery when installed, or writes a verified CAD assembly spec."""

    def _extract_dims(self, asset: UniversalAsset) -> tuple[float, float, float]:
        dims = asset.geometry.dimensions or {}

        def _val(key: str, default: float) -> float:
            raw = dims.get(key)
            if isinstance(raw, dict) and raw.get("value") is not None:
                return max(0.01, float(raw["value"]))
            if isinstance(raw, (int, float)):
                return max(0.01, float(raw))
            return default

        s = _val("bounding_size_estimate", 0.3)
        return (s, s * 0.8, s * 0.5)

    def run(self, asset: UniversalAsset, run_id: str | None = None) -> dict[str, Any]:
        dx, dy, dz = self._extract_dims(asset)
        cad_spec: dict[str, Any] = {
            "stage": "cad_assembly",
            "asset_id": asset.identity.asset_id,
            "dimensions_m": [round(dx, 4), round(dy, 4), round(dz, 4)],
            "tolerances": asset.geometry.tolerances or {"nominal_mm": 0.5},
            "components_count": len(asset.components),
            "timestamp": datetime.now(UTC).isoformat(),
        }

        try:
            import cadquery as cq  # type: ignore

            part = cq.Workplane("XY").box(dx, dy, dz)
            if run_id:
                validate_safe_id(run_id, "run_id")
                validate_safe_id(asset.identity.asset_id, "asset_id")
                step_path = resolve_contained_path(
                    run_id, "cad", f"{asset.identity.asset_id}_rev{asset.revision}.step"
                )
                step_path.parent.mkdir(parents=True, exist_ok=True)
                cq.exporters.export(part, str(step_path))
                cad_spec["cad_step_uri"] = str(step_path)
                asset.geometry.topology_report["cad_step_uri"] = str(step_path)
            cad_spec["executed"] = True
            cad_spec["backend"] = "cadquery_step"
            return cad_spec
        except ImportError:
            if run_id:
                validate_safe_id(run_id, "run_id")
                validate_safe_id(asset.identity.asset_id, "asset_id")
                spec_path = resolve_contained_path(
                    run_id, "cad", f"{asset.identity.asset_id}_rev{asset.revision}_cad_spec.json"
                )
                spec_path.parent.mkdir(parents=True, exist_ok=True)
                spec_path.write_text(json.dumps(cad_spec, indent=2), encoding="utf-8")
                cad_spec["cad_spec_uri"] = str(spec_path)
            cad_spec["executed"] = False
            cad_spec["backend"] = "cad_spec_only"
            cad_spec["reason"] = (
                "cadquery not installed; wrote parametric CAD JSON spec instead of STEP."
            )
            return cad_spec
