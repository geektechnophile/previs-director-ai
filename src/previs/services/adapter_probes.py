"""Live adapter reachability probes for /health and the Studio status panel.

Installed-library presence (trimesh/cadquery/ffmpeg) is cheap to determine
locally. Remote services (ComfyUI, Ollama LLM/VLM) are probed with short
timeouts and cached briefly so /health stays responsive. A probe result is
always explicit: ``reachable`` true/false, or ``None`` when the integration
is not enabled in this profile (nothing was contacted).
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import time
import urllib.error
import urllib.request
from typing import Any

_CACHE: dict[str, Any] = {"at": 0.0, "key": None, "value": None}
_CACHE_TTL_S = 10.0


def clear_probe_cache() -> None:
    _CACHE["at"] = 0.0
    _CACHE["key"] = None
    _CACHE["value"] = None


def _http_get_json(url: str, timeout: float = 1.0) -> tuple[bool, dict[str, Any]]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - configured local services only
            body = resp.read(2_000_000)
        data = json.loads(body.decode("utf-8", "ignore") or "{}")
        return True, data if isinstance(data, dict) else {}
    except Exception:
        return False, {}


def _probe_comfyui(timeout: float = 1.5) -> dict[str, Any]:
    from previs.model_adapters.registry import ComfyUIHttpAdapter, _comfyui_candidates

    configured = ComfyUIHttpAdapter().base_url
    candidates = _comfyui_candidates(configured)
    env_override = bool(os.getenv("COMFYUI_URL") or os.getenv("PREVIS_IMAGE_BACKEND"))
    for candidate in candidates:
        ok, _ = _http_get_json(f"{candidate}/system_stats", timeout=timeout)
        if ok:
            return {
                "enabled": True,
                "configured_url": configured,
                "candidates": candidates,
                "reachable": True,
                "reachable_url": candidate,
                "explicitly_configured": env_override,
            }
    return {
        "enabled": True,
        "configured_url": configured,
        "candidates": candidates,
        "reachable": False,
        "reachable_url": None,
        "explicitly_configured": env_override,
    }


def _probe_ollama(kind: str, enabled: bool, base_url: str) -> dict[str, Any]:
    if not enabled:
        return {"enabled": False, "base_url": base_url.rstrip("/"), "reachable": None, "reason": "not_enabled_in_profile"}
    ok, _ = _http_get_json(f"{base_url.rstrip('/')}/api/tags", timeout=1.0)
    return {"enabled": True, "base_url": base_url.rstrip("/"), "reachable": ok}


def probe_adapters(*, force: bool = False) -> dict[str, Any]:
    """Return live reachability for every optional adapter. Cached for 10s."""

    from previs.config.settings import settings

    key = (
        os.getenv("COMFYUI_URL", ""),
        os.getenv("PREVIS_IMAGE_BACKEND", ""),
        settings.llm_base_url,
        settings.planner_backend,
        settings.vlm_enabled,
        settings.image3d_url or os.getenv("PREVIS_IMAGE3D_URL", ""),
    )
    now = time.monotonic()
    if not force and _CACHE["key"] == key and (now - float(_CACHE["at"])) < _CACHE_TTL_S and _CACHE["value"] is not None:
        return _CACHE["value"]  # type: ignore[return-value]

    image3d_url = (settings.image3d_url or os.getenv("PREVIS_IMAGE3D_URL") or "").strip()
    llm_enabled = (settings.planner_backend or "deterministic").strip().lower() == "llm"
    ffmpeg_path = shutil.which(os.getenv("PREVIS_FFMPEG") or settings.ffmpeg_path or "ffmpeg")
    if not ffmpeg_path:
        try:
            import imageio_ffmpeg  # type: ignore

            ffmpeg_path = str(imageio_ffmpeg.get_ffmpeg_exe())
        except Exception:
            ffmpeg_path = None

    value: dict[str, Any] = {
        "comfyui": _probe_comfyui(),
        "llm": {
            "kind": "ollama_planner",
            **_probe_ollama("llm", llm_enabled, settings.llm_base_url),
        },
        "vlm": {
            "kind": "ollama_vlm",
            **_probe_ollama("vlm", bool(settings.vlm_enabled), settings.llm_base_url),
        },
        "image_to_3d": {
            "enabled": bool(image3d_url),
            "configured_url": image3d_url or None,
            "reachable": (_http_get_json(f"{image3d_url.rstrip('/')}/health", timeout=1.0)[0] if image3d_url else None),
        },
        "trimesh": {"installed": importlib.util.find_spec("trimesh") is not None},
        "cadquery": {"installed": importlib.util.find_spec("cadquery") is not None},
        "ffmpeg": {"available": bool(ffmpeg_path), "path": ffmpeg_path},
        "kafka": {
            "enabled": bool(getattr(settings, "kafka_bootstrap_servers", "")),
            "bootstrap_servers": getattr(settings, "kafka_bootstrap_servers", "") or None,
            "reachable": None,
            "reason": "broker reachability is not probed synchronously; publisher reports per-send",
        },
    }
    _CACHE.update({"at": now, "key": key, "value": value})
    return value
