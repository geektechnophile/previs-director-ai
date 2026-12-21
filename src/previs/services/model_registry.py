"""Registry of optional heavyweight backends (trimesh, rigging, PBR maps).

Agents check ``model_registry.get("<capability>")`` and degrade honestly
when a backend is unavailable instead of pretending a stage ran. A
capability is only marked available when its backing package is actually
importable in the current environment.
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelCapability:
    name: str
    available: bool
    backend: str = ""
    description: str = ""


class ModelRegistry:
    def __init__(self, capabilities: dict[str, ModelCapability] | None = None) -> None:
        self._capabilities: dict[str, ModelCapability] = dict(capabilities or {})

    def register(self, capability: ModelCapability) -> None:
        self._capabilities[capability.name] = capability

    def get(self, name: str) -> ModelCapability | None:
        return self._capabilities.get(name)

    def summary(self) -> dict[str, dict[str, Any]]:
        return {
            name: {
                "available": cap.available,
                "backend": cap.backend,
                "description": cap.description,
            }
            for name, cap in sorted(self._capabilities.items())
        }


def _trimesh_available() -> bool:
    return importlib.util.find_spec("trimesh") is not None


model_registry = ModelRegistry(
    {
        "trimesh_procedural": ModelCapability(
            name="trimesh_procedural",
            available=_trimesh_available(),
            backend="trimesh",
            description="Procedural proxy meshes (GLB/OBJ) via trimesh.",
        ),
        "pbr_procedural_maps": ModelCapability(
            name="pbr_procedural_maps",
            available=False,
            backend="",
            description="Procedural PBR texture maps; material metadata only until wired.",
        ),
        "skeleton_stub": ModelCapability(
            name="skeleton_stub",
            available=False,
            backend="",
            description="Skeleton/skin rigging stub; requires an articulated mesh backend.",
        ),
    }
)

__all__ = ["ModelCapability", "ModelRegistry", "model_registry"]
