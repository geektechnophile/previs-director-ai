from __future__ import annotations

import hashlib
from typing import Any

from previs.agents.asset_extractor import (
    UniversalAssetExtractor,
    extract_characters_from_scenes,
)
from previs.domain.models.asset import AssetBible, SceneOccurrence

__all__ = ["extract_assets_from_screenplay", "extract_characters_from_scenes"]


def extract_assets_from_screenplay(
    scenes: list[dict[str, Any]] | None = None,
    characters: list[dict[str, Any]] | None = None,
    screenplay_text: str = "",
    *,
    run_id: str = "run_default",
    project_id: str = "proj_default",
) -> AssetBible:
    """Extract a reviewable draft AssetBible from a screenplay.

    Delegates to :class:`UniversalAssetExtractor` (the canonical extractor):
    slugline locations, dialogue-speaker characters with first-name alias
    resolution, animal/plant mentions and noun-phrase props, each with
    source spans and confidence. Parsed ``scenes`` (when supplied) enrich
    scene occurrences and speaker lists. Dimensions produced by the
    extractor are labelled estimates.
    """

    text = screenplay_text or ""
    if not text and scenes:
        parts: list[str] = []
        for scene in scenes:
            parts.append(str(scene.get("heading") or ""))
            for shot in scene.get("shots") or []:
                parts.append(str(shot.get("action_text") or ""))
                parts.append(str(shot.get("dialogue_text") or ""))
        text = "\n".join(parts)

    assets = UniversalAssetExtractor().extract(screenplay_text=text)
    if characters:
        names = {str(c.get("name") or "").strip().lower() for c in characters if c.get("name")}
        for asset in assets:
            if asset.identity.canonical_name.lower() in names or any(
                alias.lower() in names for alias in asset.identity.aliases
            ):
                asset.identity.confidence = max(asset.identity.confidence or 0.0, 0.88)
    if scenes:
        for asset in assets:
            present = {o.scene_id for o in asset.identity.scene_occurrences}
            # Speaker/mention assets gain occurrences for scenes whose shots
            # reference them in dialogue text.
            for scene in scenes:
                scene_id = str(scene.get("scene_id") or "")
                if not scene_id or scene_id in present:
                    continue
                blob = " ".join(
                    f"{shot.get('action_text','')} {shot.get('dialogue_text','')}"
                    for shot in scene.get("shots") or []
                ).lower()
                name_variants = [asset.identity.canonical_name.lower(), *(a.lower() for a in asset.identity.aliases)]
                if any(name and name in blob for name in name_variants):
                    asset.identity.scene_occurrences.append(SceneOccurrence(scene_id=scene_id))
                    present.add(scene_id)

    screenplay_sha = hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""
    mode = "llm" if assets and assets[0].domain_spec.get("extraction", {}).get("mode") == "llm" else "deterministic_rules"
    return AssetBible(
        run_id=run_id,
        project_id=project_id,
        screenplay_sha256=screenplay_sha,
        phase_status="draft",
        assets=assets,
        extractor_models=["llm_structured_extraction"] if mode == "llm" else [
            "slugline_parser",
            "dialogue_speaker",
            "animal_mention",
            "noun_phrase_props_v1",
        ],
        entity_resolution={
            "strategy": "slug/dialogue + first-name alias merge (reviewable)",
            "characters_supplied": len(characters or []),
        },
    )
