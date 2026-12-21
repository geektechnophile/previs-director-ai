"""Evidence and validation models.

These value objects record *where a claim came from* (evidence sources,
tracked properties) and *how it was checked* (validation reports). They are
deliberately permissive on load (``extra="allow"``) so bibles persisted by
older/full schema versions can still be read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EvidenceSourceType = Literal[
    "screenplay",
    "datasheet",
    "external_reference",
    "photo",
    "scan",
    "blueprint",
    "other",
]

SOURCE_TYPES: frozenset[str] = frozenset(
    {
        "screenplay",
        "datasheet",
        "external_reference",
        "photo",
        "scan",
        "blueprint",
        "other",
    }
)

Provenance = Literal[
    "measured",
    "sourced",
    "source_verified",
    "inferred",
    "estimated",
    "unknown",
]

PROVENANCE_VALUES: frozenset[str] = frozenset(
    {"measured", "sourced", "source_verified", "inferred", "estimated", "unknown"}
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class EvidenceSource(BaseModel):
    """A verifiable source attached to an asset (script line, datasheet, scan, ...)."""

    model_config = ConfigDict(extra="allow")

    source_id: str
    source_type: EvidenceSourceType = "other"
    uri: str = ""
    captured_at: str | None = None
    authority: str = "unknown"
    license: str = "unknown"
    notes: str = ""
    supports_property_ids: list[str] = Field(default_factory=list)

    @field_validator("source_type", mode="before")
    @classmethod
    def _normalise_source_type(cls, value: Any) -> Any:
        if isinstance(value, str) and value not in SOURCE_TYPES:
            return "other"
        return value


class TrackedProperty(BaseModel):
    """A single property claim with explicit provenance and evidence refs."""

    model_config = ConfigDict(extra="allow")

    property_id: str
    name: str
    value: Any = None
    provenance: Provenance = "unknown"
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    method: str = ""
    evidence_refs: list[str] = Field(default_factory=list)

    @field_validator("provenance", mode="before")
    @classmethod
    def _normalise_provenance(cls, value: Any) -> Any:
        if isinstance(value, str) and value not in PROVENANCE_VALUES:
            return "unknown"
        return value


class ValidationReport(BaseModel):
    """Result of one validation gate run against an asset."""

    model_config = ConfigDict(extra="allow")

    gate: str
    metric: str
    value: Any = None
    threshold: Any = None
    passed: bool = False
    method: str = ""
    defects: list[str] = Field(default_factory=list)
    validated_at: str = Field(default_factory=_utc_now_iso)


__all__ = [
    "SOURCE_TYPES",
    "PROVENANCE_VALUES",
    "EvidenceSource",
    "EvidenceSourceType",
    "Provenance",
    "TrackedProperty",
    "ValidationReport",
]
