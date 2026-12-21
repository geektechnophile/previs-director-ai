from __future__ import annotations

from typing import Any


class PropertyConflictAgent:
    """Detects and resolves conflicting property measurements using source reliability."""

    def resolve(self, property_name: str, claims: list[dict[str, Any]]) -> dict[str, Any]:
        if not claims:
            return {"property": property_name, "resolved_value": None, "conflict": False, "confidence": 0.0}
        ordered = sorted(claims, key=lambda c: float(c.get("reliability_score", 0.0)), reverse=True)
        unique_vals = {str(c.get("value")) for c in ordered}
        winner = ordered[0]
        return {
            "property": property_name,
            "resolved_value": winner.get("value"),
            "winning_source": winner.get("uri"),
            "conflict": len(unique_vals) > 1,
            "alternatives": ordered[1:],
            "confidence": round(float(winner.get("reliability_score", 0.5)), 3),
        }
