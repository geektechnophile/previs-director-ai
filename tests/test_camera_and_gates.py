from __future__ import annotations

from pathlib import Path

from previs.agents.asset_extractor import UniversalAssetExtractor
from previs.agents.governance_validator import validate_frame_record
from previs.agents.validation.gates import GateEngine
from previs.agents.workers import VisualCriticWorker
from previs.domain.models.asset import UniversalAsset


def _first_asset() -> UniversalAsset:
    script = "INT. LAB - DAY\nMARA stands by a wooden table.\n\nMARA\nReady.\n"
    assets = UniversalAssetExtractor().extract(script)
    assert assets
    return assets[0]


def test_draft_gate_allows_estimates_but_records_them():
    asset = _first_asset()
    reports = GateEngine().evaluate(asset, stage="draft")
    by_gate = {r.gate: r for r in reports}
    assert by_gate["dimensional"].passed is True
    assert any("estimate" in d.lower() for d in by_gate["dimensional"].defects)


def test_approval_gate_blocks_estimates_and_placeholders():
    asset = _first_asset()
    reports = GateEngine().evaluate(asset, stage="approval")
    by_gate = {r.gate: r for r in reports}
    assert by_gate["dimensional"].passed is False
    assert by_gate["multi_view"].passed is False  # no real render artefact
    assert by_gate["physics"].passed is False  # static checks not completed
    assert all(not r.passed for r in reports if r.gate in {"dimensional", "multi_view", "physics"})


def test_waiver_is_recorded_and_unblocks_only_that_gate():
    asset = _first_asset()
    waivers = [{"gate": "dimensional", "asset_id": asset.identity.asset_id, "reason": "demo"}]
    reports = GateEngine().evaluate(asset, stage="approval", waivers=waivers)
    by_gate = {r.gate: r for r in reports}
    assert by_gate["dimensional"].waived is True
    assert by_gate["dimensional"].waiver_reason == "demo"
    assert by_gate["multi_view"].passed is False


def test_frame_gate_negative_fixture_corrupt_png_fails(tmp_path: Path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png at all" * 20)
    verdict = validate_frame_record(
        {"frame_id": "FRM_BAD", "artifact_path": str(bad), "prompt": "storyboard"},
        expected_style="storyboard",
        route_info={"visible_asset_ids": ["AST_X"], "reference_image_path": "x.png"},
    )
    assert verdict["passed"] is False
    assert verdict["checks"]["valid_png"] is False


def test_pillow_critic_rejects_tiny_and_missing(tmp_path: Path):
    critic = VisualCriticWorker()
    missing = critic.evaluate(tmp_path / "nope.png")
    assert missing.passed is False and missing.defect_reason == "missing_artifact"
    tiny = tmp_path / "tiny.png"
    tiny.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 10)
    result = critic.evaluate(tiny)
    assert result.passed is False
