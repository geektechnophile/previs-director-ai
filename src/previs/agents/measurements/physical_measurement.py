from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from previs.agents.measurements.units import propagate_rss_uncertainty, to_meters, validate_tolerance


@dataclass
class MeasurementObservation:
    name: str
    value: float
    unit: str = "m"
    uncertainty: float = 0.01
    source: str = "unspecified"
    confidence: float = 0.5

    def as_si(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value_m": round(to_meters(self.value, self.unit), 6),
            "uncertainty_m": round(to_meters(self.uncertainty, self.unit), 6),
            "original_value": self.value,
            "original_unit": self.unit,
            "source": self.source,
            "confidence": round(float(self.confidence), 3),
        }


def estimate_from_calibrated_image(
    pixel_span: float,
    known_ref_pixels: float,
    known_ref_value: float,
    known_ref_unit: str = "m",
) -> dict[str, Any]:
    """Scale-calibrated 2D image measurement converted strictly to SI metres."""
    if known_ref_pixels <= 0:
        raise ValueError("known_ref_pixels must be > 0")
    ref_m = to_meters(known_ref_value, known_ref_unit)
    meters_per_px = ref_m / float(known_ref_pixels)
    est_m = float(pixel_span) * meters_per_px
    return {
        "estimated_m": round(est_m, 6),
        "meters_per_px": round(meters_per_px, 8),
        "calibration_ref_m": round(ref_m, 6),
        "method": "calibrated_2d_scale_ratio",
    }


def fuse_multiview_observations(observations: list[MeasurementObservation]) -> dict[str, Any]:
    """Confidence-weighted fusion across multiple camera or scan observations in SI metres."""
    if not observations:
        return {"value_m": None, "uncertainty_m": None, "confidence": 0.0, "count": 0}
    si_obs = [o.as_si() for o in observations]
    weights = [max(0.05, o["confidence"]) for o in si_obs]
    w_sum = sum(weights)
    mean_m = sum(o["value_m"] * w for o, w in zip(si_obs, weights)) / w_sum
    combined_unc = propagate_rss_uncertainty([o["uncertainty_m"] for o in si_obs]) / len(si_obs) ** 0.5
    return {
        "value_m": round(mean_m, 6),
        "uncertainty_m": round(combined_unc, 6),
        "confidence": round(min(1.0, w_sum / len(si_obs)), 3),
        "count": len(si_obs),
        "observations": si_obs,
    }


def measure_pointcloud_bbox(points_xyz_m: list[list[float]]) -> dict[str, Any]:
    """Computes axis-aligned SI extents from a point cloud (Nx3 list)."""
    if not points_xyz_m:
        return {"extents_m": [0.0, 0.0, 0.0], "point_count": 0}
    xs = [p[0] for p in points_xyz_m]
    ys = [p[1] for p in points_xyz_m]
    zs = [p[2] for p in points_xyz_m]
    return {
        "extents_m": [round(max(xs) - min(xs), 6), round(max(ys) - min(ys), 6), round(max(zs) - min(zs), 6)],
        "min_m": [round(min(xs), 6), round(min(ys), 6), round(min(zs), 6)],
        "max_m": [round(max(xs), 6), round(max(zs), 6), round(max(zs), 6)],
        "point_count": len(points_xyz_m),
    }
