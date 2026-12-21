"""Runtime settings, read from the environment at import time.

The host application may instantiate its own :class:`Settings` or mutate the
module-level :data:`settings` singleton; the values are plain fields either
way. See ``.env.example`` for the full variable list.
"""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    infra_provider: str = Field(
        default_factory=lambda: os.getenv("PREVIS_INFRA_PROVIDER", "local"),
        description="Identifier reported on agent lifecycle events.",
    )
    local_state_dir: str = Field(
        default_factory=lambda: (
            os.getenv("LOCAL_STATE_DIR") or os.getenv("LOCAL_DATA_DIR") or ".previs_state"
        ),
        description="Base directory for per-run artifacts (mirrors artifact_store).",
    )
    image_backend: str = Field(
        default_factory=lambda: os.getenv("PREVIS_IMAGE_BACKEND", "comfyui_http")
    )
    image_endpoint_url: str = Field(
        default_factory=lambda: os.getenv("COMFYUI_URL", "http://host.docker.internal:8188")
    )
    image_model_id: str = Field(
        default_factory=lambda: os.getenv("COMFYUI_CHECKPOINT", "sd_xl_base_1.0.safetensors")
    )


settings = Settings()

__all__ = ["Settings", "settings"]
