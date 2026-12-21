from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel, Field

from previs.model_adapters.registry import ComfyUIHttpAdapter
from previs.services.artifact_store import BASE_DATA_DIR
from previs.services.model_registry import model_registry


class AgentStackHealth(BaseModel):
    status: str = "ok"
    persistence_writable: bool = True
    comfyui_reachable: bool = False
    capabilities: dict[str, Any] = Field(default_factory=dict)


def check_agent_health() -> AgentStackHealth:
    comfy_ok = ComfyUIHttpAdapter().health_check()
    storage_ok = BASE_DATA_DIR.exists() or (
        BASE_DATA_DIR.parent.exists() and os.access(BASE_DATA_DIR.parent, os.W_OK)
    )
    return AgentStackHealth(
        status="ok" if (comfy_ok and storage_ok) else "degraded",
        persistence_writable=storage_ok,
        comfyui_reachable=comfy_ok,
        capabilities=model_registry.summary(),
    )
