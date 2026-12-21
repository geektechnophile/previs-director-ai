from previs.agents.asset_bible import (
    AssetExtractorAgent,
    build_continuity_injection,
    load_bible,
    render_master_sheet,
    save_bible,
)
from previs.agents.measurement import MeasurementAgent
from previs.agents.validation.gates import run_all_validation_gates

SCREENPLAY = """\
INT. ABANDONED WAREHOUSE - NIGHT
MARA pushes a cracked lantern across the floor.
"""


def _extract():
    return AssetExtractorAgent().extract(
        run_id="run_gates",
        project_id="proj_1",
        screenplay_text=SCREENPLAY,
    )


def test_extract_persists_bible_and_runs_gates():
    bible = _extract()
    assert bible.phase_status == "awaiting_asset_approval"
    assert len(bible.assets) >= 2

    loaded = load_bible("run_gates")
    assert loaded is not None
    assert [a.identity.asset_id for a in loaded.assets] == [
        a.identity.asset_id for a in bible.assets
    ]

    for asset in bible.assets:
        gates = {r.gate: r for r in asset.validation_reports}
        # Evidence-backed extracted mentions pass the evidence gate...
        assert gates["evidence"].passed
        # ...but nothing has been measured or rendered yet, honestly.
        assert not gates["dimensional"].passed
        assert not gates["multi_view"].passed
        assert not gates["geometry"].passed
        assert not gates["physics"].passed


def test_measurement_flips_dimensional_gate():
    bible = _extract()
    asset = bible.assets[0]
    MeasurementAgent().set_dimension(asset, "width_estimate", 12.0, "m", "estimated", 0.25)
    reports = {r.gate: r for r in run_all_validation_gates(asset)}
    assert reports["dimensional"].passed
    # Still flagged as unverified: the gate passes on presence, defect notes provenance.
    assert reports["dimensional"].defects == ["Dimensions present as unverified estimates only"]


def test_render_master_sheet_with_placeholder_backend():
    bible = _extract()
    asset = bible.assets[0]
    rendered = render_master_sheet("run_gates", asset, "storyboard")

    # Placeholder output is labelled as such, never as a real render.
    assert rendered.status == "placeholder"
    assert rendered.artefacts
    art = rendered.artefacts[-1]
    assert art.kind == "image"
    assert art.is_placeholder is True
    assert art.adapter_name == "local_placeholder"
    assert art.checksum_sha256


def test_continuity_injection_only_for_approved_assets():
    bible = _extract()
    asset = bible.assets[0]
    name = asset.identity.canonical_name

    # Not approved yet -> prompt unchanged
    prompt = f"A wide shot featuring {name}."
    assert build_continuity_injection("run_gates", prompt) == prompt

    asset.status = "approved"
    save_bible(bible)
    injected = build_continuity_injection("run_gates", prompt)
    assert injected.startswith("Approved immutable assets:")
    assert name in injected
