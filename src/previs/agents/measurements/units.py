from __future__ import annotations

import math

LENGTH_TO_METERS: dict[str, float] = {
    "m": 1.0,
    "meter": 1.0,
    "meters": 1.0,
    "metre": 1.0,
    "metres": 1.0,
    "cm": 0.01,
    "centimeter": 0.01,
    "centimeters": 0.01,
    "centimetre": 0.01,
    "centimetres": 0.01,
    "mm": 0.001,
    "millimeter": 0.001,
    "millimeters": 0.001,
    "millimetre": 0.001,
    "millimetres": 0.001,
    "km": 1000.0,
    "in": 0.0254,
    "inch": 0.0254,
    "inches": 0.0254,
    "ft": 0.3048,
    "foot": 0.3048,
    "feet": 0.3048,
}

MASS_TO_KG: dict[str, float] = {
    "kg": 1.0,
    "g": 0.001,
    "lb": 0.45359237,
    "lbs": 0.45359237,
}


def to_meters(value: float, unit: str = "m") -> float:
    """Converts any supported length unit strictly into SI metres."""
    key = (unit or "m").strip().lower()
    if key not in LENGTH_TO_METERS:
        raise ValueError(f"Unsupported length unit: {unit!r}. Supported: {sorted(LENGTH_TO_METERS)}")
    return float(value) * LENGTH_TO_METERS[key]


def to_kg(value: float, unit: str = "kg") -> float:
    key = (unit or "kg").strip().lower()
    if key not in MASS_TO_KG:
        raise ValueError(f"Unsupported mass unit: {unit!r}")
    return float(value) * MASS_TO_KG[key]


def propagate_rss_uncertainty(uncertainties_m: list[float]) -> float:
    """Root-sum-of-squares uncertainty propagation in metres."""
    return math.sqrt(sum(float(u) ** 2 for u in uncertainties_m))


def validate_tolerance(measured_m: float, nominal_m: float, tolerance_m: float) -> dict[str, object]:
    delta = abs(float(measured_m) - float(nominal_m))
    return {
        "measured_m": round(float(measured_m), 6),
        "nominal_m": round(float(nominal_m), 6),
        "tolerance_m": round(float(tolerance_m), 6),
        "abs_error_m": round(delta, 6),
        "within_tolerance": delta <= float(tolerance_m),
    }
