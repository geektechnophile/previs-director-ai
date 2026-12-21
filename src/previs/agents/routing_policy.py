from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


IMAGE_ROUTING_POLICY: dict[str, Any] = {
    "default_draft": "z-image-turbo",
    "control_and_lora": "sdxl-1.0",
    "complex_polish": "flux-1-schnell",
    "escalation_order": ["z-image-turbo", "sdxl-1.0", "flux-1-schnell"],
    "min_accuracy_score": 0.78,
    "max_model_switches_per_frame": 2,
    "batch_by_model_order": ["z-image-turbo", "sdxl-1.0", "flux-1-schnell"],
}


def select_initial_model(shot: dict[str, Any]) -> str:
    """Assigns the initial image model based on shot complexity and control requirements."""
    if shot.get("requires_ipadapter") or shot.get("requires_controlnet") or shot.get("requires_lora"):
        return IMAGE_ROUTING_POLICY["control_and_lora"]
    if shot.get("complexity") == "high" or shot.get("hero_shot"):
        return IMAGE_ROUTING_POLICY["complex_polish"]
    return IMAGE_ROUTING_POLICY["default_draft"]


def next_escalation_model(current_model: str, switches_used: int) -> str | None:
    """Returns the next model in escalation_order, honoring max_model_switches_per_frame."""
    max_switches = int(IMAGE_ROUTING_POLICY["max_model_switches_per_frame"])
    if switches_used >= max_switches:
        return None
    order = IMAGE_ROUTING_POLICY["escalation_order"]
    if current_model not in order:
        return order[0]
    idx = order.index(current_model)
    return order[idx + 1] if idx + 1 < len(order) else None


def schedule_batch_by_model(shots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Groups shots by model order to prevent VRAM thrashing on 8 GB RTX GPUs."""
    order = IMAGE_ROUTING_POLICY["batch_by_model_order"]
    rank = {m: i for i, m in enumerate(order)}
    enriched = []
    for s in shots:
        item = dict(s)
        item.setdefault("model_name", select_initial_model(item))
        enriched.append(item)
    return sorted(enriched, key=lambda x: rank.get(x["model_name"], len(order)))


def dynamic_step_budget(scene_count: int, shots_per_scene: int = 3, safety_buffer: int = 6) -> int:
    """Computes a dynamic step budget per multi-scene run instead of a fixed global cap."""
    return max(12, scene_count * (shots_per_scene + 2) + safety_buffer)
