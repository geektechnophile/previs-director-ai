from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

ProvenanceType = Literal["measured", "sourced", "inferred", "estimated"]
ReviewerStatus = Literal["unreviewed", "verified", "flagged", "rejected"]


class EvidenceSource(BaseModel):
    source_id: str
    source_type: Literal["photo", "scan", "blueprint", "datasheet", "standard", "screenplay", "user_input", "web"]
    uri: str
    source_hash: str | None = None
    captured_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    authority: str = "unverified"
    license: str = "unknown"
    final_url: str | None = None
    mime_type: str | None = None
    fetched_at: str | None = None
    byte_length: int | None = None
    source_span: dict | None = None
    relevant_region: str | None = None
    notes: str | None = None
    supports_property_ids: list[str] = Field(default_factory=list)


class TrackedProperty(BaseModel):
    property_id: str
    name: str
    value: float | str | bool | dict | list | None = None
    unit: str | None = None
    provenance: ProvenanceType = "estimated"
    confidence: float = Field(ge=0.0, le=1.0, default=0.3)
    uncertainty: float | None = None
    method: str = "heuristic_estimate"
    evidence_refs: list[str] = Field(default_factory=list)
    source_span: dict | None = None
    resolution_note: str | None = None
    reviewer_status: ReviewerStatus = "unreviewed"
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ValidationReport(BaseModel):
    gate: Literal[
        "evidence", "dimensional", "geometry", "multi_view",
        "material", "domain", "physics", "export"
    ]
    metric: str
    value: float | str | bool | None = None
    threshold: float | str | bool | None = None
    passed: bool
    method: str
    reference_id: str | None = None
    defects: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    stage: Literal["draft", "render", "approval", "frame", "export"] = "approval"
    waived: bool = False
    waiver_reason: str | None = None
    validated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    validator_version: str = "1.0.0"


# Backwards-friendly alias: earlier drafts called TrackedProperty "Property".
Property = TrackedProperty


class PropertyConflict(BaseModel):
    """Two or more sourced values for one property disagree beyond tolerance."""

    property_name: str
    candidates: list[TrackedProperty] = Field(default_factory=list)
    recommended_value: float | str | bool | None = None
    recommended_unit: str | None = None
    resolution_strategy: str = "authority_confidence_weighted_mean_requires_human_review"
    needs_human_review: bool = True
    rationale: str = ""
