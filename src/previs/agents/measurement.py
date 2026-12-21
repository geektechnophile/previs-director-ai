from __future__ import annotations

from typing import Literal

from previs.domain.models.asset import UniversalAsset

ProvenanceClass = Literal["measured", "source_verified", "inferred", "estimated", "unknown"]


class MeasurementAgent:
    """Records and validates asset dimensions with explicit provenance and uncertainty."""

    VALID_PROVENANCE = {"measured", "source_verified", "inferred", "estimated", "unknown"}

    def set_dimension(
        self,
        asset: UniversalAsset,
        name: str,
        value: float,
        unit: str = "m",
        provenance: ProvenanceClass = "estimated",
        confidence: float = 0.5,
        uncertainty: float | None = None,
        method: str = "manual_input",
        tolerance: float | None = None,
    ) -> dict[str, object]:
        if provenance not in self.VALID_PROVENANCE:
            raise ValueError(
                f"Invalid provenance '{provenance}'. Must be one of {sorted(self.VALID_PROVENANCE)}"
            )
        if value < 0:
            raise ValueError(f"Dimension '{name}' cannot be negative: {value}")

        entry = {
            "value": float(value),
            "unit": unit,
            "provenance": provenance,
            "confidence": max(0.0, min(1.0, float(confidence))),
            "uncertainty": uncertainty,
            "method": method,
        }
        asset.geometry.dimensions[name] = entry
        if tolerance is not None:
            asset.geometry.tolerances[name] = float(tolerance)
        return entry

    def validate_tolerances(
        self, asset: UniversalAsset, measured_overrides: dict[str, float]
    ) -> list[str]:
        defects: list[str] = []
        for dim_name, actual in measured_overrides.items():
            ref = asset.geometry.dimensions.get(dim_name)
            tol = asset.geometry.tolerances.get(dim_name)
            if not ref or tol is None:
                continue
            target = float(ref["value"]) if isinstance(ref, dict) else float(ref)
            if abs(actual - target) > tol:
                defects.append(
                    f"Dimension '{dim_name}' out of tolerance: actual={actual}, target={target}±{tol}"
                )
        return defects
