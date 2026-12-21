import json
from typing import Literal
from redis.asyncio import Redis

from previs.config.settings import settings

ImageBackend = Literal["comfyui", "gemini"]
AudioBackend = Literal["local", "gemini"]

RUNTIME_BACKENDS_KEY = "previs:runtime:backends"


def _default_backends() -> dict[str, str]:
    default_img: ImageBackend = (
        "comfyui" if str(settings.image_gen_backend).lower() == "comfyui" else "gemini"
    )
    default_aud: AudioBackend = (
        "gemini" if str(getattr(settings, "audio_gen_backend", "local")).lower() == "gemini" else "local"
    )
    return {
        "image_backend": default_img,
        "audio_backend": default_aud,
    }


async def get_runtime_backends() -> dict[str, str]:
    """Reads live image & audio backend preferences from Redis, falling back to settings."""
    defaults = _default_backends()
    try:
        r = Redis.from_url(settings.redis_url)
        raw = await r.get(RUNTIME_BACKENDS_KEY)
        await r.aclose()
        if raw:
            parsed = json.loads(raw)
            img = parsed.get("image_backend", defaults["image_backend"])
            aud = parsed.get("audio_backend", defaults["audio_backend"])
            return {
                "image_backend": "comfyui" if img == "comfyui" else "gemini",
                "audio_backend": "gemini" if aud == "gemini" else "local",
            }
    except Exception:
        pass
    return defaults


async def set_runtime_backends(
    image_backend: ImageBackend | None = None,
    audio_backend: AudioBackend | None = None,
) -> dict[str, str]:
    """Persists updated image & audio backend choices in Redis for immediate runtime switching."""
    current = await get_runtime_backends()
    if image_backend in ("comfyui", "gemini"):
        current["image_backend"] = image_backend
    if audio_backend in ("local", "gemini"):
        current["audio_backend"] = audio_backend

    try:
        r = Redis.from_url(settings.redis_url)
        await r.set(RUNTIME_BACKENDS_KEY, json.dumps(current))
        await r.aclose()
    except Exception:
        pass
    return current