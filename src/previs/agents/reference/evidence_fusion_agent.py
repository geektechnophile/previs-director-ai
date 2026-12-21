from __future__ import annotations

from typing import Any

from previs.agents.reference.property_conflict_agent import PropertyConflictAgent


class EvidenceFusionAgent:
    """Fuses property-level claims from multiple sources into a traceable evidence record."""

    def __init__(self) -> None:
        self._resolver = PropertyConflictAgent()

    def fuse(self, asset_id: str, property_claims: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
        resolved = {prop: self._resolver.resolve(prop, claims) for prop, claims in property_claims.items()}
        confs = [v["confidence"] for v in resolved.values() if v.get("confidence")]
        overall = round(sum(confs) / len(confs), 3) if confs else 0.0
        return {
            "asset_id": asset_id,
            "properties": resolved,
            "overall_research_confidence": overall,
            "conflict_count": sum(1 for v in resolved.values() if v.get("conflict")),
        }
