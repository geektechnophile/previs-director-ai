from __future__ import annotations

import json
import logging
import os
import re
import urllib.request
from typing import Any

from previs.domain.models.asset import AssetIdentity, SceneOccurrence, UniversalAsset
from previs.domain.models.evidence import EvidenceSource, TrackedProperty

logger = logging.getLogger(__name__)


class UniversalAssetExtractor:
    """LLM-assisted multimodal asset extractor with deterministic fallback & entity resolution."""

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
            body = json.dumps(
                {"model": model, "prompt": prompt, "stream": False, "format": "json"}
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{ollama_url.rstrip('/')}/api/generate",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = json.loads(resp.read().decode("utf-8")).get("response", "[]")
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                assets = parsed.get("assets", [])
                return assets if isinstance(assets, list) else []
            return []
        except Exception:
            logger.debug("LLM asset extraction unavailable; using fallback parser", exc_info=True)
            return None

    def extract(
        self, screenplay_text: str, user_hints: list[str] | None = None
    ) -> list[UniversalAsset]:
        assets: dict[str, UniversalAsset] = {}
        current_scene = "SC_001"
        scene_idx = 0

        def upsert(
            name: str,
            domain: str,
            category: str,
            scene_id: str,
            note: str,
            method: str = "structured_extraction",
            confidence: float = 0.75,
        ) -> UniversalAsset:
            key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
            if not key:
                raise ValueError("Empty asset key")
            if key in assets:
                a = assets[key]
                if not any(o.scene_id == scene_id for o in a.identity.scene_occurrences):
                    a.identity.scene_occurrences.append(
                        SceneOccurrence(scene_id=scene_id, context_note=note[:120])
                    )
                return a
            aid = f"{category[:4].upper()}_{len(assets) + 1:03d}"
            src = EvidenceSource(
                source_id=f"src_{aid}_script",
                source_type="screenplay",
                uri=f"inline://screenplay/{scene_id}",
                authority="primary_script",
                notes=note[:200],
            )
            a = UniversalAsset(
                identity=AssetIdentity(
                    asset_id=aid,
                    canonical_name=name.strip(),
                    aliases=[name.strip().lower()],
                    domain=domain,
                    category=category,
                    real_world_or_fictional="fictional"
                    if domain == "fictional_conceptual"
                    else "real_world",
                    scene_occurrences=[SceneOccurrence(scene_id=scene_id, context_note=note[:120])],
                ),
                evidence=[src],
                properties=[
                    TrackedProperty(
                        property_id=f"prop_{aid}_mention",
                        name="extracted_mention",
                        value=name.strip(),
                        provenance="sourced",
                        confidence=confidence,
                        method=method,
                        evidence_refs=[src.source_id],
                    )
                ],
                status="draft",
            )
            assets[key] = a
            return a

        llm_items = self._try_llm_extract(screenplay_text)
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
                        confidence=0.88,
                    )
        else:
            for line in screenplay_text.splitlines():
                clean = line.strip()
                if not clean:
                    continue
                m_slug = re.match(r"^(?:INT|EXT|INT/EXT)\.\s*(.+)$", clean, flags=re.IGNORECASE)
                if m_slug:
                    scene_idx += 1
                    current_scene = f"SC_{scene_idx:03d}"
                    upsert(
                        m_slug.group(1).strip(),
                        "environmental",
                        "environment",
                        current_scene,
                        clean,
                        "slugline_parser",
                        0.9,
                    )
                    continue
                for tok in re.findall(r"\b[A-Z][a-zA-Z]{2,}(?:\s+[A-Z][a-zA-Z]{2,})?\b", clean):
                    if tok.lower() in {
                        "the",
                        "and",
                        "but",
                        "for",
                        "int",
                        "ext",
                        "night",
                        "day",
                        "wide",
                        "close",
                        "medium",
                    }:
                        continue
                    upsert(
                        tok,
                        "biological",
                        "entity",
                        current_scene,
                        clean,
                        "proper_noun_fallback",
                        0.55,
                    )
                # Adjective + noun only: an optional third word would greedily
                # swallow the following word ("cracked lantern across" -> ...).
                for prop in re.findall(
                    r"\b(?:black|gold|silver|red|blue|white|wooden|metal|glass|leather|cracked|broken|glowing|heavy|small|large)\s+[a-z]+\b",
                    clean,
                    flags=re.IGNORECASE,
                ):
                    upsert(
                        prop.strip().title(),
                        "non_biological",
                        "prop_or_object",
                        current_scene,
                        clean,
                        "noun_phrase_fallback",
                        0.5,
                    )

        for hint in user_hints or []:
            if hint.strip():
                upsert(
                    hint.strip(),
                    "other",
                    "user_specified",
                    current_scene,
                    "User explicit hint",
                    "user_input",
                    0.95,
                )

        return list(assets.values())
