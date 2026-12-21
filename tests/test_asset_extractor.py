from previs.agents.asset_extractor import UniversalAssetExtractor

SCREENPLAY = """\
INT. ABANDONED WAREHOUSE - NIGHT
MARA pushes a cracked lantern across the floor.

EXT. ROOFTOP - DAY
Mara looks out over the city.
"""


def test_fallback_extraction_sluglines_entities_and_props():
    assets = UniversalAssetExtractor().extract(SCREENPLAY)
    by_name = {a.identity.canonical_name.lower(): a for a in assets}

    assert "abandoned warehouse - night" in by_name
    env = by_name["abandoned warehouse - night"]
    assert env.identity.domain == "environmental"
    assert env.identity.scene_occurrences[0].scene_id == "SC_001"

    assert "cracked lantern" in by_name
    prop = by_name["cracked lantern"]
    assert prop.identity.domain == "non_biological"

    assert "mara" in by_name
    # "MARA" (scene 1) and "Mara" (scene 2) de-duplicate into one asset
    assert len(by_name["mara"].identity.scene_occurrences) == 2
    # Fallback confidence is honestly low, and the mention is provenance-tracked
    mention = by_name["mara"].properties[0]
    assert mention.provenance == "sourced"
    assert mention.evidence_refs
    assert mention.confidence < 0.7


def test_user_hints_are_added_with_high_confidence():
    assets = UniversalAssetExtractor().extract(SCREENPLAY, user_hints=["Brass Key"])
    hints = [a for a in assets if a.identity.canonical_name == "Brass Key"]
    assert len(hints) == 1
    assert hints[0].properties[0].method == "user_input"
    assert hints[0].properties[0].confidence == 0.95


def test_empty_screenplay_yields_no_assets():
    assert UniversalAssetExtractor().extract("") == []
    assert UniversalAssetExtractor().extract("  \n\n") == []
