from __future__ import annotations

import pytest

from previs.agents.evidence_resolver import (
    create_evidence_from_upload,
    extract_properties_from_text,
    normalise_unit,
    resolve_property_conflicts,
)
from previs.domain.models.evidence import TrackedProperty


def test_unit_normalisation():
    value, unit = normalise_unit(150, "cm")
    assert unit == "m" and abs(value - 1.5) < 1e-9
    value, unit = normalise_unit(10, "lb")
    assert unit == "kg" and abs(value - 4.5359237) < 1e-6
    value, unit = normalise_unit(2, "ft")
    assert abs(value - 0.6096) < 1e-9


def test_datasheet_extraction_with_spans():
    text = "The unit height is 180 cm and it weighs 12 kg. Width: 60 cm."
    props = extract_properties_from_text(text, source_type="datasheet", evidence_ref="src_x", asset_id="AST_X")
    by_name = {p.name: p for p in props}
    assert by_name["height_m"].value == 1.8
    assert by_name["height_m"].unit == "m"
    assert by_name["height_m"].source_span is not None
    assert text[by_name["height_m"].source_span["start_char"]:by_name["height_m"].source_span["end_char"]].lower().startswith("height")
    assert by_name["mass_kg"].value == 12.0


def _prop(pid: str, value: float, unit: str, confidence: float) -> TrackedProperty:
    return TrackedProperty(
        property_id=pid,
        name="height_m",
        value=value,
        unit=unit,
        provenance="sourced",
        confidence=confidence,
        method="test",
        evidence_refs=[f"src_{pid}"],
    )


def test_agreeing_sources_weighted_mean_no_conflict():
    resolved, conflict = resolve_property_conflicts([_prop("a", 180, "cm", 0.9), _prop("b", 1.79, "m", 0.8)])
    assert conflict is None
    assert resolved is not None and abs(float(resolved.value) - 1.795) < 0.01
    assert resolved.unit == "m"


def test_disagreeing_sources_create_reviewable_conflict():
    resolved, conflict = resolve_property_conflicts([_prop("a", 1.80, "m", 0.9), _prop("b", 2.60, "m", 0.4)])
    assert conflict is not None
    assert conflict.needs_human_review is True
    assert resolved is not None and "CONFLICT" in (resolved.resolution_note or "")


def test_upload_evidence_hashes_content():
    ev = create_evidence_from_upload("datasheet.pdf", b"%PDF-fake-content", content_type="application/pdf")
    assert ev.source_hash and len(ev.source_hash) == 64
    assert ev.byte_length == len(b"%PDF-fake-content")
    assert ev.source_type == "user_input"


def test_invalid_url_rejected():
    with pytest.raises(ValueError):
        from previs.agents.evidence_resolver import create_evidence_from_url

        create_evidence_from_url("file:///etc/passwd")
