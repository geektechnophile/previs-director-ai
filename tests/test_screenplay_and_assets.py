from __future__ import annotations

from previs.agents.asset_bible_extractor import extract_assets_from_screenplay
from previs.agents.asset_extractor import UniversalAssetExtractor
from previs.agents.workers import ScreenplayParserWorker, derive_camera_fields

SCRIPT = """INT. BUNKER - NIGHT
Wide shot of a command bunker. MARA stands by a metal table.

MARA
We move at dawn.

Close-up of the radar console as JONAH enters with a steel key.

JONAH
The door is locked.
"""


def test_parser_groups_dialogue_into_shots_with_spans():
    scenes = ScreenplayParserWorker().parse(SCRIPT)
    assert len(scenes) == 1
    assert scenes[0].heading.startswith("INT. BUNKER")
    assert scenes[0].source_start_line == 1
    shots = scenes[0].shots
    assert len(shots) == 2
    # Dialogue is grouped with its shot and attributed to speakers.
    assert "We move at dawn" in shots[0].dialogue_text
    assert shots[0].speakers == ["MARA"]
    assert "The door is locked" in shots[1].dialogue_text
    assert shots[1].speakers == ["JONAH"]
    # Source spans preserved; structured camera intent derived from cues.
    assert shots[0].source_start_line is not None
    assert shots[0].framing == "wide"
    assert shots[1].framing == "close_up"
    assert shots[1].lens_mm == 85.0


def test_camera_derivation_rules():
    close = derive_camera_fields("close-up")
    assert close["lens_mm"] == 85.0 and close["framing"] == "close_up"
    aerial = derive_camera_fields("aerial shot")
    assert aerial["framing"] == "aerial" and aerial["camera_height_m"] >= 12.0
    dolly = derive_camera_fields("tracking shot", "dolly forward")
    assert dolly["movement"] in {"tracking", "dolly_in"}
    assert dolly["axis_id"] == "AXIS_1"


def test_extraction_precision_on_fixture():
    assets = UniversalAssetExtractor().extract(SCRIPT)
    by_name = {a.identity.canonical_name: a for a in assets}
    # Characters from dialogue speakers, location from slugline, props from noun phrases.
    assert "Mara" in by_name and by_name["Mara"].identity.domain == "biological"
    assert "Jonah" in by_name
    assert "Bunker" in by_name and by_name["Bunker"].identity.domain == "environmental"
    assert any(a.identity.category == "prop_or_object" for a in assets)
    # Every asset cites source spans and carries confidence.
    for asset in assets:
        assert asset.identity.source_spans, asset.identity.canonical_name
        assert asset.identity.confidence is not None
    # Dimensions are labelled estimates, never measured.
    mara = by_name["Mara"]
    assert mara.geometry.dimensions["height_estimate"]["provenance"] == "estimated"


def test_first_name_alias_resolution():
    script = """INT. OFFICE - DAY
SARAH CHEN enters with a leather bag.

SARAH
Hello there.

Chen smiles and puts down the bag.
"""
    assets = UniversalAssetExtractor().extract(script)
    sarahs = [a for a in assets if a.identity.canonical_name.lower().startswith("sarah")]
    assert len(sarahs) == 1


def test_extract_assets_from_screenplay_wrapper():
    bible = extract_assets_from_screenplay(screenplay_text=SCRIPT, run_id="r1", project_id="p1")
    assert bible.run_id == "r1"
    assert bible.screenplay_sha256
    assert bible.assets
    assert "slugline_parser" in bible.extractor_models
