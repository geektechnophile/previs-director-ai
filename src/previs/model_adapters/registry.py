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
        negative_prompt: str | None = None,
        image_style: str | None = None,
        reference_image_path: str | None = None,
        denoise: float | None = None,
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


def comfyui_seed_for(scene_id: str, revision: int = 1) -> int:
    """Scene-stable ComfyUI seed.

    Every frame of a scene at the same revision shares one seed, so the
    latent noise field — and with it composition, architecture placement
    and character layout — starts from the same place instead of being
    re-rolled per frame (the old per-frame hash guaranteed unrelated
    frames). Regenerations step by 1000 to explore nearby variants.
    """
    base = 42000 + (int(hashlib.sha256((scene_id or "SC_001").encode("utf-8")).hexdigest()[:8], 16) % 10000)
    return base + max(0, int(revision or 1) - 1) * 1000


class ComfyUIHttpAdapter:
    def __init__(self, base_url: str | None = None, model_id: str | None = None) -> None:
        self.adapter_name = "comfyui_http"
        self.base_url = (base_url or os.getenv("COMFYUI_URL") or getattr(settings, "image_endpoint_url", None) or "http://host.docker.internal:8188").rstrip("/")
        self.model_id = model_id or os.getenv("COMFYUI_UNET_MODEL") or "z_image_turbo_bf16.safetensors"
        self.clip_model = os.getenv("COMFYUI_CLIP_MODEL", "qwen_3_4b.safetensors")
        self.vae_model = os.getenv("COMFYUI_VAE_MODEL", "ae.safetensors")
        self.flux_model = os.getenv("COMFYUI_FLUX_MODEL", "flux1-schnell-Q4_K_S.gguf")
        self.flux_clip_t5 = os.getenv("COMFYUI_FLUX_CLIP_T5", "t5-v1_1-xxl-encoder-Q4_K_S.gguf")
        self.flux_clip_l = os.getenv("COMFYUI_FLUX_CLIP_L", "clip_l.safetensors")
        self.is_placeholder = False

    def health_check(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base_url}/system_stats", timeout=3) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _upload_image_to_comfy(self, image_path: Path) -> str | None:
        """Upload a reference PNG to ComfyUI (/upload/image); None on failure."""
        from previs.model_adapters.comfyui_ipadapter import upload_image_to_comfyui

        return upload_image_to_comfyui(image_path, base_url=self.base_url)

    def render_to_png(
        self,
        out_path: Path,
        scene_id: str,
        shot_id: str,
        frame_id: str,
        prompt: str,
        revision: int,
        model_name: str | None = None,
        negative_prompt: str | None = None,
        image_style: str | None = None,
        reference_image_path: str | None = None,
        denoise: float | None = None,
    ) -> dict[str, Any]:
        pos_prompt, split_neg = _split_style_and_prompt(prompt)
        neg_parts = [n.strip() for n in (split_neg, negative_prompt or "") if n and n.strip()]
        neg_prompt = ", ".join(neg_parts)
        req_model = (model_name or "").lower()
        use_flux = "flux" in req_model
        use_sdxl = "sdxl" in req_model or "sd_xl" in req_model or (not req_model and self.model_id.lower().startswith("sd_xl"))
        seed = comfyui_seed_for(scene_id, revision)
        reference_uploaded_name: str | None = None
        workflow: dict[str, Any]
        if use_flux:
            active_model = self.flux_model
            workflow = {
                "3": {
                    "class_type": "KSampler",
                    "inputs": {
                        "seed": seed,
                        "steps": 4,
                        "cfg": 1.0,
                        "sampler_name": "euler",
                        "scheduler": "simple",
                        "denoise": 1.0,
                        "model": ["4", 0],
                        "positive": ["6", 0],
                        "negative": ["7", 0],
                        "latent_image": ["5", 0],
                    },
                },
                "4": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": active_model}},
                "10": {
                    "class_type": "DualCLIPLoaderGGUF",
                    "inputs": {
                        "clip_name1": self.flux_clip_t5,
                        "clip_name2": self.flux_clip_l,
                        "type": "flux",
                    },
                },
                "11": {"class_type": "VAELoader", "inputs": {"vae_name": self.vae_model}},
                "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 896, "height": 512, "batch_size": 1}},
                "6": {"class_type": "CLIPTextEncode", "inputs": {"text": pos_prompt, "clip": ["10", 0]}},
                "7": {"class_type": "CLIPTextEncode", "inputs": {"text": neg_prompt, "clip": ["10", 0]}},
                "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["11", 0]}},
                "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": frame_id, "images": ["8", 0]}},
            }
        elif use_sdxl:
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
                "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": resolve_comfyui_checkpoint(model_name, self.base_url)[0]}},
                "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 896, "height": 512, "batch_size": 1}},
                "6": {"class_type": "CLIPTextEncode", "inputs": {"text": pos_prompt, "clip": ["4", 1]}},
                "7": {"class_type": "CLIPTextEncode", "inputs": {"text": neg_prompt, "clip": ["4", 1]}},
                "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
                "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": frame_id, "images": ["8", 0]}},
            }
        else:
            workflow = {
                "3": {
                    "class_type": "KSampler",
                    "inputs": {
                        "seed": seed,
                        "steps": 6,
                        "cfg": 1.0,
                        "sampler_name": "res_multistep",
                        "scheduler": "simple",
                        "denoise": 1.0,
                        "model": ["4", 0],
                        "positive": ["6", 0],
                        "negative": ["7", 0],
                        "latent_image": ["5", 0],
                    },
                },
                "4": {"class_type": "UNETLoader", "inputs": {"unet_name": self.model_id, "weight_dtype": "fp8_e4m3fn"}},
                "10": {"class_type": "CLIPLoader", "inputs": {"clip_name": self.clip_model, "type": "lumina2"}},
                "11": {"class_type": "VAELoader", "inputs": {"vae_name": self.vae_model}},
                "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 1152, "height": 648, "batch_size": 1}},
                "6": {"class_type": "CLIPTextEncode", "inputs": {"text": pos_prompt, "clip": ["10", 0]}},
                "7": {"class_type": "CLIPTextEncode", "inputs": {"text": neg_prompt, "clip": ["10", 0]}},
                "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["11", 0]}},
                "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": frame_id, "images": ["8", 0]}},
            }
        if reference_image_path:
            reference_uploaded_name = self._upload_image_to_comfy(Path(reference_image_path))
            if reference_uploaded_name:
                vae_source = ["4", 2] if use_sdxl and not use_flux else ["11", 0]
                workflow["12"] = {"class_type": "LoadImage", "inputs": {"image": reference_uploaded_name}}
                # Lock the canvas to the workflow's latent size: without
                # this the output inherits the reference sheet's dimensions,
                # so frames drift in aspect/size (letterboxing, mismatched
                # animatic frames) whenever the reference changes.
                _canvas = workflow["5"]["inputs"]
                workflow["14"] = {
                    "class_type": "ImageScale",
                    "inputs": {
                        "image": ["12", 0],
                        "upscale_method": "lanczos",
                        "width": int(_canvas.get("width", 896)),
                        "height": int(_canvas.get("height", 512)),
                        "crop": "center",
                    },
                }
                workflow["13"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["14", 0], "vae": vae_source}}
                workflow["3"]["inputs"]["latent_image"] = ["13", 0]
                workflow["3"]["inputs"]["denoise"] = float(denoise if denoise is not None else 0.65)

        payload = json.dumps({"prompt": workflow}).encode("utf-8")
        req = urllib.request.Request(f"{self.base_url}/prompt", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        t0 = time.monotonic()
        with urllib.request.urlopen(req, timeout=30) as resp:
            prompt_id = json.loads(resp.read().decode("utf-8"))["prompt_id"]

        for _ in range(600):
            time.sleep(0.5)
            try:
                with urllib.request.urlopen(f"{self.base_url}/history/{prompt_id}", timeout=15) as hresp:
                    hist = json.loads(hresp.read().decode("utf-8"))
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(1.0)
                continue
            if prompt_id in hist:
                images = hist[prompt_id].get("outputs", {}).get("9", {}).get("images", [])
                if images:
                    img = images[0]
                    q = f"filename={img['filename']}&subfolder={img.get('subfolder','')}&type={img.get('type','output')}"
                    with urllib.request.urlopen(f"{self.base_url}/view?{q}", timeout=30) as iresp:
                        raw = iresp.read()
                    checksum = atomic_write_bytes(out_path, raw)
                    return {
                        "adapter": self.adapter_name,
                        "seed": seed,
                        "model_id": (self.flux_model if use_flux else self.model_id),
                        "live_backend": True,
                        "is_placeholder": False,
                        "checksum_sha256": checksum,
                        "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
                        "reference_image_path": reference_image_path,
                        "reference_uploaded": reference_uploaded_name,
                    }
        raise AdapterUnavailableError(f"ComfyUI timed out waiting for prompt_id={prompt_id}")


class LocalPlaceholderAdapter:
    """Explicit demo placeholder adapter (never marked as real AI output)."""

    def __init__(self, fallback_reason: str | None = None, requested_backend: str | None = None) -> None:
        self.adapter_name = "local_placeholder"
        self.model_id = "pillow_card_stub"
        self.is_placeholder = True
        # Set when a real backend was requested but unavailable; surfaced in
        # render metadata so the substitution is impossible to miss.
        self.fallback_reason = fallback_reason
        self.requested_backend = requested_backend

    def health_check(self) -> bool:
        return True

    def render_to_png(
        self,
        out_path: Path,
        scene_id: str,
        shot_id: str,
        frame_id: str,
        prompt: str,
        revision: int,
        model_name: str | None = None,
        negative_prompt: str | None = None,
        image_style: str | None = None,
        reference_image_path: str | None = None,
        denoise: float | None = None,
    ) -> dict[str, Any]:
        import hashlib
        import textwrap

        from PIL import Image, ImageDraw, ImageFont
        seed_src = f"{scene_id}:{shot_id}:{frame_id}:{revision}:{prompt}".encode("utf-8")
        seed = int.from_bytes(hashlib.sha256(seed_src).digest()[:3], "big")
        width, height = 1152, 648
        base = (28 + seed % 50, 34 + (seed >> 3) % 60, 48 + (seed >> 7) % 70)
        img = Image.new("RGB", (width, height), base)
        draw = ImageDraw.Draw(img)
        # Deterministic geometric composition with enough edges/contrast for
        # the technical Pillow critic. This remains a placeholder card.
        for i in range(18):
            x = (seed * (i + 3)) % width
            y = (seed * (i + 5) * 7) % height
            w = 60 + ((seed >> (i % 8)) % 180)
            h = 35 + ((seed >> (i % 6)) % 120)
            color = ((seed >> (i % 10)) % 210 + 30, (seed >> (i % 7)) % 210 + 30, (seed >> (i % 5)) % 210 + 30)
            if i % 3 == 0:
                draw.rectangle([x, y, x + w, y + h], outline=color, width=4)
            elif i % 3 == 1:
                draw.ellipse([x, y, x + w, y + h], outline=color, width=4)
            else:
                draw.line([(x, y), (x + w, y + h // 2), (x, y + h)], fill=color, width=5)
        draw.rectangle([0, 0, width - 1, height - 1], outline=(240, 240, 235), width=6)
        draw.rectangle([0, height - 150, width, height], fill=(12, 14, 24))
        try:
            font = ImageFont.load_default(size=34)
            small = ImageFont.load_default(size=24)
        except TypeError:
            font = ImageFont.load_default()
            small = font
        label = f"PLACEHOLDER  {scene_id} / {shot_id} / {frame_id}  rev {revision}"
        draw.text((36, height - 132), label, fill=(255, 220, 120), font=font)
        excerpt = " ".join(str(prompt).split())[:180]
        for j, line in enumerate(textwrap.wrap(excerpt, width=92)[:3]):
            draw.text((36, height - 88 + j * 30), line, fill=(225, 232, 245), font=small)
        checksum = atomic_write_bytes(out_path, _png_bytes(img))
        meta: dict[str, Any] = {
            "adapter": self.adapter_name,
            "model_id": self.model_id,
            "live_backend": False,
            "is_placeholder": True,
            "placeholder_mode": "demo_profile",
            "seed": seed,
            "checksum_sha256": checksum,
            "elapsed_ms": 1.0,
        }
        if self.fallback_reason:
            meta["fallback_reason"] = self.fallback_reason
            meta["requested_backend"] = self.requested_backend or "comfyui"
        return meta


def _png_bytes(img) -> bytes:
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _comfyui_candidates(configured_url: str) -> list[str]:
    """Ordered ComfyUI base URLs to probe for health.

    The built-in default (``host.docker.internal:8188``) targets
    API-in-Docker -> ComfyUI-on-host. When the API runs directly on the
    host, that name usually does not resolve, so fall back to the
    same-host address. Any other explicitly configured URL is respected
    exactly as given (no surprise fallback).
    """

    from urllib.parse import urlparse

    base = configured_url.rstrip("/")
    candidates = [base]
    if (urlparse(base).hostname or "").lower() == "host.docker.internal":
        local = "http://127.0.0.1:8188"
        if local not in candidates:
            candidates.append(local)
    return candidates


def resolve_image_adapter(adapter_override: str | None = None, strict: bool | None = None) -> ImageAdapter:
    """Resolve an image adapter without pretending unavailable services ran.

    Resolution order: per-request ``adapter_override`` > ``PREVIS_IMAGE_BACKEND``
    > settings. When ComfyUI was *explicitly* requested (per-request override
    or env var) but is unreachable, this raises loudly instead of silently
    substituting placeholder cards — the user explicitly asked for real
    generation. Substitution only happens for the implicit settings default,
    and then the placeholder carries a ``fallback_reason`` in its metadata.
    """
    strict_mode = settings.require_real_image_backend if strict is None else strict
    explicitly_requested = bool(adapter_override or os.getenv("PREVIS_IMAGE_BACKEND"))
    backend_raw = (
        adapter_override
        or os.getenv("PREVIS_IMAGE_BACKEND")
        or settings.image_backend
        or settings.image_gen_backend
        or "placeholder"
    )
    backend = str(backend_raw).strip().lower()
    if backend in {"placeholder", "local_placeholder", "pillow_card_stub"}:
        if strict_mode:
            raise AdapterUnavailableError("Placeholder backend requested while strict/real backend mode is enabled")
        return LocalPlaceholderAdapter()
    if backend in {"comfyui", "comfyui_http"}:
        tried: list[str] = []
        for candidate in _comfyui_candidates(ComfyUIHttpAdapter().base_url):
            adapter = ComfyUIHttpAdapter(base_url=candidate)
            tried.append(candidate)
            if adapter.health_check():
                return adapter
        reason = (
            f"ComfyUI unreachable at {', '.join(tried)} "
            "(is ComfyUI running? set COMFYUI_URL to its address, "
            "e.g. http://127.0.0.1:8188 on the same host or http://host.docker.internal:8188 from a container)"
        )
        if strict_mode or explicitly_requested:
            raise AdapterUnavailableError(reason)
        return LocalPlaceholderAdapter(fallback_reason=reason, requested_backend="comfyui")
    if backend == "gemini":
        raise AdapterUnavailableError("Gemini image adapter is not implemented in this codebase; configure ComfyUI or placeholder")
    raise AdapterUnavailableError(f"Unsupported image backend requested: {backend}")


def apply_optional_ipadapter(workflow: dict, run_id: str | None = None, reference_image_path: str | None = None) -> dict:
    """Uploads an approved Phase 1 master sheet PNG and attaches IP-Adapter nodes if ENABLE_IPADAPTER=true."""
    import os
    if os.getenv("ENABLE_IPADAPTER", "false").lower() not in {"1", "true", "yes"}:
        return workflow
    from previs.model_adapters.comfyui_ipadapter import (
        find_approved_asset_reference_png,
        inject_ipadapter_into_workflow,
        upload_image_to_comfyui,
    )
    ref_path = reference_image_path or (find_approved_asset_reference_png(run_id) if run_id else None)
    if not ref_path:
        return workflow
    remote_name = upload_image_to_comfyui(ref_path)
    if not remote_name:
        return workflow
    return inject_ipadapter_into_workflow(workflow, remote_name)


def resolve_comfyui_checkpoint(model_name: str | None = None, base_url: str | None = None) -> tuple[str, str]:
    """Maps a logical routing model_name to an installed ComfyUI checkpoint filename.

    Returns (checkpoint_filename, resolution_mode).
    """
    import json
    import os
    import urllib.request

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
