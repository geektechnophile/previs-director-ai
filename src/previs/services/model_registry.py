from __future__ import annotations

import importlib.util
import os
from typing import Any

from pydantic import BaseModel, Field


class BackendCapability(BaseModel):
    backend_id: str
    modality: str  # image | llm | vision | geometry | cad | texture | rigging | simulation
    available: bool = False
    endpoint: str | None = None
    vram_gb: float | None = None
    cost_per_call_usd: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ModelCapabilityRegistry:
    def __init__(self) -> None:
        self._caps: dict[str, BackendCapability] = {}
        self.register_defaults()

    def register_defaults(self) -> None:
        self._caps["comfyui_http"] = BackendCapability(
            backend_id="comfyui_http",
            modality="image",
            available=bool(os.getenv("COMFYUI_URL") or os.getenv("PREVIS_IMAGE_BACKEND")),
            endpoint=os.getenv("COMFYUI_URL", "http://host.docker.internal:8188"),
            vram_gb=8.0,
            cost_per_call_usd=0.015,
        )
        self._caps["ollama_llm"] = BackendCapability(
            backend_id="ollama_llm",
            modality="llm",
            available=bool(os.getenv("OLLAMA_URL")),
            endpoint=os.getenv("OLLAMA_URL", "http://host.docker.internal:11434"),
            cost_per_call_usd=0.002,
        )
        self._caps["trimesh_procedural"] = BackendCapability(
            backend_id="trimesh_procedural",
            modality="geometry",
            available=importlib.util.find_spec("trimesh") is not None,
            endpoint="local://trimesh",
            cost_per_call_usd=0.0,
            metadata={"formats": ["glb", "obj"], "mode": "procedural_proxy_mesh"},
        )
        for mod, bid in [
            ("cad", "cad_parametric_stub"),
            ("simulation", "rigid_body_stub"),
        ]:
            self._caps[bid] = BackendCapability(
                backend_id=bid,
                modality=mod,
                available=False,
                cost_per_call_usd=0.0,
                metadata={"note": "Install engine adapter (Blender/Open3D/MuJoCo/CadQuery) to enable live execution"},
            )
        # Procedural generators run locally with core dependencies only.
        self._caps["pbr_procedural_maps"] = BackendCapability(
            backend_id="pbr_procedural_maps",
            modality="texture",
            available=True,
            endpoint="local://pillow_procedural_maps",
            cost_per_call_usd=0.0,
            metadata={"mode": "procedural_v1", "maps": ["base_color", "roughness", "normal"], "size": 256},
        )
        self._caps["skeleton_stub"] = BackendCapability(
            backend_id="skeleton_stub",
            modality="rigging",
            available=True,
            endpoint="local://procedural_skeleton",
            cost_per_call_usd=0.0,
            metadata={"mode": "procedural_skeleton_v2", "skin_weights": "generated_when_mesh_present_inverse_distance_top4"},
        )

    def get(self, backend_id: str) -> BackendCapability | None:
        return self._caps.get(backend_id)

    def list_by_modality(self, modality: str) -> list[BackendCapability]:
        return [c for c in self._caps.values() if c.modality == modality]

    def summary(self) -> dict[str, Any]:
        return {k: v.model_dump() for k, v in self._caps.items()}


model_registry = ModelCapabilityRegistry()

def capability_status_report() -> dict[str, dict[str, object]]:
    return {
        "pbr_procedural_maps": {"available": True, "mode": "procedural_v1"},
        "skeleton_stub": {"available": True, "mode": "procedural_skeleton_v1"},
    }
