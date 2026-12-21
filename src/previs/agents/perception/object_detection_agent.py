from __future__ import annotations

from typing import Any


class ObjectDetectionAgent:
    """Structured interface for open-vocabulary object detection (e.g., GroundingDINO/YOLO)."""

    def detect(self, source_uri: str, labels: list[str] | None = None) -> dict[str, Any]:
        return {
            "stage": "object_detection",
            "source_uri": source_uri,
            "target_labels": labels or [],
            "detections": [],
            "backend": "adapter_not_attached",
            "executed": False,
        }
