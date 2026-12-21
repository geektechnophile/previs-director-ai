"""Asset domain models: the Asset Bible and everything an asset carries.

An :class:`UniversalAsset` is the unit of work for Phase 1 (asset bible):
identity, evidence, tracked properties, materials, components, artefacts,
geometry, simulation state, domain-specialist output and validation reports.

Unknown enum values coming from LLMs or external references are normalised
to ``"other"``/``"real_world"`` instead of failing the whole extraction, and
models accept (and preserve) extra fields so persisted bibles written by a
newer schema version remain readable.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from previs.domain.models.evidence import (
    EvidenceSource,
    TrackedProperty,
    ValidationReport,
)

AssetDomain = Literal[
    "biological",
    "non_biological",
    "environmental",
    "fictional_conceptual",
    "other",
]

ASSET_DOMAINS: frozenset[str] = frozenset(
    {"biological", "non_biological", "environmental", "fictional_conceptual", "other"}
)

RealWorldOrFictional = Literal["real_world", "fictional", "hybrid"]

REAL_WORLD_OR_FICTIONAL: frozenset[str] = frozenset({"real_world", "fictional", "hybrid"})

AssetStatus = Literal["draft", "generated", "placeholder", "failed", "approved"]

ArtefactKind = Literal["image", "mesh", "document", "other"]

ARTEFACT_KINDS: frozenset[str] = frozenset({"image", "mesh", "document", "other"})


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class SceneOccurrence(BaseModel):
    model_config = ConfigDict(extra="allow")

    scene_id: str
    context_note: str = ""


class AssetIdentity(BaseModel):
    model_config = ConfigDict(extra="allow")

    asset_id: str
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    domain: AssetDomain = "other"
    category: str = "generic"
    real_world_or_fictional: RealWorldOrFictional = "real_world"
    scene_occurrences: list[SceneOccurrence] = Field(default_factory=list)
    unknown_parameters: list[str] = Field(default_factory=list)

    @field_validator("domain", mode="before")
    @classmethod
    def _normalise_domain(cls, value: Any) -> Any:
        if isinstance(value, str) and value not in ASSET_DOMAINS:
            return "other"
        return value

    @field_validator("real_world_or_fictional", mode="before")
    @classmethod
    def _normalise_reality(cls, value: Any) -> Any:
        if isinstance(value, str) and value not in REAL_WORLD_OR_FICTIONAL:
            return "real_world"
        return value


class MaterialAsset(BaseModel):
    """A PBR material definition attached to an asset."""

    model_config = ConfigDict(extra="allow")

    material_id: str
    physical_material: str = "unspecified_matte"
    base_color: str = "#808080"
    roughness: float = Field(default=0.65, ge=0.0, le=1.0)
    metallic: float = Field(default=0.0, ge=0.0, le=1.0)
    maps: dict[str, str] = Field(default_factory=dict)


class AssetComponent(BaseModel):
    """One node in an asset's structural component hierarchy."""

    model_config = ConfigDict(extra="allow")

    component_id: str
    parent_id: str | None = None
    name: str = ""
    kind: str = ""


class ArtefactRecord(BaseModel):
    """A generated file (image, mesh, ...) plus its provenance metadata."""

    model_config = ConfigDict(extra="allow")

    artefact_id: str
    kind: ArtefactKind = "other"
    format: str = ""
    uri: str = ""
    checksum_sha256: str | None = None
    model_id: str | None = None
    adapter_name: str | None = None
    is_placeholder: bool = False
    revision: int = 1
    generation_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("kind", mode="before")
    @classmethod
    def _normalise_kind(cls, value: Any) -> Any:
        if isinstance(value, str) and value not in ARTEFACT_KINDS:
            return "other"
        return value


class GeometrySpec(BaseModel):
    """Dimensional and mesh state for an asset.

    ``dimensions`` maps a name to either a plain number or a provenance
    entry dict (``value``/``unit``/``provenance``/``confidence``/...), see
    :class:`previs.agents.measurement.MeasurementAgent`.
    """

    model_config = ConfigDict(extra="allow")

    dimensions: dict[str, Any] = Field(default_factory=dict)
    tolerances: dict[str, float] = Field(default_factory=dict)
    topology_report: dict[str, Any] = Field(default_factory=dict)
    mesh_uri: str | None = None
    bounds: Any = None


class SimulationSpec(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: str = "not_simulated"
    mass_kg: float | None = None
    density_kg_m3: float | None = None
    solver: str = ""
    validation_status: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)


class UniversalAsset(BaseModel):
    model_config = ConfigDict(extra="allow")

    identity: AssetIdentity
    evidence: list[EvidenceSource] = Field(default_factory=list)
    properties: list[TrackedProperty] = Field(default_factory=list)
    materials: list[MaterialAsset] = Field(default_factory=list)
    components: list[AssetComponent] = Field(default_factory=list)
    artefacts: list[ArtefactRecord] = Field(default_factory=list)
    geometry: GeometrySpec = Field(default_factory=GeometrySpec)
    simulation: SimulationSpec = Field(default_factory=SimulationSpec)
    domain_spec: dict[str, Any] = Field(default_factory=dict)
    validation_reports: list[ValidationReport] = Field(default_factory=list)
    status: AssetStatus = "draft"
    reviewer_note: str = ""
    revision: int = 1
    updated_at: str = Field(default_factory=_utc_now_iso)


class AssetBible(BaseModel):
    """The approved set of assets extracted for one run."""

    model_config = ConfigDict(extra="allow")

    run_id: str
    project_id: str
    image_style: str = "storyboard"
    phase_status: str = "awaiting_asset_approval"
    assets: list[UniversalAsset] = Field(default_factory=list)
    created_at: str = Field(default_factory=_utc_now_iso)
    updated_at: str = Field(default_factory=_utc_now_iso)

    def all_approved(self) -> bool:
        return bool(self.assets) and all(asset.status == "approved" for asset in self.assets)


# Backwards-friendly aliases (the dump only ever used the names above).
Component = AssetComponent
Geometry = GeometrySpec
Simulation = SimulationSpec

__all__ = [
    "ASSET_DOMAINS",
    "EvidenceSource",
    "TrackedProperty",
    "ARTEFACT_KINDS",
    "REAL_WORLD_OR_FICTIONAL",
    "ArtefactKind",
    "ArtefactRecord",
    "AssetBible",
    "AssetComponent",
    "AssetDomain",
    "AssetIdentity",
    "AssetStatus",
    "Component",
    "Geometry",
    "GeometrySpec",
    "MaterialAsset",
    "RealWorldOrFictional",
    "SceneOccurrence",
    "Simulation",
    "SimulationSpec",
    "UniversalAsset",
]
