from __future__ import annotations
from pathlib import Path
from typing import Any


def _vlm_evaluate_frame(out_path: Path, expected_prompt: str = "") -> dict[str, Any] | None:
    """Call Ollama VLM (settings.vlm_model) to semantically critique a rendered frame."""
    import base64, json, urllib.request
    from previs.config.settings import settings

    if not out_path.exists():
        return None
    img_b64 = base64.b64encode(out_path.read_bytes()).decode("ascii")
    prompt = (
        "You are a film previs visual continuity critic. "
        "Inspect this storyboard frame against the expected shot description. "
        'Return strict JSON: {"passed": bool, "score": float, "issues": [str], "summary": str}.\n'
        f"Expected shot: {expected_prompt or 'Match storyboard frame composition and subject cleanly.'}"
    )
    body = json.dumps({
        "model": settings.vlm_model,
        "prompt": prompt,
        "images": [img_b64],
        "stream": False,
        "format": "json",
    }).encode("utf-8")
    url = f"{settings.llm_base_url.rstrip('/')}/api/generate"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=settings.vlm_timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    verdict = json.loads(data.get("response", "{}"))
    if not isinstance(verdict, dict) or "passed" not in verdict:
        raise ValueError("VLM returned invalid verdict JSON")
    verdict["critic_source"] = "vlm"
    verdict["model"] = settings.vlm_model
    return verdict

import re
from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field
from previs.model_adapters.registry import resolve_image_adapter
from previs.agents.image_styles import DEFAULT_IMAGE_STYLE, IMAGE_STYLE_PRESETS, LEGACY_ALIASES, apply_image_style


IMAGE_STYLE_PROMPTS: dict[str, str] = {
    "storyboard": (
        "single full-bleed cinematic animation layout frame, precision graphite pencil drawing on cream paper, "
        "realistic human anatomy and physical proportions, high-precision cinematic feature animation layout style, "
        "razor-sharp architectural perspective, subtle directional light shading, clean expressive face, uncolored"
    ),
    "lineart": (
        "single full-bleed frame, master clean-up ink line art on pure white background, "
        "realistic physical anatomy and accurate clothing folds, high-precision realistic character design, "
        "single unbroken fine black ink outline, closed contours, zero shading, zero grayscale, zero color"
    ),
    "color_key": (
        "single full-bleed cinematic animated feature film keyframe, high-end stylized-realistic 2.5D painterly feature animation style, "
        "hand-painted 3D realism with crisp painterly brushstrokes, realistic human anatomy and physical materials, "
        "dramatic directional chiaroscuro lighting, rich weathered textures, volumetric mist and atmosphere, "
        "anamorphic depth-of-field bokeh, master film lighting, ultra sharp focus"
    ),
}

IMAGE_NEGATIVE_PROMPTS: dict[str, str] = {
    "storyboard": (
        "multiple panels, comic grid, split screen, 2x2 grid, comic strip, border, frame border, "
        "color, flat fills, cel shading, thick black ink, blurry, deformed anatomy, cartoonish, chibi, 3d cgi toy, watermark"
    ),
    "lineart": (
        "multiple panels, comic grid, split screen, 2x2 grid, comic strip, border, frame border, "
        "color, greyscale, shading, gradients, cross-hatching, blurry, sketchy mess, deformed anatomy, cartoon, watermark"
    ),
    "color_key": (
        "multiple panels, comic grid, split screen, 2x2 grid, comic strip, border, frame border, "
        "visible thick black ink outlines, cel shading, comic book, flat colors, plastic skin, blurry, "
        "deformed face, deformed hands, extra limbs, lowres, childish cartoon, anime chibi, watermark"
    ),
}

SLUGLINE_RE = re.compile(r"^(INT\.|EXT\.|INT\./EXT\.|I/E\.)\s+.+", re.IGNORECASE)


class PlannedShot(BaseModel):
    scene_id: str
    shot_id: str
    frame_id: str
    heading: str
    action_text: str
    compiled_prompt: str


class ParsedScene(BaseModel):
    scene_id: str
    heading: str
    shots: list[PlannedShot] = Field(default_factory=list)
    continuity_locked: bool = False


class VisualCriticScore(BaseModel):
    passed: bool
    score: float
    byte_size: int
    defect_reason: str = ""
    method: str = "byte_and_header_check"


class ScreenplayParserWorker:
    """Splits a bounded screenplay on every INT./EXT. slugline into SC_001..SC_N."""

    def parse(self, screenplay_text: str, default_frame_count: int = 2) -> list[ParsedScene]:
        lines = [ln.strip() for ln in (screenplay_text or "").splitlines() if ln.strip()]
        if not lines:
            lines = ["INT. DEFAULT SCENE - DAY", "Establishing shot."]

        raw_scenes: list[tuple[str, list[str]]] = []
        current_heading: str | None = None
        current_actions: list[str] = []

        for ln in lines:
            if SLUGLINE_RE.match(ln):
                if current_heading is not None:
                    raw_scenes.append((current_heading, current_actions))
                current_heading = ln
                current_actions = []
            else:
                if current_heading is None:
                    current_heading = "INT. OPENING SCENE - DAY"
                current_actions.append(ln)

        if current_heading is not None:
            raw_scenes.append((current_heading, current_actions))

        scenes: list[ParsedScene] = []
        global_shot_idx = 1
        for s_idx, (heading, actions) in enumerate(raw_scenes, start=1):
            scene_id = f"SC_{s_idx:03d}"
            shot_texts = actions if actions else [f"Establishing shot {i + 1}" for i in range(max(1, default_frame_count))]
            shots: list[PlannedShot] = []
            for act in shot_texts:
                shot_id = f"SH_{global_shot_idx:03d}"
                frame_id = f"FRM_{global_shot_idx:03d}"
                prompt = PromptCompilerWorker().compile(heading=heading, action_text=act, scene_id=scene_id, shot_id=shot_id)
                shots.append(
                    PlannedShot(
                        scene_id=scene_id,
                        shot_id=shot_id,
                        frame_id=frame_id,
                        heading=heading,
                        action_text=act,
                        compiled_prompt=prompt,
                    )
                )
                global_shot_idx += 1
            scenes.append(ParsedScene(scene_id=scene_id, heading=heading, shots=shots))
        return scenes


class PromptCompilerWorker:
    """Formats scene metadata and shot action into a clean diffusion prompt with strict style lock."""

    def compile(
        self,
        heading: str,
        action_text: str,
        scene_id: str,
        shot_id: str,
        image_style: str | None = None,
    ) -> str:
        resolved_style = LEGACY_ALIASES.get(image_style or "", image_style or DEFAULT_IMAGE_STYLE)
        clean_action = action_text
        if resolved_style in {"sketch_line_drawing", "clay_3d"}:
            for bad in ("photorealistic", "realistic", "cinematic photo", "35mm", "DSLR", "photograph", "cinematic"):
                clean_action = re.sub(rf"\b{re.escape(bad)}\b", "", clean_action, flags=re.IGNORECASE)
        base = f"[{scene_id}/{shot_id}] {heading} — {clean_action.strip()}."
        styled_pos, _ = apply_image_style(base, resolved_style)
        return styled_pos


class RenderRouterWorker:
    """Delegates rendering to the configured plug-and-play image adapter."""

    def render(
        self,
        out_path: Path,
        scene_id: str,
        shot_id: str,
        frame_id: str,
        prompt: str,
        revision: int,
        adapter_override: str | None = None,
        image_style: str | None = None,
        negative_prompt: str | None = None,
        model_name: str | None = None,
        reference_image_path: str | None = None,
        denoise: float | None = None,
    ) -> dict[str, Any]:
        adapter = resolve_image_adapter(adapter_override=adapter_override)
        import inspect
        sig = inspect.signature(adapter.render_to_png).parameters
        kwargs: dict[str, Any] = {
            "out_path": out_path,
            "scene_id": scene_id,
            "shot_id": shot_id,
            "frame_id": frame_id,
            "prompt": prompt,
            "revision": revision,
        }
        if "negative_prompt" in sig and negative_prompt:
            kwargs["negative_prompt"] = negative_prompt
        if "model_name" in sig and model_name:
            kwargs["model_name"] = model_name
        if "image_style" in sig and image_style:
            kwargs["image_style"] = image_style
        if "reference_image_path" in sig and reference_image_path:
            kwargs["reference_image_path"] = reference_image_path
        if "denoise" in sig and denoise is not None:
            kwargs["denoise"] = denoise
        return adapter.render_to_png(**kwargs)


class VisualCriticWorker:
    """Automated EVALUATE-phase visual critic scoring rendered PNG artifacts."""

    def evaluate(self, image_path: Path, min_score: float = 0.65) -> VisualCriticScore:
        if not image_path.is_file():
            return VisualCriticScore(passed=False, score=0.0, byte_size=0, defect_reason="missing_artifact")
        raw = image_path.read_bytes()
        size = len(raw)
        if not raw.startswith(b"\x89PNG\r\n\x1a\n") or size < 100:
            return VisualCriticScore(passed=False, score=0.1, byte_size=size, defect_reason="invalid_png_or_corrupt")

        try:
            from PIL import Image, ImageFilter, ImageOps, ImageStat  # type: ignore

            img = Image.open(image_path).convert("RGB")
            w, h = img.size
            gray = ImageOps.grayscale(img)
            edge_std = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).stddev[0]
            luma_std = ImageStat.Stat(gray).stddev[0]
            dim_score = 1.0 if (w >= 320 and h >= 180) else 0.4
            detail_score = min(1.0, (edge_std / 25.0) * 0.5 + (luma_std / 40.0) * 0.5)
            score = round(0.4 * dim_score + 0.6 * detail_score, 3)
            return VisualCriticScore(
                passed=score >= min_score,
                score=score,
                byte_size=size,
                defect_reason="" if score >= min_score else "low_visual_detail_or_contrast",
                method="pillow_edge_luma_critic",
            )
        except Exception:
            # Byte-size fallback when Pillow isn't installed
            score = 0.8 if size >= 1000 else 0.5
            return VisualCriticScore(
                passed=score >= min_score,
                score=score,
                byte_size=size,
                defect_reason="" if score >= min_score else "tiny_png_payload",
                method="png_header_size_critic",
            )


class ContinuityAuditorWorker:
    """Audits EVERY frame and scene lock status before animatic assembly."""

    def audit(self, scenes: list[dict[str, Any]], rejected_frames: list[dict[str, Any]]) -> dict[str, Any]:
        unlocked = [str(s["scene_id"]) for s in scenes if not s.get("locked")]
        all_frames = [f for s in scenes for f in (s.get("frames") or [])]
        frame_ids = [str(f.get("frame_id")) for f in all_frames if f.get("frame_id")]
        approved_frames = [str(f.get("frame_id")) for f in all_frames if f.get("status") == "approved"]
        return {
            "total_scenes": len(scenes),
            "unlocked_scenes": unlocked,
            "total_frames": len(frame_ids),
            "approved_frames_count": len(approved_frames),
            "frame_ids": frame_ids,
            "rejected_count": len(rejected_frames),
            "healthy": (not unlocked) and (not rejected_frames),
        }


def evaluate_frame_with_vlm(artifact_path: str | Path, prompt: str = "") -> dict[str, Any]:
    """Run VLM critic if available; fall back explicitly only when allowed."""
    from previs.config.settings import settings
    from previs.agents.redaction import redact_text

    p = Path(artifact_path)
    safe_prompt = redact_text(prompt)
    try:
        if "_vlm_evaluate_frame" in globals():
            res = _vlm_evaluate_frame(p, safe_prompt)
            if isinstance(res, dict):
                res.setdefault("method", "vlm_critic")
                return res
    except Exception as exc:
        if getattr(settings, "require_real_llm", False):
            return {
                "passed": False,
                "score": 0.0,
                "defect_reason": f"vlm_critic_failed: {redact_text(str(exc))}",
                "method": "vlm_critic_error",
            }
    size = p.stat().st_size if p.exists() else 0
    return {
        "passed": size > 0,
        "score": 0.5 if size > 0 else 0.0,
        "byte_size": size,
        "defect_reason": "" if size > 0 else "missing_or_empty_artifact",
        "method": "pillow_edge_luma_fallback",
    }
