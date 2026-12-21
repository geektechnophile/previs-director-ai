from __future__ import annotations

from pathlib import Path
from typing import Any


class ImageUnderstandingAgent:
    """Extracts asset metadata, dimensions (if available), and vision-model readiness from images."""

    def analyze(self, image_path: str) -> dict[str, Any]:
        p = Path(image_path)
        result: dict[str, Any] = {
            "stage": "image_understanding",
            "path": str(p),
            "exists": p.exists(),
            "bytes": p.stat().st_size if p.exists() else 0,
            "resolution": None,
            "vlm_backend": "pending_local_vlm",
            "components": [],
            "confidence": 0.0,
        }
        if not p.exists():
            result["reason"] = "file_not_found"
            return result
        try:
            from PIL import Image
            with Image.open(p) as im:
                result["resolution"] = list(im.size)
                result["mode"] = im.mode
                result["confidence"] = 0.65
        except Exception as exc:
            result["reason"] = f"pil_unavailable_or_invalid: {exc}"
        return result
