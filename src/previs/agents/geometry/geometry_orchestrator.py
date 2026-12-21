from __future__ import annotations

from typing import Any

from previs.agents.geometry.geometry_accuracy_agent import GeometryAccuracyAgent
from previs.agents.geometry.image_to_3d_agent import ImageTo3DAgent
from previs.agents.geometry.mesh_refinement_agent import MeshRefinementAgent
from previs.agents.geometry.mesh_repair_agent import MeshRepairAgent
from previs.agents.geometry.topology_validation_agent import TopologyValidationAgent
from previs.agents.geometry.uv_mapping_agent import UVMappingAgent
from previs.agents.measurements.units import to_meters


class GeometryOrchestrator:
    """Runs the staged 3D reconstruction & validation pipeline with strict SI unit conversion."""

    def __init__(self) -> None:
        self.image_to_3d = ImageTo3DAgent()
        self.repair = MeshRepairAgent()
        self.refine = MeshRefinementAgent()
        self.uv = UVMappingAgent()
        self.topology = TopologyValidationAgent()
        self.accuracy = GeometryAccuracyAgent()

    def plan_and_validate(
        self,
        asset_id: str,
        target_dims: list[float],
        unit: str = "m",
        mesh_path: str | None = None,
    ) -> dict[str, Any]:
        target_m = [to_meters(v, unit) for v in target_dims]
        result: dict[str, Any] = {
            "asset_id": asset_id,
            "target_extents_m": [round(v, 6) for v in target_m],
            "original_unit": unit,
            "image_to_3d": self.image_to_3d.run(asset_id),
            "repair": self.repair.run(asset_id),
            "refine": self.refine.run(asset_id),
            "uv": self.uv.run(asset_id),
        }
        if mesh_path:
            topo = self.topology.validate(mesh_path)
            result["topology"] = topo
            if topo.get("extents_m"):
                result["accuracy"] = self.accuracy.check(topo["extents_m"], target_m)
        return result
