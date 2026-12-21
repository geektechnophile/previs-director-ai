from __future__ import annotations

import hashlib
import re
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from previs.agents.measurements.units import to_kg, to_meters
from previs.domain.models.asset import UniversalAsset
from previs.domain.models.evidence import (
    EvidenceSource,
    Property,
    PropertyConflict,
    TrackedProperty,
)

AUTHORITY_SCORES: dict[str, float] = {
    "datasheet": 0.95,
    "standard": 0.92,
    "government": 0.90,
    "institution": 0.85,
    "user_input": 0.80,
    "photo": 0.75,
    "scan": 0.75,
    "blueprint": 0.85,
    "screenplay": 0.72,
    "web": 0.60,
    "retailer": 0.55,
    "unknown": 0.35,
}

_LENGTH_UNITS = {"m", "cm", "mm", "km", "in", "inch", "inches", "ft", "foot", "feet", "meter", "meters", "metre", "metres", "centimeter", "centimeters", "centimetre", "centimetres", "millimeter", "millimeters", "millimetre", "millimetres"}
_MASS_UNITS = {"kg", "g", "lb", "lbs", "kilogram", "kilograms", "gram", "grams", "pound", "pounds"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def normalise_unit(value: float, unit: str) -> tuple[float, str]:
    """Normalise a length/mass value to metres/kilograms."""

    key = str(unit or "m").strip().lower()
    if key in _LENGTH_UNITS:
        return to_meters(float(value), key), "m"
    if key in _MASS_UNITS:
        return to_kg(float(value), "kg" if key.startswith("kilo") else key), "kg"
    return float(value), str(unit or "")


def _authority_for(source_type: str, url: str = "") -> float:
    if source_type in AUTHORITY_SCORES:
        return AUTHORITY_SCORES[source_type]
    host = (urlparse(url).netloc or "").lower()
    if host.endswith(".gov") or ".gov." in host:
        return AUTHORITY_SCORES["government"]
    if host.endswith(".edu") or ".edu." in host:
        return AUTHORITY_SCORES["institution"]
    return AUTHORITY_SCORES["unknown"]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_evidence_from_upload(
    filename: str,
    data: bytes,
    *,
    content_type: str | None = None,
    licence: str | None = None,
    source_type: str = "user_input",
    notes: str = "",
) -> EvidenceSource:
    """Create a content-addressed evidence record from uploaded bytes."""

    safe_name = Path(filename or "upload").name
    allowed = {"photo", "scan", "blueprint", "datasheet", "standard", "screenplay", "user_input", "web"}
    stype = source_type if source_type in allowed else "user_input"
    digest = _sha256_bytes(data)
    return EvidenceSource(
        source_id=f"src_{digest[:12]}",
        source_type=stype,  # type: ignore[arg-type]
        uri=f"upload://{safe_name}",
        source_hash=digest,
        byte_length=len(data),
        mime_type=content_type or "application/octet-stream",
        license=licence or "unknown",
        authority="user_supplied",
        fetched_at=_now(),
        notes=notes or "User-uploaded evidence bytes; hash computed locally.",
    )


def create_evidence_from_url(
    url: str,
    *,
    title: str | None = None,
    source_type: str = "web",
    licence: str | None = None,
    fetch: bool = False,
    max_bytes: int = 2_000_000,
) -> EvidenceSource:
    """Create URL evidence metadata; optionally fetch (bounded) for hashing."""

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Evidence URL must be an absolute http(s) URL")
    allowed = {"photo", "scan", "blueprint", "datasheet", "standard", "screenplay", "user_input", "web"}
    stype = source_type if source_type in allowed else "web"
    ev = EvidenceSource(
        source_id=f"src_url_{_sha256_bytes(url.encode())[:12]}",
        source_type=stype,  # type: ignore[arg-type]
        uri=url,
        final_url=url,
        license=licence or "unknown",
        authority="url_metadata",
        fetched_at=_now() if fetch else None,
        notes="URL metadata recorded; content not fetched." if not fetch else "URL fetched for hashing.",
    )
    if fetch:
        req = urllib.request.Request(url, headers={"User-Agent": "previs-director-ai/0.1 evidence-fetcher"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError(f"Evidence URL exceeded {max_bytes} byte limit")
            ev.final_url = resp.geturl()
            ev.mime_type = resp.headers.get_content_type()
            ev.source_hash = _sha256_bytes(data)
            ev.byte_length = len(data)
            ev.fetched_at = _now()
    if title:
        ev.notes = f"{title}. {ev.notes or ''}".strip()
    return ev


def extract_properties_from_text(
    text: str,
    *,
    source_type: str = "datasheet",
    evidence_ref: str | None = None,
    asset_id: str = "asset",
) -> list[TrackedProperty]:
    """Extract explicit dimension/mass statements from datasheet-like text.

    Deliberately narrow and reviewable: recognises
    ``height/length/width/depth/mass/weight <number> <unit>`` patterns and
    records the source span of every match.
    """

    properties: list[TrackedProperty] = []
    patterns = {
        "height_m": r"\bheight\s*(?:is|:|=)?\s*(\d+(?:\.\d+)?)\s*(cm|mm|m|in|inches|ft|feet)\b",
        "length_m": r"\b(?:length|long)\s*(?:is|:|=)?\s*(\d+(?:\.\d+)?)\s*(cm|mm|m|in|inches|ft|feet)\b",
        "width_m": r"\bwidth\s*(?:is|:|=)?\s*(\d+(?:\.\d+)?)\s*(cm|mm|m|in|inches|ft|feet)\b",
        "depth_m": r"\bdepth\s*(?:is|:|=)?\s*(\d+(?:\.\d+)?)\s*(cm|mm|m|in|inches|ft|feet)\b",
        "mass_kg": r"\b(?:mass|weight|weighs)\s*(?:is|:|=)?\s*(\d+(?:\.\d+)?)\s*(kg|g|lb|pounds)\b",
    }
    confidence = min(0.96, _authority_for(source_type))
    for prop_name, pattern in patterns.items():
        match = re.search(pattern, text or "", re.IGNORECASE)
        if not match:
            continue
        raw_value = float(match.group(1))
        raw_unit = match.group(2)
        value, unit = normalise_unit(raw_value, raw_unit)
        properties.append(
            TrackedProperty(
                property_id=f"prop_{asset_id}_{prop_name}",
                name=prop_name,
                value=value,
                unit=unit,
                provenance="sourced",
                confidence=confidence,
                method="regex_dimension_extract_v1",
                evidence_refs=[evidence_ref] if evidence_ref else [],
                source_span={"start_char": match.start(), "end_char": match.end(), "text": match.group(0)},
                resolution_note=f"Extracted '{match.group(0)}' and normalised {raw_value} {raw_unit} -> {value:.6g} {unit}. Human review recommended.",
            )
        )
    return properties


def resolve_property_conflicts(
    properties: list[TrackedProperty],
    *,
    agreement_tolerance: float = 0.05,
) -> tuple[TrackedProperty | None, PropertyConflict | None]:
    """Resolve competing values for one property name.

    Values are unit-normalised first. Agreement within tolerance returns a
    confidence-weighted mean. Disagreement creates a reviewable conflict
    whose recommended value is weighted, but which remains flagged for
    human confirmation.
    """

    if not properties:
        return None, None
    normalised: list[TrackedProperty] = []
    for prop in properties:
        clone = prop.model_copy(deep=True)
        if isinstance(clone.value, (int, float)):
            value, unit = normalise_unit(float(clone.value), str(clone.unit or ""))
            clone.value = value
            clone.unit = unit
        normalised.append(clone)
    numeric = [p for p in normalised if isinstance(p.value, (int, float))]
    if not numeric:
        best = normalised[0]
        return best, None
    values = [float(p.value) for p in numeric]
    weights = [max(0.01, float(p.confidence)) for p in numeric]
    weighted = sum(v * w for v, w in zip(values, weights)) / sum(weights)
    spread = (max(values) - min(values)) / max(weighted, 1e-9) if weighted else 0.0
    best = max(numeric, key=lambda p: float(p.confidence))
    if spread <= agreement_tolerance or len(numeric) == 1:
        resolved = best.model_copy(deep=True)
        resolved.value = weighted
        resolved.confidence = min(0.98, max(p.confidence for p in numeric) + 0.03)
        refs = sorted({ref for p in numeric for ref in p.evidence_refs})
        resolved.evidence_refs = refs
        resolved.resolution_note = f"Weighted agreement across {len(numeric)} source(s); spread {spread:.2%}. Values used: {values}."
        return resolved, None
    conflict = PropertyConflict(
        property_name=str(numeric[0].name),
        candidates=numeric,
        recommended_value=weighted,
        recommended_unit=str(numeric[0].unit),
        resolution_strategy="authority_confidence_weighted_mean_requires_human_review",
        needs_human_review=True,
        rationale=f"Spread {spread:.1%} exceeds {agreement_tolerance:.0%} tolerance; values={values}; methods={[p.method for p in numeric]}.",
    )
    recommended = best.model_copy(deep=True)
    recommended.value = weighted
    recommended.resolution_note = "CONFLICT: weighted recommendation only; human must confirm before approval. " + conflict.rationale
    return recommended, conflict


def resolve_asset_evidence(asset: UniversalAsset, evidence: list[EvidenceSource]) -> dict[str, Any]:
    """Attach evidence to an asset, resolving its properties in place.

    Existing asset properties participate in resolution; unresolved
    disagreements are recorded on ``asset.conflicts`` and in
    ``unknown_parameters`` so the approval gate can block until a human
    confirms or waives them.
    """

    for ev in evidence:
        if ev not in asset.evidence:
            asset.evidence.append(ev)
    grouped: dict[str, list[TrackedProperty]] = {}
    for prop in asset.properties:
        if prop.name == "extracted_mention":
            continue
        grouped.setdefault(str(prop.name), []).append(prop)
    resolved_props: list[TrackedProperty] = []
    conflicts: list[PropertyConflict] = []
    for _name, props in grouped.items():
        resolved, conflict = resolve_property_conflicts(props)
        if resolved is not None:
            resolved_props.append(resolved)
        if conflict is not None:
            conflicts.append(conflict)
            note = f"Property conflict on '{_name}': values={[p.value for p in conflict.candidates]}; human review required."
            if note not in asset.identity.unknown_parameters:
                asset.identity.unknown_parameters.append(note)
    mentions = [p for p in asset.properties if p.name == "extracted_mention"]
    asset.properties = mentions + resolved_props
    asset.conflicts = conflicts
    return {"resolved_properties": len(resolved_props), "conflicts": [c.model_dump(mode="json") for c in conflicts]}


# Alias matching the earlier draft API name.
PropertyType = TrackedProperty
__all__ = [
    "AUTHORITY_SCORES",
    "Property",
    "PropertyConflict",
    "TrackedProperty",
    "create_evidence_from_upload",
    "create_evidence_from_url",
    "extract_properties_from_text",
    "normalise_unit",
    "resolve_asset_evidence",
    "resolve_property_conflicts",
]
