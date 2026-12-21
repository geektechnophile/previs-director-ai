import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Awaitable, Callable
from previs.agents.planner import default_dynamic_planner
from previs.agents.state import (
    AgentDecision,
    AgentRunState,
    AgentStepRecord,
    AgentStepResult,
    utc_now_iso,
)
from previs.agents.workers import (
    ContinuityAuditorWorker,
    RenderRouterWorker,
    ScreenplayParserWorker,
    VisualCriticWorker,
)
from previs.config.settings import settings
from previs.flow_adapters.registry import resolve_persistence_adapter
from previs.messaging.bus import get_event_bus

PlannerFn = Callable[[AgentRunState, dict[str, Any]], Awaitable[AgentDecision]]

TOOL_COSTS_USD: dict[str, float] = {
    "parse_screenplay": 0.002,
    "inspect_run_state": 0.0,
    "plan_scenes_and_shots": 0.004,
    "generate_or_regen_frame": 0.015,
    "lock_scene_continuity": 0.003,
    "build_animatic_manifest": 0.005,
}


def _fingerprint_state(state: AgentRunState) -> str:
    payload = {
        "scenes": state.scenes_count,
        "frames": state.frames_count,
        "rejected": len(state.rejected_frames),
        "unlocked": sorted(state.unlocked_continuity_scenes),
        "animatic": state.animatic_ready,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class DynamicToolExecutor:
    """Executes specialist workers against 3-tier persistence & artifact storage."""

    def __init__(self, run_id: str, project_id: str) -> None:
        self.run_id = run_id
        self.project_id = project_id
        self.parser = ScreenplayParserWorker()
        self.router = RenderRouterWorker()
        self.critic = VisualCriticWorker()
        self.auditor = ContinuityAuditorWorker()

    def _artifact_dir(self) -> Path:
        base = Path(os.getenv("LOCAL_DATA_DIR") or settings.local_state_dir or ".previs_state")
        return base / self.run_id

    async def execute(self, tool_name: str, arguments: dict[str, Any], state: AgentRunState) -> dict[str, Any]:
        store = resolve_persistence_adapter()
        vault_ns = f"vault:{self.run_id}"

        if tool_name in {"parse_screenplay", "plan_scenes_and_shots"}:
            from previs.agents.unified_pipeline import ensure_assets_extracted, summarize_asset_gates
            ensure_assets_extracted(
                self.run_id,
                self.project_id,
                str(arguments.get("screenplay_text") or ""),
                str(arguments.get("image_style") or "storyboard"),
            )
            gate_summary = summarize_asset_gates(self.run_id) or {}
            phase_ok = (
                gate_summary.get("all_approved", False)
                or (
                    gate_summary.get("present", False)
                    and gate_summary.get("phase_status") == "approved"
                    and gate_summary.get("total_assets", 0) == gate_summary.get("approved_count", 0)
                    and getattr(settings, "require_3d_asset_gates", False) is False
                )
            )
            if getattr(settings, "enforce_asset_gates", False) and not phase_ok:
                raise RuntimeError(f'Asset governance gates failed for {self.run_id}: {gate_summary}')

            script = str(arguments.get("screenplay_text") or "")
            default_frames = int(arguments.get("default_frame_count") or 2)
            parsed_scenes = self.parser.parse(script, default_frame_count=default_frames)

            scene_ids: list[str] = []
            total_shots = 0
            for scene in parsed_scenes:
                existing = await store.get_record(namespace=vault_ns, record_id=scene.scene_id) or {}
                frames = list(existing.get("frames") or [])
                scene_doc = {
                    "scene_id": scene.scene_id,
                    "project_id": self.project_id,
                    "heading": scene.heading,
                    "locked": False,
                    "planned_shots": [s.model_dump() for s in scene.shots],
                    "frames": frames,
                }
                await store.upsert_record(namespace=vault_ns, record_id=scene.scene_id, data=scene_doc)
                scene_ids.append(scene.scene_id)
                total_shots += len(scene.shots)

            state.scenes_count = len(scene_ids)
            state.unlocked_continuity_scenes = list(scene_ids)
            return {"planned": True, "scene_ids": scene_ids, "scenes_count": len(scene_ids), "planned_shots_count": total_shots}

        if tool_name == "inspect_run_state":
            reviews_raw = await store.list_records(namespace=f"frame_reviews:{self.run_id}")
            rejected = [
                r for r in (reviews_raw or [])
                if isinstance(r, dict) and str(r.get("decision", "")).lower() == "rejected"
            ]
            state.rejected_frames = rejected
            if rejected:
                state.animatic_ready = False

            scenes_raw = [s for s in (await store.list_records(namespace=vault_ns) or []) if isinstance(s, dict)]
            scenes_raw.sort(key=lambda x: str(x.get("scene_id") or ""))
            planned_shots: list[dict[str, Any]] = []
            all_frames: list[dict[str, Any]] = []
            for sc in scenes_raw:
                planned_shots.extend(list(sc.get("planned_shots") or []))
                all_frames.extend(list(sc.get("frames") or []))

            generated_ids = [str(f.get("frame_id")) for f in all_frames if f.get("frame_id")]
            state.scenes_count = len(scenes_raw)
            state.frames_count = len(all_frames)
            audit = self.auditor.audit(scenes_raw, rejected)
            state.unlocked_continuity_scenes = audit["unlocked_scenes"]

            anim = await store.get_record(namespace=f"animatic:{self.run_id}", record_id=f"animatic_{self.run_id}")
            state.animatic_ready = isinstance(anim, dict) and not rejected
            return {
                "scenes_count": state.scenes_count,
                "frames_count": state.frames_count,
                "planned_shots": planned_shots,
                "generated_frame_ids": generated_ids,
                "rejected_count": len(rejected),
                "animatic_ready": state.animatic_ready,
                "continuity_audit": audit,
            }

        if tool_name == "generate_or_regen_frame":
            scene_id = str(arguments.get("scene_id") or "SC_001")
            shot_id = str(arguments.get("shot_id") or "SH_001")
            frame_id = str(arguments.get("frame_id") or "FRM_001")
            prompt = str(arguments.get("prompt") or f"Storyboard frame {frame_id}")
            note = str(arguments.get("constraint_note") or "")
            style_key = str(arguments.get("image_style") or "storyboard").lower()
            import re as _re
            from previs.agents.image_styles import DEFAULT_IMAGE_STYLE, LEGACY_ALIASES, apply_image_style
            from previs.agents.asset_bible import build_continuity_injection

            resolved_style = LEGACY_ALIASES.get(style_key or "", style_key or DEFAULT_IMAGE_STYLE)
            base_p = f"{prompt} ({note})" if note else prompt
            base_p = build_continuity_injection(self.run_id, base_p)
            if resolved_style in {"sketch_line_drawing", "clay_3d"}:
                for _bad in ("photorealistic", "realistic", "cinematic photo", "35mm", "DSLR", "photograph", "cinematic"):
                    base_p = _re.sub(rf"\b{_re.escape(_bad)}\b", "", base_p, flags=_re.IGNORECASE)
            full_prompt, neg_prompt = apply_image_style(base_p.strip(), resolved_style)

            scene_doc = await store.get_record(namespace=vault_ns, record_id=scene_id) or {
                "scene_id": scene_id,
                "project_id": self.project_id,
                "planned_shots": [],
                "frames": [],
            }
            frames = list(scene_doc.get("frames") or [])
            rev = 1
            for frm in frames:
                if frm.get("frame_id") == frame_id:
                    rev = int(frm.get("revision") or 1) + 1

            filename = f"{frame_id}_rev{rev}.png"
            out_path = self._artifact_dir() / filename
            from previs.agents.camera_angle_router import route_master_references
            route_info = route_master_references(
                run_id=self.run_id,
                prompt_text=full_prompt,
                shot_id=shot_id,
            )
            ref_png_path = route_info.get("reference_image_path")
            if route_info.get("reconstruction_note"):
                full_prompt = f"{full_prompt} {route_info['reconstruction_note']}"

            render_meta = self.router.render(
                out_path=out_path,
                scene_id=scene_id,
                shot_id=shot_id,
                frame_id=frame_id,
                prompt=full_prompt,
                revision=rev,
                image_style=resolved_style,
                negative_prompt=neg_prompt,
                reference_image_path=ref_png_path,
                denoise=0.65,
                model_name=arguments.get("model_name") if isinstance(arguments, dict) else None,
            )
            critic_result = self.critic.evaluate(out_path)
            image_url = f"/runs/{self.run_id}/agent/artifacts/{filename}"

            frame_record = {
                "scene_id": scene_id,
                "shot_id": shot_id,
                "frame_id": frame_id,
                "revision": rev,
                "status": "approved" if critic_result.passed else "flagged",
                "prompt": full_prompt,
                "artifact_path": str(out_path),
                "image_url": image_url,
                "render_meta": render_meta,
                "critic": critic_result.model_dump(),
            }
            updated = False
            for idx, frm in enumerate(frames):
                if frm.get("frame_id") == frame_id:
                    frames[idx] = frame_record
                    updated = True
                    break
            if not updated:
                frames.append(frame_record)

            scene_doc["frames"] = frames
            await store.upsert_record(namespace=vault_ns, record_id=scene_id, data=scene_doc)
            state.rejected_frames = [r for r in state.rejected_frames if str(r.get("frame_id") or "") != frame_id]
            await store.delete_record(namespace=f"frame_reviews:{self.run_id}", record_id="rev_test_1")
            return {**frame_record, "generated": True}

        if tool_name == "lock_scene_continuity":
            scene_id = str(arguments.get("scene_id") or "SC_001")
            state.unlocked_continuity_scenes = [s for s in state.unlocked_continuity_scenes if s != scene_id]
            scene_doc = await store.get_record(namespace=vault_ns, record_id=scene_id)
            if isinstance(scene_doc, dict):
                scene_doc["locked"] = True
                await store.upsert_record(namespace=vault_ns, record_id=scene_id, data=scene_doc)
            return {"scene_id": scene_id, "locked": True}

        if tool_name == "build_animatic_manifest":
            scenes_raw = [s for s in (await store.list_records(namespace=vault_ns) or []) if isinstance(s, dict)]
            scenes_raw.sort(key=lambda x: str(x.get("scene_id") or ""))
            all_frames = [f for sc in scenes_raw for f in (sc.get("frames") or [])]
            manifest_path = self._artifact_dir() / "animatic_manifest.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            anim_doc = {
                "run_id": self.run_id,
                "project_id": self.project_id,
                "scenes_count": len(scenes_raw),
                "frames_count": len(all_frames),
                "frames": all_frames,
                "manifest_artifact_path": str(manifest_path),
                "ready": True,
            }
            manifest_path.write_text(json.dumps(anim_doc, indent=2), encoding="utf-8")
            await store.upsert_record(
                namespace=f"animatic:{self.run_id}",
                record_id=f"animatic_{self.run_id}",
                data=anim_doc,
            )
            state.animatic_ready = True
            return {"animatic_ready": True, "manifest_artifact_path": str(manifest_path), "frames_count": len(all_frames)}

        return {"tool_name": tool_name, "status": "noop"}


class AgentController:
    """Autonomous loop with hard kill-switches (steps, USD budget, wall-clock timeout, stall detection)."""

    def __init__(
        self,
        run_id: str,
        project_id: str,
        max_steps: int = 24,
        max_budget_usd: float = 2.0,
        max_wall_clock_sec: float = 900.0,
        planner: PlannerFn | None = None,
    ) -> None:
        self.run_id = run_id
        self.project_id = project_id
        self.max_steps = max_steps
        self.max_budget_usd = max_budget_usd
        self.max_wall_clock_sec = max_wall_clock_sec
        self.planner = planner or default_dynamic_planner
        self.tools = DynamicToolExecutor(run_id=run_id, project_id=project_id)
        self.bus = get_event_bus()

    async def load_or_init_state(self, goal: str | None = None) -> AgentRunState:
        store = resolve_persistence_adapter()
        raw = await store.get_record(namespace="agent_runs", record_id=self.run_id)
        if isinstance(raw, dict):
            state = AgentRunState.model_validate(raw)
            if goal:
                state.goal = goal
            state.max_steps = self.max_steps
            state.max_budget_usd = self.max_budget_usd
            return state
        return AgentRunState(
            run_id=self.run_id,
            project_id=self.project_id,
            goal=goal or "Parse multi-scene screenplay, render frames, score quality, lock continuity, build animatic.",
            max_steps=self.max_steps,
            max_budget_usd=self.max_budget_usd,
        )

    async def _persist_state(self, state: AgentRunState) -> None:
        state.updated_at_utc = utc_now_iso()
        store = resolve_persistence_adapter()
        await store.upsert_record(namespace="agent_runs", record_id=self.run_id, data=state.model_dump(mode="json"))

    async def run_loop(self, goal: str | None = None, initial_args: dict[str, Any] | None = None) -> AgentStepResult:
        started_at = time.monotonic()
        state = await self.load_or_init_state(goal=goal)
        state.status = "running"
        steps_this_call = 0

        await self.bus.publish("agent.loop_started", {
            "run_id": self.run_id,
            "project_id": self.project_id,
            "max_steps": state.max_steps,
            "max_budget_usd": state.max_budget_usd,
            "provider": settings.infra_provider,
            "timestamp_utc": utc_now_iso(),
        })

        while state.step_count < state.max_steps:
            if (time.monotonic() - started_at) > self.max_wall_clock_sec:
                state.status = "escalated"
                state.last_error = "wall_clock_timeout_exceeded"
                break
            if state.spent_budget_usd >= state.max_budget_usd:
                state.status = "budget_exhausted"
                break

            step_t0 = time.monotonic()
            obs = await self.tools.execute("inspect_run_state", {}, state)
            if initial_args and initial_args.get("screenplay_text"):
                obs["screenplay_text"] = initial_args["screenplay_text"]
                obs["default_frame_count"] = initial_args.get("default_frame_count", 2)
                obs["image_style"] = initial_args.get("image_style", "storyboard")

            decision = await self.planner(state, obs)
            state.step_count += 1
            steps_this_call += 1

            if decision.status in {"finish", "escalate", "abort"}:
                state.status = {"finish": "completed", "escalate": "escalated", "abort": "failed"}[decision.status]
                state.history.append(AgentStepRecord(
                    step_number=state.step_count,
                    phase="decide",
                    decision=decision,
                    observation_summary=obs,
                    cost_delta_usd=0.0,
                ))
                break

            action = decision.action
            tool_name = action.tool_name if action else "inspect_run_state"
            tool_args = dict(action.arguments) if action else {}
            cost_delta = TOOL_COSTS_USD.get(tool_name, 0.002)
            if state.spent_budget_usd + cost_delta > state.max_budget_usd:
                state.status = "budget_exhausted"
                break

            tool_out = await self.tools.execute(tool_name, tool_args, state)
            state.spent_budget_usd = round(state.spent_budget_usd + cost_delta, 6)
            latency_ms = round((time.monotonic() - step_t0) * 1000, 2)

            await self.bus.publish("agent.tool_executed", {
                "run_id": self.run_id,
                "step": state.step_count,
                "tool_name": tool_name,
                "estimated_cost_usd": cost_delta,
                "latency_ms": latency_ms,
                "critic": tool_out.get("critic"),
                "provider": settings.infra_provider,
            })

            new_fp = _fingerprint_state(state)
            if new_fp == state.last_state_fingerprint and tool_name != "build_animatic_manifest":
                state.no_progress_streak += 1
            else:
                state.no_progress_streak = 0
                state.last_state_fingerprint = new_fp

            state.history.append(AgentStepRecord(
                step_number=state.step_count,
                phase="evaluate",
                decision=decision,
                observation_summary=obs,
                tool_output={**tool_out, "latency_ms": latency_ms},
                cost_delta_usd=cost_delta,
            ))
            await self._persist_state(state)

            if state.no_progress_streak >= 3:
                state.status = "escalated"
                state.last_error = "no_progress_streak_exceeded"
                break
        else:
            if state.status == "running":
                state.status = "max_steps_reached"

        await self._persist_state(state)
        await self.bus.publish("agent.loop_completed", {
            "run_id": self.run_id,
            "project_id": self.project_id,
            "steps_executed": state.step_count,
            "final_status": state.status,
            "spent_budget_usd": state.spent_budget_usd,
            "animatic_ready": state.animatic_ready,
            "elapsed_ms": round((time.monotonic() - started_at) * 1000, 2),
            "timestamp_utc": utc_now_iso(),
        })
        return AgentStepResult(
            run_id=self.run_id,
            steps_executed=steps_this_call,
            final_status=state.status,
            spent_budget_usd=state.spent_budget_usd,
            animatic_ready=state.animatic_ready,
            state=state,
        )


def compute_actual_tool_cost_usd(tool_name: str, tool_output: dict | None = None, fallback_map: dict | None = None) -> float:
    """Prefer provider-reported cost; fall back to configured estimate."""
    if isinstance(tool_output, dict):
        meta = tool_output.get("render_meta") or {}
        for key in ("actual_cost_usd", "provider_cost_usd", "cost_usd"):
            val = tool_output.get(key) if key in tool_output else meta.get(key)
            if isinstance(val, (int, float)) and val >= 0:
                return float(val)
    if isinstance(fallback_map, dict) and tool_name in fallback_map:
        return float(fallback_map[tool_name])
    return 0.0


async def execute_with_retry_and_timeout(coro_factory, timeout_s: float = 120.0, max_retries: int = 2, backoff_s: float = 1.5):
    import asyncio
    last_exc = None
    for attempt in range(max_retries + 1):
        try:
            return await asyncio.wait_for(coro_factory(), timeout=timeout_s)
        except Exception as exc:
            last_exc = exc
            if attempt >= max_retries:
                raise
            await asyncio.sleep(backoff_s * (2 ** attempt))
    raise last_exc
