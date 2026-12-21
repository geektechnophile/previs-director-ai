from __future__ import annotations

from pathlib import Path
from typing import Any


class VideoUnderstandingAgent:
    """Extracts temporal metadata and keyframe sampling plan from video inputs."""

    def analyze(self, video_path: str, sample_fps: float = 1.0) -> dict[str, Any]:
        p = Path(video_path)
        return {
            "stage": "video_understanding",
            "path": str(p),
            "exists": p.exists(),
            "bytes": p.stat().st_size if p.exists() else 0,
            "sample_fps": sample_fps,
            "backend": "opencv_optional",
            "keyframes": [],
            "status": "ready_for_keyframe_extraction" if p.exists() else "missing_input",
        }
