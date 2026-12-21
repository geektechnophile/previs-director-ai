from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from previs.config.settings import settings
from previs.model_adapters.comfyui_ipadapter import (
    find_approved_asset_reference_png,
    inject_ipadapter_into_workflow,
    upload_image_to_comfyui,
)
from previs.services.artifact_store import atomic_write_bytes


class AdapterUnavailableError(RuntimeError):
    """Raised in strict mode when an AI generation backend is unreachable or errors."""


class ImageAdapter(Protocol):
    adapter_name: str
    model_id: str
    is_placeholder: bool

    def render_to_png(
        self,
        out_path: Path,
        scene_id: str,
        shot_id: str,
        frame_id: str,
        prompt: str,
        revision: int,
        model_name: str | None = None,
    ) -> dict[str, Any]: ...


def _split_style_and_prompt(raw_prompt: str) -> tuple[str, str]:
    from previs.agents.workers import IMAGE_NEGATIVE_PROMPTS

    style_key = "storyboard"
    clean_prompt = raw_prompt
    m = re.search(r"\[STYLE:([^\]]+)\]", raw_prompt)
    if m:
        style_key = m.group(1).strip().lower()
        clean_prompt = raw_prompt.replace(m.group(0), "").strip()

    is_prop = "[ASSET_PROP]" in raw_prompt
    clean_prompt = clean_prompt.replace("[ASSET_PROP]", "").strip()
    clean_prompt = re.sub(r"\[SC_\d+/SH_\d+\]\s*", "", clean_prompt)
    clean_prompt = clean_prompt.replace("Cinematic storyboard framing, clear composition.", "")
    clean_prompt = clean_prompt.replace(" | Style: ", ", ").strip()

    neg = IMAGE_NEGATIVE_PROMPTS.get(style_key, "blurry, watermark, low quality, deformed")
    if is_prop:
        neg += ", person, human, man, woman, samurai, armor, warrior, sword, mannequin, hands, fingers, multiple views, turnaround, text, letters, numbers"
    return clean_prompt, neg


class ComfyUIHttpAdapter:
    def __init__(self, base_url: str | None = None, model_id: str | None = None) -> None:
        self.adapter_name = "comfyui_http"
        self.base_url = (
            base_url
            or os.getenv("COMFYUI_URL")
            or getattr(settings, "image_endpoint_url", None)
            or "http://host.docker.internal:8188"
        ).rstrip("/")
        self.model_id = (
            model_id
            or os.getenv("COMFYUI_CHECKPOINT")
            or getattr(settings, "image_model_id", None)
            or "sd_xl_base_1.0.safetensors"
        )
        self.is_placeholder = False

    def health_check(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base_url}/system_stats", timeout=3) as resp:
                return resp.status == 200
        except Exception:
            return False

    def render_to_png(
        self,
        out_path: Path,
        scene_id: str,
        shot_id: str,
        frame_id: str,
        prompt: str,
        revision: int,
        model_name: str | None = None,
    ) -> dict[str, Any]:
        pos_prompt, neg_prompt = _split_style_and_prompt(prompt)
        checkpoint = self.model_id
        if model_name:
            checkpoint, _mode = resolve_comfyui_checkpoint(model_name, base_url=self.base_url)
        # Deterministic seed (hash() is randomised per process via PYTHONHASHSEED).
        seed_key = hashlib.sha256(f"{scene_id}:{frame_id}".encode()).hexdigest()
        seed = 42000 + (int(seed_key[:8], 16) % 10000) + revision
        workflow = {
            "3": {
                "class_type": "KSampler",
                "inputs": {
                    "seed": seed,
                    "steps": 28,
                    "cfg": 6.0,
                    "sampler_name": "dpmpp_2m_sde",
                    "scheduler": "karras",
                    "denoise": 1.0,
                    "model": ["4", 0],
                    "positive": ["6", 0],
                    "negative": ["7", 0],
                    "latent_image": ["5", 0],
                },
            },
            "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
            "5": {
                "class_type": "EmptyLatentImage",
                "inputs": {"width": 1152, "height": 648, "batch_size": 1},
            },
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": pos_prompt, "clip": ["4", 1]}},
            "7": {"class_type": "CLIPTextEncode", "inputs": {"text": neg_prompt, "clip": ["4", 1]}},
            "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
            "9": {
                "class_type": "SaveImage",
                "inputs": {"filename_prefix": frame_id, "images": ["8", 0]},
            },
        }
        payload = json.dumps({"prompt": workflow}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/prompt",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.monotonic()
        with urllib.request.urlopen(req, timeout=30) as resp:
            prompt_id = json.loads(resp.read().decode("utf-8"))["prompt_id"]

        for _ in range(180):
            time.sleep(0.5)
            with urllib.request.urlopen(
                f"{self.base_url}/history/{prompt_id}", timeout=10
            ) as hresp:
                hist = json.loads(hresp.read().decode("utf-8"))
            if prompt_id in hist:
                images = hist[prompt_id].get("outputs", {}).get("9", {}).get("images", [])
                if images:
                    img = images[0]
                    q = f"filename={img['filename']}&subfolder={img.get('subfolder', '')}&type={img.get('type', 'output')}"
                    with urllib.request.urlopen(f"{self.base_url}/view?{q}", timeout=30) as iresp:
                        raw = iresp.read()
                    checksum = atomic_write_bytes(out_path, raw)
                    return {
                        "adapter": self.adapter_name,
                        "model_id": checkpoint,
                        "live_backend": True,
                        "is_placeholder": False,
                        "checksum_sha256": checksum,
                        "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
                    }
        raise AdapterUnavailableError(f"ComfyUI timed out waiting for prompt_id={prompt_id}")


class LocalPlaceholderAdapter:
    """Explicit placeholder adapter (never marked as real AI output)."""

    def __init__(self) -> None:
        self.adapter_name = "local_placeholder"
        self.model_id = "pillow_card_stub"
        self.is_placeholder = True

    def render_to_png(
        self,
        out_path: Path,
        scene_id: str,
        shot_id: str,
        frame_id: str,
        prompt: str,
        revision: int,
        model_name: str | None = None,
    ) -> dict[str, Any]:
        # Minimal valid 1x1 PNG placeholder bytes
        raw = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
        checksum = atomic_write_bytes(out_path, raw)
        return {
            "adapter": self.adapter_name,
            "model_id": self.model_id,
            "live_backend": False,
            "is_placeholder": True,
            "checksum_sha256": checksum,
            "elapsed_ms": 0.1,
        }


def resolve_image_adapter(
    adapter_override: str | None = None, strict: bool | None = None
) -> ImageAdapter:
    strict_mode = (
        (os.getenv("PREVIS_STRICT_BACKEND", "true").lower() == "true") if strict is None else strict
    )
    backend = (
        adapter_override
        or os.getenv("PREVIS_IMAGE_BACKEND")
        or getattr(settings, "image_backend", None)
        or "comfyui_http"
    ).lower()
    if backend in ("comfyui", "comfyui_http"):
        adapter = ComfyUIHttpAdapter()
        if strict_mode and not adapter.health_check():
            raise AdapterUnavailableError(
                f"ComfyUI unreachable at {adapter.base_url} (strict mode enabled)"
            )
        return adapter
    if strict_mode:
        raise AdapterUnavailableError(
            f"Unsupported or placeholder backend requested in strict mode: {backend}"
        )
    return LocalPlaceholderAdapter()


def apply_optional_ipadapter(
    workflow: dict, run_id: str | None = None, reference_image_path: str | None = None
) -> dict:
    """Uploads an approved Phase 1 master sheet PNG and attaches IP-Adapter nodes if ENABLE_IPADAPTER=true."""
    if os.getenv("ENABLE_IPADAPTER", "false").lower() not in {"1", "true", "yes"}:
        return workflow
    ref_path = reference_image_path or (
        find_approved_asset_reference_png(run_id) if run_id else None
    )
    if not ref_path:
        return workflow
    remote_name = upload_image_to_comfyui(ref_path)
    if not remote_name:
        return workflow
    return inject_ipadapter_into_workflow(workflow, remote_name)


def resolve_comfyui_checkpoint(
    model_name: str | None = None, base_url: str | None = None
) -> tuple[str, str]:
    """Maps a logical routing model_name to an installed ComfyUI checkpoint filename.

    Returns (checkpoint_filename, resolution_mode).
    """
    default_ckpt = os.getenv("COMFYUI_CHECKPOINT", "sd_xl_base_1.0.safetensors")
    model_map = {
        "z-image-turbo": os.getenv("COMFYUI_CKPT_Z_IMAGE_TURBO", "z_image_turbo.safetensors"),
        "sdxl-1.0": os.getenv("COMFYUI_CKPT_SDXL", default_ckpt),
        "flux-1-schnell": os.getenv("COMFYUI_CKPT_FLUX_SCHNELL", "flux1-schnell.safetensors"),
    }
    target = model_map.get(model_name or "", default_ckpt) if model_name else default_ckpt

    url = (base_url or os.getenv("COMFYUI_URL", "http://host.docker.internal:8188")).rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/object_info/CheckpointLoaderSimple", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        installed = (
            data.get("CheckpointLoaderSimple", {})
            .get("input", {})
            .get("required", {})
            .get("ckpt_name", [[]])[0]
        )
        if target in installed:
            return target, "exact_match"
        if default_ckpt in installed:
            return default_ckpt, f"fallback_default (missing {target})"
        if installed:
            return installed[0], f"fallback_first_installed (missing {target})"
    except Exception:
        pass
    return default_ckpt, "fallback_offline"
