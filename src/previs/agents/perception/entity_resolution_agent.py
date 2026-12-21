from __future__ import annotations

import re
from typing import Any


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


class EntityResolutionAgent:
    """Deduplicates entities and resolves aliases across multimodal observations."""

    def resolve(self, entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for item in entities:
            key = _norm(item.get("canonical_name") or item.get("name") or "")
            if not key:
                continue
            if key not in merged:
                merged[key] = {**item, "aliases": sorted(set(item.get("aliases", [])))}
            else:
                existing = merged[key]
                aliases = set(existing.get("aliases", [])) | set(item.get("aliases", []))
                if item.get("name") and item["name"] != existing.get("name"):
                    aliases.add(item["name"])
                existing["aliases"] = sorted(aliases)
                existing["confidence"] = max(float(existing.get("confidence", 0.0)), float(item.get("confidence", 0.0)))
        return list(merged.values())
