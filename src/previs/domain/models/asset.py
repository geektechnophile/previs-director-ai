from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from previs.domain.models.evidence import (
    EvidenceSource,
    PropertyConflict,
    TrackedProperty,
    ValidationReport,
)

AssetDomain = Literal["biological", "non_biological", "environmental", "fictional_conceptual", "other"]
AssetStatus = Literal["draft", "placeholder", "generated", "awaiting_approval", "approved", "rejected", "failed"]
ArtefactKind = Literal["image", "mesh", "cad", "texture", "rig", "animation", "simulation", "manifest"]


class SceneOccurrence(BaseModel):
    scene_id: str
    shot_id: str | None = None
    context_note: str | None = None


class AssetIdentity(BaseModel):
    asset_id: str
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    domain: AssetDomain = "other"
    category: str = "generic"
    subcategory: str = ""
    real_world_or_fictional: Literal["real_world", "fictional", "hybrid"] = "real_world"
    intended_use: str = ""
    scene_occurrences: list[SceneOccurrence] = Field(default_factory=list)
    fictional_deviations: list[str] = Field(default_factory=list)
    unknown_parameters: list[str] = Field(default_factory=list)
    description: str = ""
    source_spans: list[dict[str, Any]] = Field(default_factory=list)
    confidence: float | None = None
    mentions: int = 1


class GeometrySpec(BaseModel):
    coordinate_system: str = "right-handed Y-up"
    unit_scale: str = "1 unit = 1 meter"
    dimensions: dict[str, Any] = Field(default_factory=dict)
    tolerances: dict[str, float] = Field(default_factory=dict)
    mesh_uri: str | None = None
    point_cloud_uri: str | None = None
    topology_report: dict[str, Any] = Field(default_factory=dict)
    bounds: dict[str, list[float]] | None = None
    view_reconstruction_manifest: list[dict[str, Any]] = Field(default_factory=list)
    # "reconstructed" (image-to-3D/CAD), "proxy_box" (labelled bounding box,
    # NOT a reconstruction), or "none" (no geometry yet).
    mode: Literal["reconstructed", "proxy_box", "cad", "none", "image_to_3d"] = "none"
    source_image_uris: list[str] = Field(default_factory=list)


class ComponentNode(BaseModel):
    component_id: str
    name: str
    parent_id: str | None = None
    material_id: str | None = None
    transforms: dict[str, list[float]] = Field(default_factory=dict)
    joints: list[dict[str, Any]] = Field(default_factory=list)
    constraints: list[dict[str, Any]] = Field(default_factory=list)
    connections: list[str] = Field(default_factory=list)
    functional_role: str = ""


class MaterialAsset(BaseModel):
    material_id: str
    physical_material: str
    shader_model: str = "pbr_metallic_roughness"
    base_color: str = "#808080"
    roughness: float = Field(ge=0.0, le=1.0, default=0.5)
    metallic: float = Field(ge=0.0, le=1.0, default=0.0)
    ior: float = 1.45
    maps: dict[str, str] = Field(default_factory=dict)
    measured_or_reference_properties: dict[str, Any] = Field(default_factory=dict)


class SimulationSpec(BaseModel):
    status: Literal["not_simulated", "configured", "completed", "failed"] = "not_simulated"
    mass_kg: float | None = None
    density_kg_m3: float | None = None
    inertia_tensor: list[float] | None = None
    collision_shape: str | None = None
    boundary_conditions: dict[str, Any] = Field(default_factory=dict)
    solver: str | None = None
    timestep_s: float | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    results_uri: str | None = None
    validation_status: str = "not_simulated"


class ArtefactRecord(BaseModel):
    artefact_id: str
    kind: ArtefactKind
    format: str
    uri: str
    checksum_sha256: str
    model_id: str | None = None
    adapter_name: str | None = None
    is_placeholder: bool = False
    seed: int | None = None
    revision: int = 1
    view_name: str | None = None
    generation_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class UniversalAsset(BaseModel):
    identity: AssetIdentity
    evidence: list[EvidenceSource] = Field(default_factory=list)
    properties: list[TrackedProperty] = Field(default_factory=list)
    geometry: GeometrySpec = Field(default_factory=GeometrySpec)
    components: list[ComponentNode] = Field(default_factory=list)
    materials: list[MaterialAsset] = Field(default_factory=list)
    domain_spec: dict[str, Any] = Field(default_factory=dict)
    simulation: SimulationSpec = Field(default_factory=SimulationSpec)
    artefacts: list[ArtefactRecord] = Field(default_factory=list)
    validation_reports: list[ValidationReport] = Field(default_factory=list)
    conflicts: list[PropertyConflict] = Field(default_factory=list)
    revision_history: list[dict[str, Any]] = Field(default_factory=list)
    status: AssetStatus = "draft"
    revision: int = 1
    reviewer_note: str | None = None
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def latest_image_artefact(self) -> ArtefactRecord | None:
        imgs = [a for a in self.artefacts if a.kind == "image"]
        return imgs[-1] if imgs else None

    def gate_summary(self, stage: str | None = None) -> dict[str, bool]:
        summary: dict[str, bool] = {}
        for r in self.validation_reports:
            if stage is not None and getattr(r, "stage", None) != stage:
                continue
            summary[r.gate] = summary.get(r.gate, True) and (r.passed or r.waived)
        return summary


class AssetBible(BaseModel):
    run_id: str
    project_id: str
    screenplay_sha256: str = ""
    waivers: list[dict[str, Any]] = Field(default_factory=list)
    extractor_models: list[str] = Field(default_factory=list)
    entity_resolution: dict[str, Any] = Field(default_factory=dict)
    image_style: str = "storyboard"
    phase_status: Literal["draft", "awaiting_asset_approval", "approved", "blocked"] = "draft"
    assets: list[UniversalAsset] = Field(default_factory=list)
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def all_approved(self) -> bool:
        return bool(self.assets) and all(a.status == "approved" for a in self.assets)
