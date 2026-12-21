from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from previs.config.runtime_paths import config_doctor, get_runtime_paths
from previs.config.settings import settings
from previs.flow_adapters.registry import resolve_persistence_adapter
from previs.model_adapters.registry import ComfyUIHttpAdapter
from previs.services.capabilities import build_capability_report
from previs.services.model_registry import model_registry


class AgentStackHealth(BaseModel):
    status: str = "ok"
    persistence_writable: bool = True
    comfyui_reachable: bool = False
    capabilities: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


def check_agent_health(run_id: str | None = None) -> AgentStackHealth:
    """Synchronous health probe (fast in the default placeholder profile).

    ComfyUI is only probed when it is the configured image backend, so the
    default demo profile never pays an HTTP timeout for a service it does
    not use.
    """

    paths = get_runtime_paths()
    try:
        paths.ensure()
        storage_ok = paths.root.exists() and paths.db_path.parent.exists()
    except OSError:
        storage_ok = False

    persistence_ok = storage_ok
    try:
        resolve_persistence_adapter()._init_db()
    except Exception:
        persistence_ok = False

    backend = (settings.image_backend or "placeholder").lower()
    comfy_ok = False
    if backend in {"comfyui", "comfyui_http"}:
        try:
            comfy_ok = bool(ComfyUIHttpAdapter().health_check())
        except Exception:
            comfy_ok = False

    degraded = not persistence_ok or (backend in {"comfyui", "comfyui_http"} and not comfy_ok)
    return AgentStackHealth(
        status="degraded" if degraded else "ok",
        persistence_writable=persistence_ok,
        comfyui_reachable=comfy_ok,
        capabilities={
            "run_id": run_id,
            "config_doctor": config_doctor(),
            "capability_counts": build_capability_report()["counts"],
            "backends": model_registry.summary(),
        },
    )
