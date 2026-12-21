from __future__ import annotations

from typing import Any


class SegmentationAgent:
    """Structured interface for instance/part segmentation (e.g., SAM2)."""

    def segment(self, source_uri: str, boxes: list[list[float]] | None = None) -> dict[str, Any]:
        return {
            "stage": "segmentation",
            "source_uri": source_uri,
            "prompt_boxes": boxes or [],
            "masks": [],
            "backend": "adapter_not_attached",
            "executed": False,
        }
