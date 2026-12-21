"""Labelled screenplay corpus evaluation (roadmap item 11).

Three small scripts with hand-labelled ground truth. Metrics:

- character precision/recall (biological character assets)
- location precision/recall (environmental assets)
- prop recall (salient props; precision is not floored because the
  heuristic extractor intentionally proposes reviewable candidates
  beyond the salient set — count is reported in docs/evaluation.md)
- entity-merge accuracy (SARAH CHEN / SARAH must be one asset)
- dialogue-attribution proxy (expected speakers present on the shot)

Floors below are regression budgets enforced in CI; measured values are
published in docs/evaluation.md.
"""

from __future__ import annotations

from previs.agents.asset_bible import AssetExtractorAgent
from previs.agents.workers import ScreenplayParserWorker

SCRIPTS: dict[str, dict] = {
    "courier": {
        "text": (
            "EXT. NEON ELEVATED STATION - NIGHT\n"
            "Lone courier Mara adjusts her black leather satchel beside her cracked smartwatch.\n"
            "MARA\n"
            "Jonah, the pattern is drifting.\n"
            "JONAH\n"
            "Copy that.\n"
            "INT. ABANDONED SERVER VAULT - NIGHT\n"
            "Mara grabs the gold neural drive as a security drone descends.\n"
        ),
        "characters": {"MARA", "JONAH"},
        "locations": {"station", "vault"},
        "props": {"satchel", "smartwatch", "neural drive", "drone"},
        "scene_speakers": {"SC_001": {"MARA", "JONAH"}},
    },
    "bunker": {
        "text": (
            "INT. BUNKER - NIGHT\n"
            "SARAH CHEN lights the lantern and opens her notebook.\n"
            "SARAH\n"
            "We have enough water for two days.\n"
            "She checks the flashlight batteries.\n"
        ),
        "characters": {"SARAH"},
        "locations": {"bunker"},
        "props": {"lantern", "notebook", "flashlight"},
        "scene_speakers": {"SC_001": {"SARAH"}},
    },
    "hotel": {
        "text": (
            "INT. HOTEL LOBBY - DAY\n"
            "ELENA crosses to the marble counter carrying a sealed letter.\n"
            "VIKTOR\n"
            "You kept the pistol, Elena?\n"
            "ELENA\n"
            "I kept everything.\n"
        ),
        "characters": {"ELENA", "VIKTOR"},
        "locations": {"hotel lobby"},
        "props": {"letter", "counter"},
        "scene_speakers": {"SC_001": {"ELENA", "VIKTOR"}},
    },
}


def _names(assets, domain=None, category=None):
    out = []
    for asset in assets:
        ident = asset.identity
        if domain and ident.domain != domain:
            continue
        if category and ident.category != category:
            continue
        haystack = " ".join([ident.canonical_name, *ident.aliases]).lower()
        out.append((ident.canonical_name.upper(), haystack))
    return out


def _pr(extracted_names: list[tuple[str, str]], ground_truth: set[str]):
    """(precision, recall) by substring match of GT keys in asset names."""

    tp = 0
    matched_gt: set[str] = set()
    for _name, haystack in extracted_names:
        hits = {gt for gt in ground_truth if gt.lower() in haystack}
        if hits:
            tp += 1
            matched_gt.update(hits)
    precision = tp / len(extracted_names) if extracted_names else 1.0
    recall = len(matched_gt) / len(ground_truth) if ground_truth else 1.0
    return precision, recall


def _evaluate():
    char_tp = char_extracted = 0
    char_gt_total = 0
    char_matched: set[tuple[str, str]] = set()
    loc_tp = loc_extracted = 0
    loc_gt_total = 0
    loc_matched: set[tuple[str, str]] = set()
    prop_gt_total = 0
    prop_matched: set[tuple[str, str]] = set()
    prop_extracted = 0
    attribution_checks = attribution_ok = 0
    merge_ok = True

    for key, spec in SCRIPTS.items():
        bible = AssetExtractorAgent().extract(
            run_id=f"corpus_{key}", project_id="proj_eval", screenplay_text=spec["text"]
        )
        assets = bible.assets

        chars = _names(assets, domain="biological", category="character")
        if not chars:  # fall back to any biological asset
            chars = _names(assets, domain="biological")
        char_extracted += len(chars)
        char_gt_total += len(spec["characters"])
        for _n, hay in chars:
            for gt in spec["characters"]:
                if gt.lower() in hay:
                    char_matched.add((key, gt))
        char_tp += sum(1 for _n, hay in chars if any(gt.lower() in hay for gt in spec["characters"]))

        locs = _names(assets, domain="environmental")
        loc_extracted += len(locs)
        loc_gt_total += len(spec["locations"])
        for _n, hay in locs:
            for gt in spec["locations"]:
                if gt.lower() in hay:
                    loc_matched.add((key, gt))
        loc_tp += sum(1 for _n, hay in locs if any(gt.lower() in hay for gt in spec["locations"]))

        props = _names(assets, category="prop_or_object")
        prop_extracted += len(props)
        prop_gt_total += len(spec["props"])
        for _n, hay in props:
            for gt in spec["props"]:
                if gt.lower() in hay:
                    prop_matched.add((key, gt))

        if key == "bunker":
            sarah_assets = [a for a in assets if "sarah" in a.identity.canonical_name.lower() or any("sarah" in al.lower() for al in a.identity.aliases)]
            merge_ok = len(sarah_assets) == 1

        scenes = ScreenplayParserWorker().parse(spec["text"])
        by_scene = {sc.scene_id: sc for sc in scenes}
        for scene_id, expected in spec["scene_speakers"].items():
            attribution_checks += 1
            scene = by_scene.get(scene_id)
            found: set[str] = set()
            if scene:
                for shot in scene.shots:
                    found.update(s.upper() for s in shot.speakers)
            if expected <= found:
                attribution_ok += 1

    return {
        "character_precision": char_tp / char_extracted if char_extracted else 1.0,
        "character_recall": len(char_matched) / char_gt_total if char_gt_total else 1.0,
        "location_precision": loc_tp / loc_extracted if loc_extracted else 1.0,
        "location_recall": len(loc_matched) / loc_gt_total if loc_gt_total else 1.0,
        "prop_recall": len(prop_matched) / prop_gt_total if prop_gt_total else 1.0,
        "prop_extracted_count": prop_extracted,
        "merge_ok": merge_ok,
        "dialogue_attribution": attribution_ok / attribution_checks if attribution_checks else 1.0,
    }


def test_extraction_corpus_accuracy_budgets():
    metrics = _evaluate()
    # Regression floors (measured values published in docs/evaluation.md).
    assert metrics["character_precision"] >= 0.8, metrics
    assert metrics["character_recall"] >= 0.8, metrics
    assert metrics["location_precision"] >= 0.8, metrics
    assert metrics["location_recall"] >= 0.8, metrics
    assert metrics["prop_recall"] >= 0.5, metrics
    assert metrics["merge_ok"] is True, metrics
    assert metrics["dialogue_attribution"] >= 0.8, metrics
