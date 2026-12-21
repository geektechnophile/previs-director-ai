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
    validated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    validator_version: str = "1.0.0"
