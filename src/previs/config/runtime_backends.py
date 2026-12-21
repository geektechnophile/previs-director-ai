from __future__ import annotations

import json
from typing import Literal

from previs.config.settings import settings

ImageBackend = Literal["comfyui", "gemini", "placeholder"]
AudioBackend = Literal["local", "gemini"]

RUNTIME_BACKENDS_KEY = "previs:runtime:backends"


def _normalise_image_backend(value: object) -> ImageBackend:
    raw = str(value or "").strip().lower()
    if raw in {"comfyui", "comfyui_http"}:
        return "comfyui"
    if raw == "gemini":
        return "gemini"
    return "placeholder"


def _default_backends() -> dict[str, str]:
    return {
        "image_backend": _normalise_image_backend(
            settings.image_backend or settings.image_gen_backend
        ),
        "audio_backend": "local",
    }


async def get_runtime_backends() -> dict[str, str]:
    """Return configured backends.

    Redis preference storage is optional: when ``REDIS_URL`` is unset or the
    ``redis`` package/service is unavailable, settings remain authoritative.
    This function must never crash merely because an optional profile is not
    configured.
    """

    defaults = _default_backends()
    redis_url = str(getattr(settings, "redis_url", "") or "").strip()
    if not redis_url:
        return defaults
    try:
        from redis.asyncio import Redis

        client = Redis.from_url(redis_url)
        try:
            raw = await client.get(RUNTIME_BACKENDS_KEY)
        finally:
            await client.aclose()
        if raw:
            parsed = json.loads(raw)
            return {
                "image_backend": _normalise_image_backend(
                    parsed.get("image_backend", defaults["image_backend"])
                ),
                "audio_backend": "gemini"
                if str(parsed.get("audio_backend", "")).lower() == "gemini"
                else "local",
            }
    except Exception:
        return defaults
    return defaults


async def set_runtime_backends(
    image_backend: ImageBackend | None = None,
    audio_backend: AudioBackend | None = None,
) -> dict[str, str]:
    """Persist preference changes when Redis is configured; otherwise return config."""

    current = await get_runtime_backends()
    if image_backend in ("comfyui", "gemini", "placeholder"):
        current["image_backend"] = image_backend
    if audio_backend in ("local", "gemini"):
        current["audio_backend"] = audio_backend

    redis_url = str(getattr(settings, "redis_url", "") or "").strip()
    if redis_url:
        try:
            from redis.asyncio import Redis

            client = Redis.from_url(redis_url)
            try:
                await client.set(RUNTIME_BACKENDS_KEY, json.dumps(current))
            finally:
                await client.aclose()
        except Exception:
            pass
    return current
