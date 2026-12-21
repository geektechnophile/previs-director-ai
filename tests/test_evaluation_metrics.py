"""Evaluation-metrics consistency (roadmap item 20).

Recomputes the headline metrics from the labelled eval helpers and asserts
they match the values published in docs/evaluation.md, so the doc cannot
drift from reality. Also proves the verify_claims gate fails when a
published measured value regresses below its threshold.
"""

from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path

from previs.services.capabilities import (
    check_evaluation_metrics,
    parse_evaluation_metrics,
)

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tests" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _doc_metrics() -> dict:
    return parse_evaluation_metrics((ROOT / "docs" / "evaluation.md").read_text(encoding="utf-8"))


def _assert_close(doc: dict, name: str, recomputed: float, cases: int) -> None:
    spec = doc[name]
    assert abs(float(spec["measured"]) - recomputed) < 1e-9, (
        f"{name}: doc measured={spec['measured']} recomputed={recomputed}"
    )
    assert int(spec["cases"]) == cases, f"{name}: doc cases={spec['cases']} recomputed={cases}"


def test_published_metrics_match_recomputed_values():
    doc = _doc_metrics()

    # Critic (item 10): agreement + false-pass over the labelled set.
    critic_mod = _load("test_critic_labelled_eval")
    from previs.agents.workers import VisualCriticWorker

    with tempfile.TemporaryDirectory() as td:
        cases = critic_mod._labelled_cases(Path(td))
        worker = VisualCriticWorker()
        correct = 0
        false_passes = 0
        defective = 0
        for _name, (path, good) in cases.items():
            passed = worker.evaluate(path).passed
            if passed == good:
                correct += 1
            if not good:
                defective += 1
                if passed:
                    false_passes += 1
    _assert_close(doc, "critic_human_agreement", correct / len(cases), len(cases))
    _assert_close(doc, "critic_false_pass_rate", false_passes / defective, defective)

    # Extraction corpus (item 11).
    extraction = _load("test_extraction_corpus_eval")._evaluate()
    _assert_close(doc, "extraction_character_precision", extraction["character_precision"], 5)
    _assert_close(doc, "extraction_character_recall", extraction["character_recall"], 5)
    _assert_close(doc, "extraction_location_precision", extraction["location_precision"], 4)
    _assert_close(doc, "extraction_location_recall", extraction["location_recall"], 4)
    _assert_close(doc, "extraction_prop_recall", extraction["prop_recall"], 9)
    _assert_close(doc, "extraction_dialogue_attribution", extraction["dialogue_attribution"], 3)
    _assert_close(doc, "extraction_merge_correctness", 1.0 if extraction["merge_ok"] else 0.0, 1)

    # Camera routing (item 13).
    cam = _load("test_camera_routing_eval")
    from previs.agents.camera_angle_router import classify_camera_angle
    from previs.agents.workers import derive_camera_fields

    cam_correct = 0
    cam_total = 0
    for cue, framing, lens, elevation, movement in cam.DERIVE_CASES:
        got = derive_camera_fields(cue, "")
        cam_total += 1
        if (
            got["framing"] == framing
            and got["lens_mm"] == lens
            and got["elevation_deg"] == elevation
            and got["movement"] == movement
        ):
            cam_correct += 1
    for text, expected in cam.ANGLE_CASES:
        cam_total += 1
        if classify_camera_angle(text) == expected:
            cam_correct += 1
    _assert_close(doc, "camera_routing_accuracy", cam_correct / cam_total, cam_total)

    # Evidence resolution (item 14).
    ev = _load("test_evidence_eval")
    ev_cases = [
        ev._case_agree_ft_cm,
        ev._case_conflict_cross_unit,
        ev._case_weight_agree_lb_kg,
        ev._case_weighted_towards_confident_source,
        ev._case_datasheet_ft_extraction,
    ]
    ev_results = [fn() for fn in ev_cases]
    _assert_close(doc, "evidence_resolution_accuracy", sum(ev_results) / len(ev_results), len(ev_results))

    # Parser goldens (item 12): case count = number of golden test functions;
    # the pass/fail itself is enforced by running those tests.
    golden_text = (ROOT / "tests" / "test_parser_goldens.py").read_text(encoding="utf-8")
    golden_count = golden_text.count("\ndef test_") + (1 if golden_text.startswith("def test_") else 0)
    assert int(doc["parser_golden_pass_rate"]["cases"]) == golden_count


def test_verify_claims_gate_catches_metric_regression():
    doc = _doc_metrics()
    assert check_evaluation_metrics(doc, ROOT) == []

    regressed = {k: dict(v) for k, v in doc.items()}
    regressed["extraction_prop_recall"]["measured"] = 0.1  # below 0.5 threshold
    issues = check_evaluation_metrics(regressed, ROOT)
    assert any("extraction_prop_recall" in i and "regressed" in i for i in issues), issues

    broken_ref = {k: dict(v) for k, v in doc.items()}
    broken_ref["camera_routing_accuracy"]["test"] = "tests/does_not_exist.py"
    issues = check_evaluation_metrics(broken_ref, ROOT)
    assert any("camera_routing_accuracy" in i and "missing" in i for i in issues), issues
