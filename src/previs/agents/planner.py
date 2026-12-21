from __future__ import annotations

from typing import Any

from previs.agents.state import AgentAction, AgentDecision, AgentRunState


def _decision(
    tool_name: str,
    arguments: dict[str, Any],
    rationale: str,
    reason: str,
    agent: str,
) -> AgentDecision:
    return AgentDecision(
        status="continue",
        action=AgentAction(tool_name=tool_name, arguments=arguments, rationale=rationale, agent=agent),
        reason=reason,
        confidence=0.8,
        planner_source="deterministic",
    )


def _generation_extras(obs: dict[str, Any]) -> dict[str, Any]:
    """Carry per-run rendering choices (model/backend) into frame actions."""

    extras: dict[str, Any] = {}
    for key in ("model_name", "image_backend"):
        if obs.get(key):
            extras[key] = obs[key]
    return extras


async def default_dynamic_planner(state: AgentRunState, obs: dict[str, Any]) -> AgentDecision:
    """Deterministic director used as the reliable prototype fallback.

    The planner is deliberately explicit about its source. It does not pretend
    that hard-coded sequencing is LLM reasoning; the LLM planner implements
    the identical async contract when enabled.
    """

    rejected = list(obs.get("rejected_frames") or state.rejected_frames or [])
    if rejected:
        first_rej = rejected[0]
        scene_id = str(first_rej.get("scene_id") or "SC_001")
        shot_id = str(first_rej.get("shot_id") or "SH_001")
        frame_id = str(first_rej.get("frame_id") or "FRM_001")
        notes = str(first_rej.get("notes") or first_rej.get("defect_reason") or "Regenerate rejected frame")
        return _decision(
            "generate_or_regen_frame",
            {
                "scene_id": scene_id,
                "shot_id": shot_id,
                "frame_id": frame_id,
                "constraint_note": notes,
                "prompt": f"{scene_id} {shot_id}: {notes}",
                **_generation_extras(obs),
            },
            f"Regenerate rejected frame {frame_id}",
            f"Detected rejected frame {frame_id}; prioritizing regeneration.",
            "ContinuityAgent",
        )

    if state.scenes_count == 0:
        return _decision(
            "plan_scenes_and_shots",
            {
                "screenplay_text": obs.get("screenplay_text") or "",
                "default_frame_count": obs.get("default_frame_count", 2),
                "image_style": obs.get("image_style", "storyboard"),
            },
            "Parse screenplay into structured scenes and shots",
            "No scenes planned yet; parsing screenplay into a shot list.",
            "ScreenplayAgent",
        )

    planned_shots: list[dict[str, Any]] = list(obs.get("planned_shots") or [])
    generated_ids: set[str] = {str(x) for x in (obs.get("generated_frame_ids") or [])}

    flagged = list(obs.get("flagged_frames") or [])
    if flagged:
        frame = flagged[0]
        revision = int(frame.get("revision") or 1)
        frame_id = str(frame.get("frame_id") or "")
        if frame_id and revision >= 3:
            return AgentDecision(
                status="escalate",
                action=None,
                reason=f"Frame {frame_id} still fails visual criticism after revision {revision}; human review required.",
                confidence=0.75,
                planner_source="deterministic",
            )
        if frame_id:
            defect = str(frame.get("defect_reason") or (frame.get("critic") or {}).get("defect_reason") or "Visual critic flagged frame")
            return _decision(
                "generate_or_regen_frame",
                {
                    "scene_id": str(frame.get("scene_id") or "SC_001"),
                    "shot_id": str(frame.get("shot_id") or "SH_001"),
                    "frame_id": frame_id,
                    "constraint_note": defect,
                    "prompt": str(frame.get("prompt") or f"Storyboard frame {frame_id}"),
                    "image_style": obs.get("image_style", "storyboard"),
                    **_generation_extras(obs),
                },
                f"Regenerate critic-flagged frame {frame_id}",
                f"Visual critic flagged {frame_id}: {defect}",
                "ContinuityAgent",
            )

    for shot in planned_shots:
        fid = str(shot.get("frame_id") or "")
        if fid and fid not in generated_ids:
            return _decision(
                "generate_or_regen_frame",
                {
                    "scene_id": str(shot.get("scene_id") or "SC_001"),
                    "shot_id": str(shot.get("shot_id") or "SH_001"),
                    "frame_id": fid,
                    "prompt": str(shot.get("compiled_prompt") or f"Storyboard frame {fid}"),
                    "image_style": obs.get("image_style", "storyboard"),
                    **_generation_extras(obs),
                },
                f"Render storyboard frame {fid}",
                f"Shot {shot.get('shot_id')} ({fid}) needs a storyboard frame.",
                "GenerationAgent",
            )

    if state.unlocked_continuity_scenes:
        scene_id = state.unlocked_continuity_scenes[0]
        return _decision(
            "lock_scene_continuity",
            {"scene_id": scene_id},
            f"Audit and lock continuity for {scene_id}",
            f"Scene {scene_id} is unlocked; all frames are generated and unflagged.",
            "ContinuityAgent",
        )

    if not state.animatic_ready:
        return _decision(
            "build_animatic_manifest",
            {"run_id": state.run_id, "project_id": state.project_id},
            "Build animatic manifest and media export",
            "All scenes are locked; building the animatic manifest/export.",
            "ExportAgent",
        )

    return AgentDecision(
        status="finish",
        action=None,
        reason="Scenes parsed, frames generated and critic-checked, continuity locked, and animatic manifest/export built.",
        confidence=0.9,
        planner_source="deterministic",
    )
