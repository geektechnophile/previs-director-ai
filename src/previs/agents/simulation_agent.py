from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from previs.domain.models.asset import UniversalAsset


# Nominal material densities in kg/m^3 for first-pass rigid-body estimation
_DOMAIN_DENSITY_KG_M3: dict[str, float] = {
    "biological": 985.0,     # approx human/organic tissue
    "environmental": 2400.0, # concrete/structural proxy
    "mechanical": 7850.0,    # steel proxy
    "product": 1200.0,       # polymer/composite proxy
}


class SimulationAgent:
    """Static mass / centre-of-mass / stability checks from a mesh.

    This is NOT a dynamic physics solver: density comes from a category
    estimate unless a sourced material density is attached, and the only
    simulation performed is Trimesh rigid-body statics on the mesh.
    """

    def _estimate_density(self, asset: UniversalAsset) -> float:
        cat = asset.identity.category.lower()
        if any(k in cat for k in ("wood", "furniture", "table", "chair")):
            return 700.0
        if any(k in cat for k in ("metal", "steel", "machine", "vehicle", "drone", "weapon")):
            return 7850.0
        if any(k in cat for k in ("leather", "cloth", "satchel", "bag")):
            return 860.0
        return _DOMAIN_DENSITY_KG_M3.get(asset.identity.domain, 1200.0)

    def run(self, asset: UniversalAsset) -> dict[str, Any]:
        mesh_uri = asset.geometry.mesh_uri
        if not mesh_uri or not Path(mesh_uri).exists():
            asset.simulation.status = "not_simulated"
            return {
                "stage": "physics_simulation",
                "executed": False,
                "reason": "No 3D mesh_uri on disk; run GeometryAgent first.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        try:
            import trimesh
        except ImportError:
            asset.simulation.status = "not_simulated"
            return {
                "stage": "physics_simulation",
                "executed": False,
                "reason": "trimesh not installed in container.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        mesh = trimesh.load(mesh_uri, force="mesh")
        if not mesh.is_watertight:
            asset.simulation.status = "failed"
            return {
                "stage": "physics_simulation",
                "executed": True,
                "passed": False,
                "reason": "Mesh is not watertight; cannot compute closed-volume mass properties.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        density = self._estimate_density(asset)
        mesh.density = density
        volume_m3 = float(mesh.volume)
        mass_kg = float(mesh.mass)
        com = [round(float(x), 4) for x in mesh.center_mass]
        extents = [round(float(x), 4) for x in mesh.extents]

        # Static tipping stability proxy: min horizontal half-width / CoM height above base
        min_z = float(mesh.bounds[0][2])
        com_height = max(1e-4, float(mesh.center_mass[2]) - min_z)
        min_half_base = min(float(mesh.extents[0]), float(mesh.extents[1])) / 2.0
        stability_ratio = round(min_half_base / com_height, 3)

        report: dict[str, Any] = {
            "stage": "physics_simulation",
            "executed": True,
            "checks_only": True,
            "solver": "trimesh_rigid_body_static",
            "density_kg_m3": density,
            "volume_m3": round(volume_m3, 6),
            "mass_kg": round(mass_kg, 3),
            "center_of_mass_m": com,
            "extents_m": extents,
            "static_stability_ratio": stability_ratio,
            "stable_standing": stability_ratio >= 0.25,
            "gravity_m_s2": 9.81,
            "weight_n": round(mass_kg * 9.81, 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        asset.simulation.status = "completed"
        asset.simulation.mass_kg = round(mass_kg, 3)
        asset.simulation.density_kg_m3 = density
        asset.simulation.solver = "trimesh_rigid_body_static"
        asset.simulation.validation_status = "passed" if report["stable_standing"] else "warning"
        asset.simulation.parameters = {
            **asset.simulation.parameters,
            "density_source": "category_estimate",
            "solver_kind": "static_checks_only",
            "volume_m3": report["volume_m3"],
            "weight_n": report["weight_n"],
            "center_of_mass_m": report["center_of_mass_m"],
            "extents_m": report["extents_m"],
            "static_stability_ratio": report["static_stability_ratio"],
            "stable_standing": report["stable_standing"],
        }
        return report
