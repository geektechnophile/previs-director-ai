from __future__ import annotations

from typing import Any

from previs.agents.measurements.units import validate_tolerance


class GeometryAccuracyAgent:
    """Compares reconstructed mesh extents (SI metres) against target specifications."""

    def check(self, mesh_extents_m: list[float], target_extents_m: list[float], tolerance_m: float = 0.05) -> dict[str, Any]:
        axes = ["x", "y", "z"]
        checks = {
            axes[i]: validate_tolerance(mesh_extents_m[i], target_extents_m[i], tolerance_m)
            for i in range(3)
        }
        return {
            "stage": "geometry_accuracy",
            "axes": checks,
            "all_within_tolerance": all(c["within_tolerance"] for c in checks.values()),
        }
