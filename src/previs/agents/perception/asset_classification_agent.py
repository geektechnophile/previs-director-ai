from __future__ import annotations

from typing import Any

CATEGORY_KEYWORDS = {
    "vehicle": ("car", "truck", "bike", "drone", "helicopter", "train", "wheel", "chassis"),
    "human": ("courier", "woman", "man", "person", "character", "mara", "face", "body"),
    "architecture": ("station", "vault", "helipad", "building", "room", "platform", "rooftop"),
    "industrial_machine": ("rack", "server", "engine", "pump", "robot", "arm", "machine", "turbine"),
    "prop": ("satchel", "smartwatch", "drive", "panel", "bag", "watch", "phone", "weapon"),
}


class AssetClassificationAgent:
    """Classifies asset domain and suggests reconstruction strategy."""

    def classify(self, name: str, description: str = "") -> dict[str, Any]:
        text = f"{name} {description}".lower()
        for category, kws in CATEGORY_KEYWORDS.items():
            if any(k in text for k in kws):
                return {
                    "category": category,
                    "confidence": 0.75,
                    "recommended_strategy": "image_to_3d" if category in {"prop", "vehicle", "human"} else "modular_cad_mesh",
                }
        return {"category": "generic", "confidence": 0.3, "recommended_strategy": "image_to_3d"}
