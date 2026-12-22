from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from previs.agents.domain.densities import lookup_sourced_density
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

    This is NOT a dynamic physics solver (no time integration, contact
    dynamics or deformation). Checks performed: watertight mass
    properties, tip-over angle + stability class, planar ground contact
    of the base, and degenerate-face detection. Density comes from a
    sourced/measured property when present, else the bundled sourced
    material table (domain/densities.py), else a labelled category
    estimate — and the report always states which.
    """

    def _sourced_density(self, asset: UniversalAsset) -> float | None:
        for material in asset.materials or []:
            props = material.measured_or_reference_properties or {}
            for key in ("density_kg_m3", "density"):
                raw = props.get(key)
                if isinstance(raw, (int, float)) and float(raw) > 0:
                    return float(raw)
        for prop in asset.properties or []:
            if "density" in (prop.name or "").lower() and prop.provenance in ("measured", "sourced"):
                if isinstance(prop.value, (int, float)) and float(prop.value) > 0:
                    return float(prop.value)
        return None

    def _table_density(self, asset: UniversalAsset) -> tuple[float, str] | None:
        """Bundled sourced-table density by material name, then category."""
        for material in asset.materials or []:
            hit = lookup_sourced_density(material.physical_material or "")
            if hit:
                return hit[0], f"sourced_table:{hit[1]}"
        hit = lookup_sourced_density(asset.identity.category or "")
        if hit:
            return hit[0], f"sourced_table:{hit[1]}"
        return None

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

        mesh: Any = trimesh.load(mesh_uri, force="mesh")
        if not mesh.is_watertight:
            asset.simulation.status = "failed"
            return {
                "stage": "physics_simulation",
                "executed": True,
                "passed": False,
                "reason": "Mesh is not watertight; cannot compute closed-volume mass properties.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        sourced_prop = self._sourced_density(asset)
        table_hit = None if sourced_prop is not None else self._table_density(asset)
        if sourced_prop is not None:
            density = sourced_prop
            density_source = "sourced_property"
        elif table_hit is not None:
            density, density_source = table_hit
        else:
            density = self._estimate_density(asset)
            density_source = "category_estimate"
        mesh.density = density
        volume_m3 = float(mesh.volume)
        mass_kg = float(mesh.mass)
        com = [round(float(x), 4) for x in mesh.center_mass]
        extents = [round(float(x), 4) for x in mesh.extents]

        # Static tipping stability: min horizontal half-width / CoM height.
        import math

        min_z = float(mesh.bounds[0][2])
        com_height = max(1e-4, float(mesh.center_mass[2]) - min_z)
        min_half_base = min(float(mesh.extents[0]), float(mesh.extents[1])) / 2.0
        stability_ratio = round(min_half_base / com_height, 3)
        tip_over_angle_deg = round(math.degrees(math.atan2(min_half_base, com_height)), 2)
        if stability_ratio >= 0.5:
            stability_class = "stable"
        elif stability_ratio >= 0.25:
            stability_class = "marginal"
        else:
            stability_class = "unstable"

        # Ground contact: fraction of base vertices lying on the bottom plane.
        try:
            verts = mesh.vertices
            bottom_band = float(mesh.extents[2]) * 0.01 + 1e-9
            bottom = verts[verts[:, 2] <= min_z + bottom_band]
            contact_fraction = round(float(len(bottom)) / max(1, len(verts)), 4)
        except Exception:
            contact_fraction = 0.0
        ground_contact_ok = contact_fraction > 0.01

        # Degenerate faces (zero-area) — self-intersection proxy alongside
        # watertight/winding checks above.
        try:
            degenerate_faces = int(sum(1 for a in mesh.area_faces if float(a) <= 0))
        except Exception:
            degenerate_faces = -1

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
            "tip_over_angle_deg": tip_over_angle_deg,
            "stability_class": stability_class,
            "ground_contact_fraction": contact_fraction,
            "ground_contact_ok": ground_contact_ok,
            "ground_penetration_m": 0.0,
            "placement_assumption": "mesh placed standing on its bounding-box base plane",
            "degenerate_faces": degenerate_faces,
            "density_source": density_source,
            "checks": [
                {"name": "watertight", "passed": True},
                {"name": "tipping_stability", "passed": stability_ratio >= 0.25},
                {"name": "ground_contact", "passed": ground_contact_ok},
                {"name": "no_degenerate_faces", "passed": degenerate_faces == 0},
            ],
            "gravity_m_s2": 9.81,
            "weight_n": round(mass_kg * 9.81, 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        asset.simulation.status = "completed"
        asset.simulation.mass_kg = round(mass_kg, 3)
        asset.simulation.density_kg_m3 = density
        asset.simulation.solver = "trimesh_rigid_body_static"
        _all_ok = bool(report["stable_standing"] and ground_contact_ok and degenerate_faces == 0)
        asset.simulation.validation_status = "passed" if _all_ok else "warning"
        asset.simulation.parameters = {
            **asset.simulation.parameters,
            "density_source": density_source,
            "solver_kind": "static_checks_tipover_contact",
            "tip_over_angle_deg": tip_over_angle_deg,
            "stability_class": stability_class,
            "ground_contact_fraction": contact_fraction,
            "ground_contact_ok": ground_contact_ok,
            "degenerate_faces": degenerate_faces,
            "volume_m3": report["volume_m3"],
            "weight_n": report["weight_n"],
            "center_of_mass_m": report["center_of_mass_m"],
            "extents_m": report["extents_m"],
            "static_stability_ratio": report["static_stability_ratio"],
            "stable_standing": report["stable_standing"],
        }
        return report
