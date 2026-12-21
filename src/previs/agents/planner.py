from __future__ import annotations

from typing import Any

from previs.agents.state import AgentAction, AgentDecision, AgentRunState


async def default_dynamic_planner(state: AgentRunState, obs: dict[str, Any]) -> AgentDecision:
    if state.rejected_frames:
        first_rej = state.rejected_frames[0]
        scene_id = str(first_rej.get("scene_id") or "SC_001")
        shot_id = str(first_rej.get("shot_id") or "SH_001")
        frame_id = str(first_rej.get("frame_id") or "FRM_001")
        notes = str(first_rej.get("notes") or "Regenerate rejected frame")
        return AgentDecision(
            status="continue",
            action=AgentAction(
                tool_name="generate_or_regen_frame",
                arguments={
                    "scene_id": scene_id,
                    "shot_id": shot_id,
                    "frame_id": frame_id,
                    "constraint_note": notes,
                    "prompt": f"{scene_id} {shot_id}: {notes}",
                },
                rationale=f"Regenerate rejected frame {frame_id}",
            ),
            reason=f"Detected rejected frame {frame_id}; prioritizing regeneration.",
            confidence=0.92,
        )

    if state.scenes_count == 0:
        return AgentDecision(
            status="continue",
            action=AgentAction(
                tool_name="plan_scenes_and_shots",
                arguments={
                    "screenplay_text": obs.get("screenplay_text") or "",
                    "default_frame_count": obs.get("default_frame_count", 2),
                },
                rationale="Parse bounded screenplay into SC_001..SC_N scenes and shots",
            ),
            reason="No scenes planned yet; parsing screenplay into multi-scene shot list.",
            confidence=0.92,
        )

    planned_shots: list[dict[str, Any]] = list(obs.get("planned_shots") or [])
    generated_ids: set[str] = set(obs.get("generated_frame_ids") or [])
    for shot in planned_shots:
        fid = str(shot.get("frame_id") or "")
        if fid and fid not in generated_ids:
            return AgentDecision(
                status="continue",
                action=AgentAction(
                    tool_name="generate_or_regen_frame",
                    arguments={
                        "scene_id": str(shot.get("scene_id") or "SC_001"),
                        "shot_id": str(shot.get("shot_id") or "SH_001"),
                        "frame_id": fid,
                        "prompt": str(shot.get("compiled_prompt") or f"Storyboard frame {fid}"),
                        "image_style": obs.get("image_style", "storyboard"),
                    },
                    rationale=f"Render storyboard frame {fid} via plug-and-play adapter",
                ),
                reason=f"Shot {shot.get('shot_id')} ({fid}) needs storyboard frame generation.",
                confidence=0.91,
            )

    if state.unlocked_continuity_scenes:
        scene_id = state.unlocked_continuity_scenes[0]
        return AgentDecision(
            status="continue",
            action=AgentAction(
                tool_name="lock_scene_continuity",
                arguments={"scene_id": scene_id},
                rationale=f"Audit and lock continuity for {scene_id}",
            ),
            reason=f"Scene {scene_id} has unlocked continuity; locking before animatic.",
            confidence=0.89,
        )

    if not state.animatic_ready:
        return AgentDecision(
            status="continue",
            action=AgentAction(
                tool_name="build_animatic_manifest",
                arguments={"run_id": state.run_id, "project_id": state.project_id},
                rationale="Assemble final multi-scene animatic manifest",
            ),
            reason="All scenes and frames are approved; building animatic manifest.",
            confidence=0.96,
        )

    return AgentDecision(
        status="finish",
        action=None,
        reason="All scenes, continuity locks, visual critic checks, and animatic manifest are complete.",
        confidence=0.98,
    )


model_driven_planner = default_dynamic_planner
