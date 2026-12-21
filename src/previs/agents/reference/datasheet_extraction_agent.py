from __future__ import annotations

import re
from typing import Any


class DatasheetExtractionAgent:
    """Extracts basic numeric specs with units from raw datasheet text."""

    _DIM_RE = re.compile(r"(length|width|height|wheelbase|weight|mass)\s*[:=]\s*([0-9.]+)\s*(mm|cm|m|in|ft|kg|g|lb)?", re.I)

    def extract(self, text: str) -> dict[str, Any]:
        found = []
        for match in self._DIM_RE.finditer(text or ""):
            found.append({
                "property": match.group(1).lower(),
                "value": float(match.group(2)),
                "unit": (match.group(3) or "m").lower(),
            })
        return {"stage": "datasheet_extraction", "specs": found}
