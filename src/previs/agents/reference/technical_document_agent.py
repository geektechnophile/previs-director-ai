from __future__ import annotations

from pathlib import Path
from typing import Any


class TechnicalDocumentAgent:
    """Parses technical documents/blueprints into traceable text and spec hooks."""

    def parse(self, doc_path: str) -> dict[str, Any]:
        p = Path(doc_path)
        return {
            "stage": "technical_document",
            "path": str(p),
            "exists": p.exists(),
            "bytes": p.stat().st_size if p.exists() else 0,
            "extracted_specs": {},
        }
