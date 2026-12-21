from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any

from previs.agents.measurement import MeasurementAgent
from previs.domain.models.asset import AssetIdentity, SceneOccurrence, UniversalAsset
from previs.domain.models.evidence import EvidenceSource, TrackedProperty

SLUG_RE = re.compile(r"^(?:INT\./EXT\.|EXT\./INT\.|I/E\.|INT\.|EXT\.)\s*(.+)$", re.IGNORECASE)
SPEAKER_RE = re.compile(r"^([A-Z][A-Z0-9 _'\-]{0,34}?)(?:\s*\([^)]*\))?(?:\s*\(CONT'?D\))?\s*\^?$")
ANIMAL_WORDS = ("cat", "dog", "horse", "wolf", "dragon", "snake", "bird", "elephant", "lion", "tiger", "creature", "animal")
PLANT_WORDS = ("tree", "plant", "flower", "forest plant", "vine")
PROP_NOUNS = (
    "table", "chair", "lamp", "door", "window", "desk", "car", "boat", "ship", "knife", "sword", "gun",
    "phone", "book", "key", "bag", "box", "device", "machine", "camera", "radio", "vehicle", "bridge",
    "tower", "building", "house", "suitcase", "bicycle", "motorcycle", "helmet", "shield", "satchel",
    "console", "radar", "screen", "pistol", "rifle",
    # Common screenplay props (lexicon extension measured by the corpus eval).
    "drone", "lantern", "notebook", "flashlight", "letter", "envelope", "smartwatch", "watch",
    "backpack", "umbrella", "cane", "wallet", "tablet", "earpiece", "keycard", "photograph",
    "map", "compass", "counter", "candle", "mug", "bottle", "crate", "toolbox", "ladder", "rope",
    "neural drive", "security drone",
)
ADJECTIVES = (
    "old", "new", "big", "small", "large", "heavy", "wooden", "metal", "iron", "steel", "leather",
    "glass", "red", "blue", "green", "black", "white", "dark", "bright", "ancient", "broken",
    "polished", "rusty", "ornate", "cracked", "glowing", "gold", "golden", "sealed", "hidden",
    "paper", "brass", "copper", "security",
)
PROP_RE = re.compile(
    r"\b((?:" + "|".join(ADJECTIVES) + r")\s+)?(" + "|".join(PROP_NOUNS) + r")\b",
    re.IGNORECASE,
)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _normalise_name(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip())
    # Drop trailing parenthetical extensions — (V.O.), (CONT'D), (O.S.) —
    # BEFORE punctuation stripping (stripping ')' first would leave a
    # dangling "(Cont'D" fragment). Also drop the dual-dialogue caret.
    cleaned = re.sub(r"\s*\([^)]*\)\s*\^?\s*$", "", cleaned).strip()
    cleaned = cleaned.rstrip("^").strip()
    cleaned = re.sub(r"\s+", " ", cleaned.strip(".,:;!?\"'[]()"))
    return cleaned.title()


def _find_spans(phrase: str, lines: list[tuple[int, str]], limit: int = 4) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    if not phrase:
        return spans
    rx = re.compile(rf"\b{re.escape(phrase)}\b", re.IGNORECASE)
    for line_no, text in lines:
        for match in rx.finditer(text):
            spans.append(
                {"line": line_no, "start_char": match.start(), "end_char": match.end(), "text": match.group(0)}
            )
            if len(spans) >= limit:
                return spans
    return spans


class UniversalAssetExtractor:
    """Reviewable asset extraction with source spans and alias resolution.

    Extraction modes, in order:
    1. Optional Ollama LLM extraction when ``OLLAMA_URL`` is configured
       (labelled ``llm_structured_extraction``, confidence 0.8).
    2. Deterministic rules: slugline locations (0.9), dialogue speakers as
       characters (0.88, first-name aliases merged), animal/plant mentions
       (0.6), and noun-phrase props (0.62). Dimensions are explicit
       *estimates* (provenance ``estimated``) and block approval until
       sourced or waived by a human reviewer.
    """

    def _try_llm_extract(self, screenplay_text: str) -> list[dict[str, Any]] | None:
        ollama_url = os.getenv("OLLAMA_URL")
        model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
        if not ollama_url:
            return None
        prompt = (
            "Extract all distinct physical assets (humans, animals, plants, props, machines, vehicles, "
            "buildings, environments, fictional entities) from the text below. Return ONLY a JSON array "
            "of objects with keys: name, domain (biological|non_biological|environmental|fictional_conceptual), "
            "category, real_world_or_fictional (real_world|fictional|hybrid), scene_id, context_note.\n\n"
            f"{screenplay_text[:6000]}"
        )
        try:
            body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json"}).encode("utf-8")
            req = urllib.request.Request(f"{ollama_url.rstrip('/')}/api/generate", data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = json.loads(resp.read().decode("utf-8")).get("response", "[]")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, list) else parsed.get("assets", [])
        except Exception:
            return None

    def extract(self, screenplay_text: str, user_hints: list[str] | None = None) -> list[UniversalAsset]:
        text = screenplay_text or ""
        lines = [(i + 1, raw.strip()) for i, raw in enumerate(text.splitlines())]
        assets: dict[str, UniversalAsset] = {}
        measurer = MeasurementAgent()
        key_by_name: dict[str, str] = {}
        merged_aliases = 0

        def upsert(
            name: str,
            domain: str,
            category: str,
            scene_id: str,
            note: str,
            method: str,
            confidence: float,
            *,
            alias_candidates: list[str] | None = None,
        ) -> UniversalAsset:
            nonlocal merged_aliases
            display = _normalise_name(name)
            if not display:
                raise ValueError("Empty asset name")
            # Alias resolution: a one-token name that is the first token of an
            # existing longer name (or vice versa) refers to the same entity.
            tokens = _slug(display).split("_")
            match_key: str | None = None
            for candidate in [display, *(alias_candidates or [])]:
                ckey = _slug(candidate)
                if ckey in key_by_name:
                    match_key = key_by_name[ckey]
                    break
            if match_key is None and method in {"dialogue_speaker", "llm_structured_extraction"}:
                for existing_key, existing in assets.items():
                    existing_tokens = _slug(existing.identity.canonical_name).split("_")
                    if tokens and existing_tokens and tokens[0] == existing_tokens[0] and (
                        len(tokens) == 1 or len(existing_tokens) == 1
                    ):
                        match_key = existing_key
                        break
            if match_key is None and method == "noun_phrase":
                # "table" after "metal table" (or vice versa) is the same prop.
                for existing_key, existing in assets.items():
                    existing_tokens = _slug(existing.identity.canonical_name).split("_")
                    if tokens and existing_tokens and tokens[-1] == existing_tokens[-1] and (
                        len(tokens) == 1 or len(existing_tokens) == 1
                    ):
                        match_key = existing_key
                        break
            if match_key is not None:
                existing = assets[match_key]
                if display.lower() != existing.identity.canonical_name.lower() and display.lower() not in {
                    a.lower() for a in existing.identity.aliases
                }:
                    existing.identity.aliases.append(display)
                    merged_aliases += 1
                if not any(o.scene_id == scene_id for o in existing.identity.scene_occurrences):
                    existing.identity.scene_occurrences.append(SceneOccurrence(scene_id=scene_id, context_note=note[:120]))
                existing.identity.mentions += 1
                for span in _find_spans(display, lines, limit=2):
                    if span not in existing.identity.source_spans and len(existing.identity.source_spans) < 6:
                        existing.identity.source_spans.append(span)
                return existing

            key = _slug(display)
            aid = f"AST_{key.upper()[:40]}"
            counter = 2
            base_aid = aid
            while aid in {a.identity.asset_id for a in assets.values()}:
                aid = f"{base_aid}_{counter}"
                counter += 1
            src = EvidenceSource(
                source_id=f"src_{aid}_script",
                source_type="screenplay",
                uri=f"inline://screenplay/{scene_id}",
                authority="primary_script",
                notes=note[:200],
                source_span={"scene_id": scene_id},
            )
            asset = UniversalAsset(
                identity=AssetIdentity(
                    asset_id=aid,
                    canonical_name=display,
                    aliases=[alias for alias in (alias_candidates or []) if alias.lower() != display.lower()],
                    domain=domain,  # type: ignore[arg-type]
                    category=category,
                    real_world_or_fictional="fictional" if domain == "fictional_conceptual" else "real_world",
                    scene_occurrences=[SceneOccurrence(scene_id=scene_id, context_note=note[:120])],
                    description=note[:300],
                    source_spans=_find_spans(display, lines),
                    confidence=confidence,
                    mentions=1,
                    unknown_parameters=[] if confidence >= 0.8 else [
                        "Low-confidence heuristic extraction; human review required before approval."
                    ],
                ),
                evidence=[src],
                properties=[
                    TrackedProperty(
                        property_id=f"prop_{aid}_mention",
                        name="extracted_mention",
                        value=display,
                        provenance="sourced",
                        confidence=confidence,
                        method=method,
                        evidence_refs=[src.source_id],
                        resolution_note=f"Extracted by {method} with confidence {confidence:.2f}; spans cite screenplay lines.",
                    )
                ],
                status="draft",
            )
            # Explicit estimate dimensions (never presented as measured).
            if domain == "environmental":
                measurer.set_dimension(asset, "width_estimate", 12.0, "m", "estimated", 0.25, 4.0, "default_env_estimate")
            elif domain == "biological":
                measurer.set_dimension(asset, "height_estimate", 1.7, "m", "estimated", 0.25, 0.2, "default_bio_estimate")
            else:
                measurer.set_dimension(asset, "bounding_size_estimate", 0.3, "m", "estimated", 0.25, 0.15, "default_prop_estimate")
            assets[key] = asset
            key_by_name[key] = key
            for alias in asset.identity.aliases:
                key_by_name[_slug(alias)] = key
            return asset

        current_scene = "SC_001"
        llm_items = self._try_llm_extract(text)
        if llm_items:
            for item in llm_items:
                if item.get("name"):
                    upsert(
                        name=str(item["name"]),
                        domain=str(item.get("domain", "other")),
                        category=str(item.get("category", "generic")),
                        scene_id=str(item.get("scene_id", "SC_001")),
                        note=str(item.get("context_note", "")),
                        method="llm_structured_extraction",
                        confidence=0.8,
                    )
        else:
            current_scene = "SC_001"
            scene_idx = 0
            idx = 0
            while idx < len(lines):
                line_no, clean = lines[idx]
                if not clean:
                    idx += 1
                    continue
                slug_match = SLUG_RE.match(clean)
                if slug_match:
                    scene_idx += 1
                    current_scene = f"SC_{scene_idx:03d}"
                    place = re.sub(r"\s*(?:-|—|--)\s*(DAY|NIGHT|DAWN|DUSK|CONTINUOUS|MORNING|AFTERNOON|EVENING|GOLDEN HOUR|LATER).*?$", "", slug_match.group(1).strip(), flags=re.IGNORECASE).strip()
                    if place:
                        upsert(place, "environmental", "environment", current_scene, clean, "slugline_parser", 0.9)
                    idx += 1
                    continue
                # Dialogue speaker: ALL-CAPS cue followed by a spoken line.
                speaker_match = SPEAKER_RE.match(clean)
                is_speaker = False
                if speaker_match and idx + 1 < len(lines):
                    letters = [c for c in clean if c.isalpha()]
                    nxt = lines[idx + 1][1] if idx + 1 < len(lines) else ""
                    if (
                        letters
                        and not clean.endswith(".")
                        and sum(c.isupper() for c in letters) / max(1, len(letters)) >= 0.75
                        and nxt
                        and not SLUG_RE.match(nxt)
                    ):
                        is_speaker = True
                if is_speaker:
                    speaker = _normalise_name(clean)
                    if speaker and speaker.upper() not in {"INT", "EXT"}:
                        upsert(speaker, "biological", "character", current_scene, clean, "dialogue_speaker", 0.88)
                    idx += 2
                    continue
                low = clean.lower()
                for word in ANIMAL_WORDS:
                    if re.search(rf"\b{word}\b", low):
                        upsert(word.title(), "biological", "animal", current_scene, clean, "animal_mention", 0.6)
                        break
                else:
                    for word in PLANT_WORDS:
                        if re.search(rf"\b{word}\b", low):
                            upsert(word.title(), "biological", "plant", current_scene, clean, "plant_mention", 0.6)
                            break
                for prop_match in PROP_RE.finditer(clean):
                    phrase = prop_match.group(0).strip()
                    upsert(phrase.title(), "non_biological", "prop_or_object", current_scene, clean, "noun_phrase", 0.62)
                idx += 1

        for hint in (user_hints or []):
            if hint.strip():
                upsert(hint.strip(), "other", "user_specified", current_scene, "User explicit hint", "user_input", 0.95)

        result = list(assets.values())
        for asset in result:
            asset.domain_spec["extraction"] = {
                "merged_aliases": merged_aliases,
                "mode": "llm" if llm_items else "deterministic_rules",
            }
        return result


def extract_characters_from_scenes(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Backward-compatible helper: character names from parsed-scene dicts."""

    counts: dict[str, dict[str, Any]] = {}
    for scene in scenes or []:
        for shot in scene.get("shots") or []:
            for speaker in shot.get("speakers") or []:
                display = _normalise_name(str(speaker))
                if not display:
                    continue
                entry = counts.setdefault(display, {"name": display, "mentions": 0, "confidence": 0.88, "source_spans": []})
                entry["mentions"] += 1
                if shot.get("source_start_line") is not None:
                    entry["source_spans"].append({"line": shot["source_start_line"]})
            for dialogue in scene.get("dialogue") or []:
                if isinstance(dialogue, dict):
                    name = dialogue.get("speaker") or dialogue.get("character")
                    if name:
                        display = _normalise_name(str(name))
                        entry = counts.setdefault(display, {"name": display, "mentions": 0, "confidence": 0.88, "source_spans": []})
                        entry["mentions"] += 1
    return list(counts.values())


def attach_source_spans(screenplay_text: str, assets: list[dict]) -> list[dict]:
    """Attach line/char span citations for each extracted asset name."""

    lines = [(i + 1, raw.strip()) for i, raw in enumerate((screenplay_text or "").splitlines())]
    for a in assets:
        name = (a.get("identity") or {}).get("canonical_name") or a.get("name") or ""
        if name:
            spans = _find_spans(name, lines)
            if spans:
                a["source_spans"] = spans
            else:
                a.setdefault("source_spans", [])
    return assets
