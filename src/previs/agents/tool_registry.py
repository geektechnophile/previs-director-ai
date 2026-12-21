from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    agent: str
    required_args: tuple[str, ...] = ()
    optional_args: tuple[str, ...] = ()
    estimated_cost_usd: float = 0.0
    timeout_s: float = 120.0
    max_retries: int = 0


TOOL_SPECS: dict[str, ToolSpec] = {
    "inspect_run_state": ToolSpec(
        "inspect_run_state",
        "Read persisted scenes, frames, reviews and continuity state.",
        "DirectorAgent",
        estimated_cost_usd=0.0,
        timeout_s=30.0,
        max_retries=1,
    ),
    "parse_screenplay": ToolSpec(
        "parse_screenplay",
        "Parse a screenplay into scenes/shots and extract the draft asset bible.",
        "ScreenplayAgent",
        required_args=("screenplay_text",),
        optional_args=("default_frame_count", "image_style"),
        estimated_cost_usd=0.004,
        timeout_s=120.0,
        max_retries=1,
    ),
    "plan_scenes_and_shots": ToolSpec(
        "plan_scenes_and_shots",
        "Canonical name used by the deterministic planner for screenplay parsing.",
        "ScreenplayAgent",
        required_args=("screenplay_text",),
        optional_args=("default_frame_count", "image_style", "model_name"),
        estimated_cost_usd=0.004,
        timeout_s=120.0,
        max_retries=1,
    ),
    "generate_or_regen_frame": ToolSpec(
        "generate_or_regen_frame",
        "Render or regenerate one storyboard frame and run the visual critic.",
        "GenerationAgent",
        required_args=("scene_id", "shot_id", "frame_id", "prompt"),
        optional_args=("constraint_note", "image_style", "model_name", "image_backend"),
        estimated_cost_usd=0.015,
        timeout_s=300.0,
        max_retries=0,
    ),
    "lock_scene_continuity": ToolSpec(
        "lock_scene_continuity",
        "Audit a scene and lock it only when no rejected/flagged frames remain.",
        "ContinuityAgent",
        required_args=("scene_id",),
        estimated_cost_usd=0.003,
        timeout_s=30.0,
        max_retries=1,
    ),
    "build_animatic_manifest": ToolSpec(
        "build_animatic_manifest",
        "Build the animatic manifest and, when FFmpeg is available, an MP4 animatic.",
        "ExportAgent",
        optional_args=("run_id", "project_id"),
        estimated_cost_usd=0.005,
        timeout_s=300.0,
        max_retries=1,
    ),
    "build_animatic": ToolSpec(
        "build_animatic",
        "Alias for build_animatic_manifest with media export.",
        "ExportAgent",
        optional_args=("run_id", "project_id"),
        estimated_cost_usd=0.005,
        timeout_s=300.0,
        max_retries=1,
    ),
}

TOOL_COSTS_USD: dict[str, float] = {name: spec.estimated_cost_usd for name, spec in TOOL_SPECS.items()}
ALLOWED_TOOL_NAMES: tuple[str, ...] = tuple(TOOL_SPECS.keys())


class ToolValidationError(ValueError):
    pass


def validate_tool_call(tool_name: str, arguments: dict[str, Any] | None) -> ToolSpec:
    spec = TOOL_SPECS.get(tool_name)
    if spec is None:
        raise ToolValidationError(
            f"Unknown tool {tool_name!r}. Allowed tools: {', '.join(ALLOWED_TOOL_NAMES)}"
        )
    args = arguments or {}
    missing = [name for name in spec.required_args if args.get(name) in (None, "")]
    if missing:
        raise ToolValidationError(f"Tool {tool_name} missing required arguments: {', '.join(missing)}")
    return spec


def compute_actual_tool_cost_usd(
    tool_name: str,
    tool_output: dict[str, Any] | None = None,
    fallback_map: dict[str, float] | None = None,
) -> float:
    """Prefer provider-reported cost, otherwise use the declared estimate."""

    if isinstance(tool_output, dict):
        meta = tool_output.get("render_meta") if isinstance(tool_output.get("render_meta"), dict) else {}
        critic = tool_output.get("critic") if isinstance(tool_output.get("critic"), dict) else {}
        for source in (tool_output, meta, critic):
            for key in ("actual_cost_usd", "provider_cost_usd", "cost_usd"):
                val = source.get(key) if isinstance(source, dict) else None
                if isinstance(val, (int, float)) and val >= 0:
                    return float(val)
    if fallback_map and tool_name in fallback_map:
        return float(fallback_map[tool_name])
    spec = TOOL_SPECS.get(tool_name)
    return float(spec.estimated_cost_usd) if spec else 0.0
