from __future__ import annotations

import asyncio
import base64
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from previs.agents.image_styles import (
    DEFAULT_IMAGE_STYLE,
    IMAGE_STYLE_PRESETS,
    LEGACY_ALIASES,
    apply_image_style,
)
from previs.model_adapters.registry import resolve_image_adapter


def _vlm_evaluate_frame(out_path: Path, expected_prompt: str = "") -> dict[str, Any] | None:
    """Call Ollama VLM (settings.vlm_model) to semantically critique a rendered frame."""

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
    body = json.dumps(
        {
            "model": settings.vlm_model,
            "prompt": prompt,
            "images": [img_b64],
            "stream": False,
            "format": "json",
        }
    ).encode("utf-8")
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

for _canonical_key, _preset in IMAGE_STYLE_PRESETS.items():
    IMAGE_STYLE_PROMPTS.setdefault(_canonical_key, _preset["positive"])

IMAGE_NEGATIVE_PROMPTS: dict[str, str] = {
    "storyboard": (
        "multiple panels, comic grid, split screen, 2x2 grid, comic strip, border, frame border, "
        "color, flat fills, cel shading, thick black ink, blurry, deformed anatomy, cartoonish, chibi, 3d cgi toy, watermark"
    ),
    "lineart": (
        "multiple panels, comic grid, split screen, 2x2 grid, comic strip, border, frame border, "
        "multiple panels, color, greyscale, shading, gradients, cross-hatching, blurry, sketchy mess, deformed anatomy, cartoon, watermark"
    ),
    "color_key": (
        "multiple panels, comic grid, split screen, 2x2 grid, comic strip, border, frame border, "
        "visible thick black ink outlines, cel shading, comic book, flat colors, plastic skin, blurry, "
        "deformed face, deformed hands, extra limbs, lowres, childish cartoon, anime chibi, watermark"
    ),
}

for _canonical_key, _preset in IMAGE_STYLE_PRESETS.items():
    IMAGE_NEGATIVE_PROMPTS.setdefault(_canonical_key, _preset["negative"])

SLUGLINE_RE = re.compile(
    r"^(INT\.|EXT\.|INT\./EXT\.|EXT\./INT\.|I/E\.)\s+.+"
    r"|^(BEGIN MONTAGE|MONTAGE|SERIES OF SHOTS)\b.*$",
    re.IGNORECASE,
)
DIRECTIVE_RE = re.compile(r"^\[([A-Z_]+):\s*(.+)\]$")
TRANSITION_RE = re.compile(
    r"^(CUT TO:|CUT TO BLACK\.?|FADE (IN|OUT)\.?|FADE TO BLACK\.?|DISSOLVE TO:|"
    r"SMASH CUT:|MATCH CUT:|JUMP CUT:?|SMOKE CUT:|INTERCUT( TO)?:?|END MONTAGE)$",
    re.IGNORECASE,
)
CAMERA_CUE_RE = re.compile(
    r"\b(wide shot|close-up|closeup|medium shot|extreme close-up|establishing shot|"
    r"aerial shot|overhead shot|low-angle|high-angle|bird'?s-eye|worm'?s-eye|"
    r"over-the-shoulder|over the shoulder|POV|insert shot|tracking shot|dolly|"
    r"crane shot|pan to|tilt to|push in|pull back)\b",
    re.IGNORECASE,
)
CHARACTER_CUE_RE = re.compile(r"^([A-Z][A-Z0-9 _'\-]{0,34})(?:\s*\([^)]*\))?(?:\s*\(CONT'?D\))?\s*(\^)?$")


class PlannedShot(BaseModel):
    scene_id: str
    shot_id: str
    frame_id: str
    heading: str
    action_text: str
    compiled_prompt: str
    dialogue_text: str = ""
    speakers: list[str] = Field(default_factory=list)
    camera_cue: str = ""
    # Structured camera intent derived deterministically from the cue text.
    # These are planning metadata (lens/height/angles), not a solver claim.
    lens_mm: float = 35.0
    camera_height_m: float = 1.6
    azimuth_deg: float = 0.0
    elevation_deg: float = 0.0
    framing: str = "medium"
    movement: str = "static"
    axis_id: str = "AXIS_1"
    axis_deg: float = 0.0
    screen_direction: str = "left_to_right"
    referenced_asset_ids: list[str] = Field(default_factory=list)
    source_start_line: int | None = None
    source_end_line: int | None = None
    directives: dict[str, str] = Field(default_factory=dict)


class ParsedScene(BaseModel):
    scene_id: str
    heading: str
    shots: list[PlannedShot] = Field(default_factory=list)
    continuity_locked: bool = False
    directives: dict[str, str] = Field(default_factory=dict)
    source_start_line: int | None = None
    source_end_line: int | None = None


class VisualCriticScore(BaseModel):
    passed: bool
    score: float
    byte_size: int
    defect_reason: str = ""
    method: str = "byte_and_header_check"
    issues: list[str] = Field(default_factory=list)


def _is_character_cue(line: str, next_line: str | None) -> bool:
    text = line.strip()
    if not text or len(text) > 38 or text.endswith("."):
        return False
    if SLUGLINE_RE.match(text) or DIRECTIVE_RE.match(text) or TRANSITION_RE.match(text):
        return False
    if not CHARACTER_CUE_RE.match(text):
        return False
    # Heuristic guard: a cue is short, mostly uppercase/name-like, and is
    # followed by dialogue content rather than another obvious action slug.
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / max(1, len(letters)) < 0.75:
        return False
    if next_line is None or not next_line.strip():
        return False
    nxt = next_line.strip()
    if SLUGLINE_RE.match(nxt) or DIRECTIVE_RE.match(nxt) or TRANSITION_RE.match(nxt):
        return False
    return True


def _split_action_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return parts or ([text.strip()] if text.strip() else [])


_FRAMING_BY_CUE: tuple[tuple[str, str, float, float], ...] = (
    # (cue substring, framing, default lens mm, elevation deg)
    ("extreme close-up", "extreme_close_up", 85.0, 0.0),
    ("close-up", "close_up", 85.0, 0.0),
    ("closeup", "close_up", 85.0, 0.0),
    ("establishing", "wide", 24.0, 5.0),
    ("wide shot", "wide", 24.0, 5.0),
    ("aerial", "aerial", 24.0, 65.0),
    ("bird", "aerial", 24.0, 70.0),
    ("overhead", "top_down", 35.0, 85.0),
    ("worm", "low_angle", 24.0, -45.0),
    ("low-angle", "low_angle", 28.0, -25.0),
    ("high-angle", "high_angle", 35.0, 30.0),
    ("over-the-shoulder", "over_the_shoulder", 50.0, 10.0),
    ("over the shoulder", "over_the_shoulder", 50.0, 10.0),
    ("medium shot", "medium", 50.0, 0.0),
    ("insert shot", "insert", 85.0, 15.0),
    ("pov", "pov", 28.0, 0.0),
    # Action-aware defaults (checked last, so explicit framing cues win):
    # physical action needs a wider frame than the medium-shot default,
    # and rooftops are naturally covered from a raised angle.
    ("leap", "wide", 35.0, 10.0),
    ("jump", "wide", 35.0, 10.0),
    ("sprint", "wide", 35.0, 5.0),
    ("running", "wide", 35.0, 5.0),
    ("chase", "wide", 35.0, 5.0),
    ("flee", "wide", 35.0, 5.0),
)

_MOVEMENT_BY_CUE: tuple[tuple[str, str], ...] = (
    ("tracking", "tracking"), ("dolly", "dolly_in"), ("push in", "push_in"),
    ("pull back", "pull_back"), ("crane", "crane"), ("pan to", "pan"),
    ("tilt to", "tilt"),
)


def derive_camera_fields(cue: str, action_text: str = "") -> dict[str, Any]:
    """Derive structured camera intent from cue text (deterministic rules)."""

    text = f"{cue} {action_text}".lower()
    framing, lens_mm, elevation = "medium", 50.0, 0.0
    for needle, fr, lens, elev in _FRAMING_BY_CUE:
        if needle in text:
            framing, lens_mm, elevation = fr, lens, elev
            break
    movement = "static"
    for needle, mv in _MOVEMENT_BY_CUE:
        if needle in text:
            movement = mv
            break
    height = 1.6
    if elevation <= -25:
        height = 0.4
    elif elevation >= 60:
        height = 12.0
    elif elevation >= 25:
        height = 3.2
    if framing == "aerial":
        height = 30.0
    return {
        "lens_mm": lens_mm,
        "camera_height_m": height,
        "azimuth_deg": 0.0,
        "elevation_deg": elevation,
        "framing": framing,
        "movement": movement,
        "axis_id": "AXIS_1",
        "axis_deg": 0.0,
        "screen_direction": "left_to_right",
    }


class ScreenplayParserWorker:
    """Canonical deterministic Fountain-ish storyboard parser.

    It groups dialogue with the shot it belongs to and splits action into
    shots at explicit camera cues. Source line numbers are preserved so asset
    extraction and audits can cite the screenplay.
    """

    def parse(
        self,
        screenplay_text: str,
        default_frame_count: int = 2,
        image_style: str | None = None,
    ) -> list[ParsedScene]:
        raw_lines = [line.rstrip() for line in (screenplay_text or "").splitlines()]
        # Keep blank lines: in Fountain a blank line terminates dialogue and
        # usually separates action paragraphs/shots.
        meaningful = [(idx + 1, line.strip()) for idx, line in enumerate(raw_lines)]
        if not any(text for _no, text in meaningful):
            meaningful = [(1, "INT. DEFAULT SCENE - DAY"), (2, "Establishing shot.")]

        scenes: list[ParsedScene] = []
        scene_id_counter = 0
        shot_counter = 1

        current_heading: str | None = None
        current_scene_id = "SC_001"
        current_start: int | None = None
        current_end: int | None = None
        current_directives: dict[str, str] = {}
        shot_blocks: list[dict[str, Any]] = []
        force_new_block = False

        def flush_scene() -> None:
            nonlocal shot_counter
            if current_heading is None:
                return
            shots: list[PlannedShot] = []
            frame_count = default_frame_count
            raw_frame_count = current_directives.get("FRAME_COUNT")
            if raw_frame_count:
                try:
                    frame_count = max(1, int(raw_frame_count))
                except Exception:
                    frame_count = default_frame_count
            blocks = shot_blocks or [
                {
                    "action": f"Establishing shot {i + 1}."
                    for i in range(max(1, frame_count))
                }
                for i in range(0)
            ]
            if not blocks:
                blocks = [
                    {"action": f"Establishing shot {i + 1}.", "dialogue": "", "start": current_start, "end": current_end}
                    for i in range(max(1, frame_count))
                ]
            for block in blocks:
                shot_id = f"SH_{shot_counter:03d}"
                frame_id = f"FRM_{shot_counter:03d}"
                shot_counter += 1
                action_text = str(block.get("action") or "").strip()
                dialogue_text = str(block.get("dialogue") or "").strip()
                if dialogue_text and dialogue_text not in action_text:
                    action_text = f"{action_text} Dialogue: {dialogue_text}".strip()
                cue_match = CAMERA_CUE_RE.search(action_text)
                prompt = PromptCompilerWorker().compile(
                    heading=current_heading,
                    action_text=action_text,
                    scene_id=current_scene_id,
                    shot_id=shot_id,
                    image_style=image_style,
                )
                cue_text = cue_match.group(1) if cue_match else ""
                shots.append(
                    PlannedShot(
                        scene_id=current_scene_id,
                        shot_id=shot_id,
                        frame_id=frame_id,
                        heading=current_heading,
                        action_text=action_text,
                        compiled_prompt=prompt,
                        dialogue_text=dialogue_text,
                        speakers=list(block.get("speakers") or []),
                        camera_cue=cue_text,
                        **derive_camera_fields(cue_text, action_text),
                        source_start_line=block.get("start"),
                        source_end_line=block.get("end"),
                        directives=dict(current_directives),
                    )
                )
            scenes.append(
                ParsedScene(
                    scene_id=current_scene_id,
                    heading=current_heading,
                    shots=shots,
                    directives=dict(current_directives),
                    source_start_line=current_start,
                    source_end_line=current_end,
                )
            )

        def new_block(action: str, line_no: int) -> dict[str, Any]:
            return {"action": action, "dialogue": "", "start": line_no, "end": line_no}

        def add_action(action: str, line_no: int) -> None:
            nonlocal force_new_block
            sentences = _split_action_sentences(action)
            for sentence_idx, sentence in enumerate(sentences):
                is_camera = bool(CAMERA_CUE_RE.search(sentence))
                if shot_blocks and force_new_block and sentence_idx == 0:
                    shot_blocks.append(new_block(sentence, line_no))
                    force_new_block = False
                elif shot_blocks and is_camera and shot_blocks[-1].get("action"):
                    # A new explicit camera sentence starts a new shot, even
                    # inside the same paragraph.
                    shot_blocks.append(new_block(sentence, line_no))
                elif shot_blocks:
                    current = shot_blocks[-1]
                    current["action"] = f"{current['action']} {sentence}".strip()
                    current["end"] = line_no
                else:
                    shot_blocks.append(new_block(sentence, line_no))

        def add_dialogue(speaker: str, parenthetical: str, text: str, start_line: int, end_line: int) -> None:
            rendered = f"{speaker}" + (f" ({parenthetical})" if parenthetical else "") + f": {text}"
            if shot_blocks:
                current = shot_blocks[-1]
                current["dialogue"] = f"{current.get('dialogue','')} {rendered}".strip()
                current["end"] = end_line
                speakers = current.setdefault("speakers", [])
                if speaker and speaker not in speakers:
                    speakers.append(speaker)
            else:
                block = new_block(rendered, start_line)
                block["dialogue"] = rendered
                block["speakers"] = [speaker] if speaker else []
                block["end"] = end_line
                shot_blocks.append(block)

        i = 0
        while i < len(meaningful):
            line_no, line = meaningful[i]
            if not line:
                if current_heading is not None and shot_blocks:
                    force_new_block = True
                i += 1
                continue
            if SLUGLINE_RE.match(line):
                flush_scene()
                scene_id_counter += 1
                current_scene_id = f"SC_{scene_id_counter:03d}"
                current_heading = line
                current_start = line_no
                current_end = line_no
                current_directives = {}
                shot_blocks = []
                force_new_block = False
                i += 1
                continue

            if current_heading is None:
                scene_id_counter = 1
                current_scene_id = "SC_001"
                current_heading = "INT. OPENING SCENE - DAY"
                current_start = line_no
                current_end = line_no
                current_directives = {}
                shot_blocks = []

            directive = DIRECTIVE_RE.match(line)
            if directive:
                current_directives[directive.group(1).strip()] = directive.group(2).strip()
                current_end = line_no
                i += 1
                continue

            if TRANSITION_RE.match(line):
                current_directives["TRANSITION"] = line
                current_end = line_no
                i += 1
                continue

            next_text = next((txt for _no, txt in meaningful[i + 1:] if txt), None)
            if _is_character_cue(line, next_text):
                speaker = re.sub(r"\s*\([^)]*\)\s*(\^)?$", "", line).strip()
                if speaker.endswith("^"):
                    speaker = speaker[:-1].strip()
                parenthetical = ""
                spoken: list[str] = []
                start_line = line_no
                end_line = line_no
                i += 1
                while i < len(meaningful):
                    d_line_no, d_line = meaningful[i]
                    if not d_line:
                        break
                    # Dialogue ends at a blank line (standard Fountain), or
                    # defensively at the next slug/directive/transition/cue.
                    if spoken and (SLUGLINE_RE.match(d_line) or DIRECTIVE_RE.match(d_line) or TRANSITION_RE.match(d_line)):
                        break
                    if spoken and _is_character_cue(
                        d_line, next((txt for _no, txt in meaningful[i + 1:] if txt), None)
                    ):
                        break
                    if d_line == "^^":
                        # Fountain dual-dialogue column separator: not spoken text.
                        end_line = d_line_no
                        i += 1
                        continue
                    if d_line.startswith("(") and d_line.endswith(")"):
                        parenthetical = d_line.strip()[1:-1].strip()
                    else:
                        spoken.append(d_line)
                    end_line = d_line_no
                    i += 1
                if spoken:
                    add_dialogue(speaker, parenthetical, " ".join(spoken), start_line, end_line)
                current_end = end_line
                continue

            add_action(line, line_no)
            current_end = line_no
            i += 1

        flush_scene()
        if not scenes:
            scenes.append(
                ParsedScene(
                    scene_id="SC_001",
                    heading="INT. DEFAULT SCENE - DAY",
                    shots=[
                        PlannedShot(
                            scene_id="SC_001",
                            shot_id="SH_001",
                            frame_id="FRM_001",
                            heading="INT. DEFAULT SCENE - DAY",
                            action_text="Establishing shot.",
                            compiled_prompt=PromptCompilerWorker().compile(
                                heading="INT. DEFAULT SCENE - DAY",
                                action_text="Establishing shot.",
                                scene_id="SC_001",
                                shot_id="SH_001",
                                image_style=image_style,
                            ),
                        )
                    ],
                )
            )
        return scenes


class PromptCompilerWorker:
    """Formats scene metadata and shot action into a diffusion prompt."""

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
    """Delegates rendering to the configured typed image adapter."""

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
        return adapter.render_to_png(
            out_path=out_path,
            scene_id=scene_id,
            shot_id=shot_id,
            frame_id=frame_id,
            prompt=prompt,
            revision=revision,
            negative_prompt=negative_prompt,
            model_name=model_name,
            image_style=image_style,
            reference_image_path=reference_image_path,
            denoise=denoise,
        )


class VisualCriticWorker:
    """Pillow-based technical critic. Semantic VLM critique is separate."""

    def evaluate(self, image_path: Path, min_score: float = 0.65) -> VisualCriticScore:
        if not image_path.is_file():
            return VisualCriticScore(passed=False, score=0.0, byte_size=0, defect_reason="missing_artifact", issues=["missing_artifact"])
        raw = image_path.read_bytes()
        size = len(raw)
        if not raw.startswith(b"\x89PNG\r\n\x1a\n") or size < 100:
            return VisualCriticScore(
                passed=False,
                score=0.1,
                byte_size=size,
                defect_reason="invalid_png_or_corrupt",
                issues=["invalid_png_or_corrupt"],
            )
        try:
            from PIL import Image, ImageFilter, ImageOps, ImageStat

            with Image.open(image_path) as opened:
                img = opened.convert("RGB")
                w, h = img.size
                gray = ImageOps.grayscale(img)
                edge_std = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).stddev[0]
                luma_std = ImageStat.Stat(gray).stddev[0]
            dim_ok = w >= 320 and h >= 180
            dim_score = 1.0 if dim_ok else 0.4
            detail_score = min(1.0, (edge_std / 25.0) * 0.5 + (luma_std / 40.0) * 0.5)
            score = round(0.4 * dim_score + 0.6 * detail_score, 3)
            if not dim_ok:
                # Hard floor: detail can never compensate for a frame that
                # is too small to use (labelled-set false-pass fix).
                return VisualCriticScore(
                    passed=False,
                    score=min(score, 0.4),
                    byte_size=size,
                    defect_reason="below_min_dimensions",
                    method="pillow_edge_luma_critic",
                    issues=["below_min_dimensions"],
                )
            passed = score >= min_score
            defects = [] if passed else ["low_visual_detail_or_contrast"]
            return VisualCriticScore(
                passed=passed,
                score=score,
                byte_size=size,
                defect_reason="" if passed else "low_visual_detail_or_contrast",
                method="pillow_edge_luma_critic",
                issues=defects,
            )
        except Exception:
            # Undecodable image: fail closed. (The previous size-based
            # fallback could pass a truncated PNG with a valid header.)
            return VisualCriticScore(
                passed=False,
                score=0.1,
                byte_size=size,
                defect_reason="image_decode_failed",
                method="pillow_edge_luma_critic",
                issues=["image_decode_failed"],
            )


class ContinuityAuditorWorker:
    """Audits scene locks, rejected reviews and critic-flagged frames."""

    def audit(self, scenes: list[dict[str, Any]], rejected_frames: list[dict[str, Any]]) -> dict[str, Any]:
        unlocked = [str(s["scene_id"]) for s in scenes if not s.get("locked")]
        all_frames = [f for s in scenes for f in (s.get("frames") or [])]
        frame_ids = [str(f.get("frame_id")) for f in all_frames if f.get("frame_id")]
        approved_frames = [str(f.get("frame_id")) for f in all_frames if f.get("status") == "approved"]
        flagged_frames = [f for f in all_frames if f.get("status") == "flagged"]
        return {
            "total_scenes": len(scenes),
            "unlocked_scenes": unlocked,
            "total_frames": len(frame_ids),
            "approved_frames_count": len(approved_frames),
            "flagged_frames": flagged_frames,
            "flagged_frames_count": len(flagged_frames),
            "frame_ids": frame_ids,
            "rejected_count": len(rejected_frames),
            # "healthy" means lockable: no rejected or critic-flagged frames.
            # (An unlocked scene is expected pre-lock; requiring it to already
            # be locked would make locking impossible.)
            "healthy": (not rejected_frames) and not flagged_frames,
        }


def evaluate_frame_with_vlm(artifact_path: str | Path, prompt: str = "") -> dict[str, Any]:
    """Run VLM critic only when enabled; otherwise return the Pillow critic."""

    from previs.agents.redaction import redact_text
    from previs.config.settings import settings

    p = Path(artifact_path)
    safe_prompt = redact_text(prompt)
    pillow = VisualCriticWorker().evaluate(p)
    pillow_payload = pillow.model_dump()
    pillow_payload.update({"critic_source": "pillow", "method": "pillow_edge_luma_critic"})

    if not settings.vlm_enabled:
        pillow_payload["method"] = "pillow_edge_luma_fallback"
        pillow_payload["vlm_enabled"] = False
        return pillow_payload

    try:
        res = _vlm_evaluate_frame(p, safe_prompt)
        if isinstance(res, dict):
            combined = dict(res)
            combined["passed"] = bool(res.get("passed")) and bool(pillow.passed)
            combined["pillow"] = pillow_payload
            combined.setdefault("method", "vlm_critic")
            return combined
        raise ValueError("VLM returned no verdict")
    except Exception as exc:
        if settings.require_real_llm:
            return {
                "passed": False,
                "score": 0.0,
                "defect_reason": f"vlm_critic_failed: {redact_text(str(exc))}",
                "method": "vlm_critic_error",
                "critic_source": "vlm",
                "pillow": pillow_payload,
                "issues": [f"vlm_critic_failed: {exc}"],
            }
        pillow_payload["method"] = "pillow_edge_luma_fallback"
        pillow_payload["vlm_error"] = redact_text(str(exc))
        pillow_payload["vlm_enabled"] = True
        return pillow_payload


async def evaluate_frame_critique(artifact_path: str | Path, prompt: str = "") -> dict[str, Any]:
    """Async wrapper so blocking Pillow/VLM work does not block the event loop."""

    return await asyncio.to_thread(evaluate_frame_with_vlm, artifact_path, prompt)
