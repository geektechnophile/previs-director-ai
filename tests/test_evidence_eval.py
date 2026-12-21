"""Evidence resolution accuracy eval (roadmap item 14).

Labelled cases: agreeing sources across units must resolve without a
conflict; disagreeing sources must produce a reviewable conflict; the
confidence-weighted result must favour the higher-authority source.
Accuracy = correct outcomes / labelled cases (budget in
docs/evaluation.md).
"""

from __future__ import annotations

from previs.agents.evidence_resolver import (
    extract_properties_from_text,
    resolve_property_conflicts,
)
from previs.domain.models.evidence import TrackedProperty


def _prop(pid: str, name: str, value: float, unit: str, confidence: float) -> TrackedProperty:
    return TrackedProperty(
        property_id=pid,
        name=name,
        value=value,
        unit=unit,
        provenance="sourced",
        confidence=confidence,
        method="eval",
        evidence_refs=[f"src_{pid}"],
    )


def _case_agree_ft_cm():
    resolved, conflict = resolve_property_conflicts(
        [_prop("a", "height_m", 6, "ft", 0.9), _prop("b", "height_m", 183, "cm", 0.8)]
    )
    ok = conflict is None and resolved is not None and abs(float(resolved.value) - 1.829) < 0.01
    return ok


def _case_conflict_cross_unit():
    resolved, conflict = resolve_property_conflicts(
        [_prop("a", "height_m", 6, "ft", 0.9), _prop("b", "height_m", 2.60, "m", 0.8)]
    )
    ok = conflict is not None and conflict.needs_human_review is True
    return ok


def _case_weight_agree_lb_kg():
    resolved, conflict = resolve_property_conflicts(
        [_prop("a", "mass_kg", 10, "lb", 0.9), _prop("b", "mass_kg", 4.5, "kg", 0.8)]
    )
    ok = conflict is None and resolved is not None and abs(float(resolved.value) - 4.52) < 0.02
    return ok


def _case_weighted_towards_confident_source():
    resolved, conflict = resolve_property_conflicts(
        [_prop("a", "height_m", 1.80, "m", 0.95), _prop("b", "height_m", 1.82, "m", 0.30)]
    )
    ok = (
        conflict is None
        and resolved is not None
        and 1.80 < float(resolved.value) < 1.81  # weighted mean pulled to the confident source
    )
    return ok


def _case_datasheet_ft_extraction():
    props = extract_properties_from_text(
        "The unit height is 6 ft and it weighs 10 lb.",
        source_type="datasheet",
        evidence_ref="src_eval",
        asset_id="AST_EVAL",
    )
    by_name = {p.name: p for p in props}
    ok = (
        "height_m" in by_name
        and abs(float(by_name["height_m"].value) - 1.8288) < 1e-6
        and "mass_kg" in by_name
        and abs(float(by_name["mass_kg"].value) - 4.5359237) < 1e-6
        and by_name["height_m"].source_span is not None
    )
    return ok


def test_evidence_resolution_accuracy():
    cases = [
        _case_agree_ft_cm,
        _case_conflict_cross_unit,
        _case_weight_agree_lb_kg,
        _case_weighted_towards_confident_source,
        _case_datasheet_ft_extraction,
    ]
    results = [case() for case in cases]
    accuracy = sum(results) / len(results)
    assert accuracy == 1.0, f"evidence resolution accuracy {accuracy:.2f}; results={results}"
