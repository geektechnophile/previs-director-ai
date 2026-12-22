from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from previs.agents.planner import default_dynamic_planner
from previs.agents.state import (
    AgentDecision,
    AgentRunState,
    AgentStepRecord,
    AgentStepResult,
    utc_now_iso,
)
from previs.agents.tool_registry import (
    TOOL_COSTS_USD,
    ToolValidationError,
    compute_actual_tool_cost_usd,
    validate_tool_call,
)
from previs.agents.workers import (
    ContinuityAuditorWorker,
    RenderRouterWorker,
    ScreenplayParserWorker,
    VisualCriticWorker,
    evaluate_frame_critique,
)
from previs.api.pause_state import (
    clear_control_flags,
    is_cancel_requested,
    wait_if_paused_async,
)
from previs.config.settings import settings
from previs.flow_adapters.registry import resolve_persistence_adapter
from previs.messaging.bus import get_event_bus
from previs.model_adapters.registry import AdapterUnavailableError
from previs.services.artifact_store import resolve_contained_path, validate_safe_id

PlannerFn = Callable[[AgentRunState, dict[str, Any]], Awaitable[AgentDecision]]

__all__ = [
    "TOOL_COSTS_USD",
    "AgentController",
    "DynamicToolExecutor",
    "compute_actual_tool_cost_usd",
    "execute_with_retry_and_timeout",
]


def select_frame_reference(
    *,
    frames: list[dict[str, Any]],
    planned_shots: list[dict[str, Any]],
    shot_id: str,
    frame_id: str,
    route_info: dict[str, Any],
    asset_domains: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Choose the img2img init image that maximizes cross-frame continuity.

    Priority:
    1. The previous shot's frame in the same scene (visual chaining) at
       moderate denoise — composition, architecture, characters and
       lighting carry over; only the action changes.
    2. A single matched master sheet, preferring the environment/location
       asset (a place reference anchors scene composition better than a
       character-sheet collage).
    3. The router's composite strip (legacy behaviour) when several
       assets matched and none is environmental.
    """
    asset_domains = asset_domains or {}
    planned = [str(s.get("shot_id") or "") for s in (planned_shots or [])]
    prev_shot_id: str | None = None
    if shot_id in planned:
        idx = planned.index(shot_id)
        if idx > 0:
            prev_shot_id = planned[idx - 1] or None

    previous_frame_id: str | None = None
    if prev_shot_id:
        for frm in frames or []:
            if str(frm.get("shot_id") or "") != prev_shot_id:
                continue
            if str(frm.get("frame_id") or "") == frame_id:
                continue
            art = str(frm.get("artifact_path") or "")
            if art and Path(art).is_file():
                previous_frame_id = str(frm.get("frame_id") or "")
                return {
                    "reference_image_path": art,
                    "reference_source": "previous_frame",
                    "previous_frame_id": previous_frame_id,
                    "denoise": 0.5,
                }

    matched_paths = [str(p) for p in (route_info.get("matched_paths") or [])]
    matched_ids = [str(a) for a in (route_info.get("matched_asset_ids") or [])]
    if matched_paths:
        chosen: str | None = None
        for aid, path in zip(matched_ids, matched_paths):
            if asset_domains.get(aid) == "environmental":
                chosen = path
                break
        if chosen is None and len(matched_paths) == 1:
            chosen = matched_paths[0]
        if chosen is not None:
            return {
                "reference_image_path": chosen,
                "reference_source": "master_sheet",
                "previous_frame_id": previous_frame_id,
                "denoise": 0.6,
            }
        strip = route_info.get("reference_image_path")
        if strip:
            return {
                "reference_image_path": str(strip),
                "reference_source": "master_strip",
                "previous_frame_id": previous_frame_id,
                "denoise": 0.65,
            }

    return {
        "reference_image_path": route_info.get("reference_image_path"),
        "reference_source": "master" if route_info.get("reference_image_path") else None,
        "previous_frame_id": previous_frame_id,
        "denoise": 0.65,
    }


def _fingerprint_state(state: AgentRunState) -> str:
    payload = {
        "scenes": state.scenes_count,
        "frames": state.frames_count,
        "rejected": len(state.rejected_frames),
        "flagged": len(state.flagged_frames),
        "unlocked": sorted(state.unlocked_continuity_scenes),
        "animatic": state.animatic_ready,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


async def execute_with_retry_and_timeout(coro_factory, timeout_s: float = 120.0, max_retries: int = 2, backoff_s: float = 1.5):
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return await asyncio.wait_for(coro_factory(), timeout=timeout_s)
        except Exception as exc:
            last_exc = exc
            if attempt >= max_retries:
                raise
            await asyncio.sleep(backoff_s * (2**attempt))
    raise last_exc or RuntimeError("retry loop exited without an exception")  # pragma: no cover


class DynamicToolExecutor:
    """Executes specialist workers against the canonical SQLite store."""

    def __init__(
        self,
        run_id: str,
        project_id: str,
        image_backend: str | None = None,
        model_name: str | None = None,
    ) -> None:
        validate_safe_id(run_id, "run_id")
        self.run_id = run_id
        self.project_id = project_id
        # Per-run rendering defaults (Studio model/backend picks). Action-level
        # arguments override these.
        self.image_backend = image_backend
        self.model_name = model_name
        self.parser = ScreenplayParserWorker()
        self.router = RenderRouterWorker()
        self.critic = VisualCriticWorker()
        self.auditor = ContinuityAuditorWorker()

    def _frames_dir(self) -> Path:
        d = resolve_contained_path(self.run_id, "frames")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _run_dir(self) -> Path:
        d = resolve_contained_path(self.run_id)
        d.mkdir(parents=True, exist_ok=True)
        return d

    async def execute(self, tool_name: str, arguments: dict[str, Any], state: AgentRunState) -> dict[str, Any]:
        # Unknown tools and missing required arguments fail here (fail-closed),
        # never silently degrade to a no-op.
        validate_tool_call(tool_name, arguments)
        store = resolve_persistence_adapter()
        vault_ns = f"vault:{self.run_id}"

        if tool_name in {"parse_screenplay", "plan_scenes_and_shots"}:
            from previs.agents.unified_pipeline import (
                ensure_assets_extracted,
                summarize_asset_gates,
            )

            script = str(arguments.get("screenplay_text") or "")
            style = str(arguments.get("image_style") or "storyboard")
            # Asset extraction runs at draft-gate stage. Gate failures are
            # reported, never a deadlock: approval blocking happens in the
            # asset approval API, not during parsing.
            await asyncio.to_thread(ensure_assets_extracted, self.run_id, self.project_id, script, style)
            gate_summary = summarize_asset_gates(self.run_id) or {}

            parsed_scenes = self.parser.parse(
                script,
                default_frame_count=int(arguments.get("default_frame_count") or 2),
                image_style=style,
            )

            # Link shots to asset IDs by name/alias mention (item 10).
            from previs.agents.asset_bible import load_bible

            bible = load_bible(self.run_id)
            asset_refs: dict[str, str] = {}
            if bible:
                for asset in bible.assets:
                    asset_refs[asset.identity.canonical_name.lower()] = asset.identity.asset_id
                    for alias in asset.identity.aliases:
                        asset_refs.setdefault(alias.lower(), asset.identity.asset_id)

            scene_ids: list[str] = []
            total_shots = 0
            for scene in parsed_scenes:
                existing = await store.get_record(namespace=vault_ns, record_id=scene.scene_id) or {}
                frames = list(existing.get("frames") or [])
                shot_dicts: list[dict[str, Any]] = []
                for shot in scene.shots:
                    blob = f"{shot.action_text} {shot.dialogue_text}".lower()
                    refs: list[str] = []
                    if asset_refs:
                        for name, asset_id in asset_refs.items():
                            if name and name in blob and asset_id not in refs:
                                refs.append(asset_id)
                    shot.referenced_asset_ids = refs
                    shot_dicts.append(shot.model_dump(mode="json"))
                # Set-layout solve: camera positions from the room plan
                # (location dimensions from the bible when available).
                _layout: dict[str, Any] = {}
                try:
                    import re as _re_loc

                    from previs.agents.set_layout_solver import solve_scene_layout

                    _loc_dims: tuple[float, float] | None = None
                    if bible:
                        _heading_tokens = set(_re_loc.findall(r"[a-z0-9]+", scene.heading.lower()))
                        for _a in bible.assets:
                            if _a.identity.domain != "environmental":
                                continue
                            _name_tokens = set(
                                _re_loc.findall(r"[a-z0-9]+", _a.identity.canonical_name.lower())
                            )
                            if not (_heading_tokens & _name_tokens):
                                continue
                            _dims = _a.geometry.dimensions or {}

                            def _dim_value(key: str, _dims=_dims):
                                raw = _dims.get(key)
                                if isinstance(raw, dict) and raw.get("value") is not None:
                                    return float(raw["value"])
                                if isinstance(raw, (int, float)):
                                    return float(raw)
                                return None

                            _w, _d = _dim_value("width"), _dim_value("depth")
                            if _w and _d:
                                _loc_dims = (_w, _d)
                            else:
                                _scalar = _dim_value("bounding_size_estimate")
                                if _scalar:
                                    _loc_dims = (_scalar * 2.0, _scalar * 1.5)
                            break
                    _layout = solve_scene_layout(
                        scene_id=scene.scene_id,
                        heading=scene.heading,
                        location_dims_m=_loc_dims,
                        planned_shots=shot_dicts,
                    )
                    for _sd, _solved in zip(shot_dicts, _layout.get("shots") or []):
                        _sd["camera_pos_m"] = _solved.get("camera_pos_m")
                        _sd["set_layout_distance_m"] = _solved.get("distance_m")
                        _sd["azimuth_deg"] = _solved.get("azimuth_deg", _sd.get("azimuth_deg"))
                        _sd["camera_height_m"] = _solved.get("camera_height_m", _sd.get("camera_height_m"))
                        if _solved.get("lens_widened_to_fit_room"):
                            _sd["lens_mm"] = _solved.get("lens_mm", _sd.get("lens_mm"))
                            _sd["set_layout_lens_widened"] = True
                except Exception:
                    _layout = {}
                scene_doc = {
                    "scene_id": scene.scene_id,
                    "project_id": self.project_id,
                    "heading": scene.heading,
                    "locked": False,
                    "planned_shots": shot_dicts,
                    "frames": frames,
                    "directives": scene.directives,
                    "set_layout": _layout,
                    "source_start_line": scene.source_start_line,
                    "source_end_line": scene.source_end_line,
                }
                await store.upsert_record(namespace=vault_ns, record_id=scene.scene_id, data=scene_doc)
                scene_ids.append(scene.scene_id)
                total_shots += len(shot_dicts)

            state.scenes_count = len(scene_ids)
            state.unlocked_continuity_scenes = list(scene_ids)
            return {
                "planned": True,
                "scene_ids": scene_ids,
                "scenes_count": len(scene_ids),
                "planned_shots_count": total_shots,
                "asset_gate_summary": gate_summary,
                "asset_gates_blocking": False,
                "note": "Assets extracted at draft stage; approval gates are enforced at asset approval, not during parsing.",
            }

        if tool_name == "inspect_run_state":
            reviews_raw = await store.list_records(namespace=f"frame_reviews:{self.run_id}")
            rejected = [
                r
                for r in (reviews_raw or [])
                if isinstance(r, dict) and str(r.get("decision", "")).lower() == "rejected"
            ]
            state.rejected_frames = rejected

            scenes_raw = [s for s in (await store.list_records(namespace=vault_ns) or []) if isinstance(s, dict)]
            scenes_raw.sort(key=lambda x: str(x.get("scene_id") or ""))
            planned_shots: list[dict[str, Any]] = []
            all_frames: list[dict[str, Any]] = []
            for sc in scenes_raw:
                planned_shots.extend(list(sc.get("planned_shots") or []))
                all_frames.extend(list(sc.get("frames") or []))

            audit = self.auditor.audit(scenes_raw, rejected)
            state.flagged_frames = list(audit.get("flagged_frames") or [])

            # Continuity ledger (heuristic state tracking across scenes).
            try:
                from previs.agents.asset_bible import load_bible as _load_bible
                from previs.agents.continuity import build_continuity_ledger

                _bible = _load_bible(self.run_id)
                _names = (
                    {a.identity.asset_id: a.identity.canonical_name for a in _bible.assets}
                    if _bible
                    else {}
                )
                _ledger = build_continuity_ledger(scenes_raw, _names)
                state.continuity_ledger = _ledger
                state.continuity_changes = list(_ledger.get("changes") or [])
            except Exception:
                # Ledger is advisory context; never break inspection for it.
                pass
            generated_ids = [str(f.get("frame_id")) for f in all_frames if f.get("frame_id")]
            state.scenes_count = len(scenes_raw)
            state.frames_count = len(all_frames)
            state.unlocked_continuity_scenes = audit["unlocked_scenes"]

            anim = await store.get_record(namespace=f"animatic:{self.run_id}", record_id=f"animatic_{self.run_id}")
            manifest_ready = isinstance(anim, dict) and bool(anim.get("ready"))
            state.animatic_ready = bool(manifest_ready and not rejected and not state.flagged_frames)
            return {
                "scenes_count": state.scenes_count,
                "frames_count": state.frames_count,
                "planned_shots": planned_shots,
                "generated_frame_ids": generated_ids,
                "rejected_frames": rejected,
                "rejected_count": len(rejected),
                "flagged_frames": state.flagged_frames,
                "animatic_ready": state.animatic_ready,
                "manifest_ready": manifest_ready,
                "animatic_media_ready": bool(isinstance(anim, dict) and anim.get("media_ready")),
                "continuity_audit": audit,
                "continuity_changes": state.continuity_changes,
                "continuity_entity_count": len((state.continuity_ledger or {}).get("entities") or {}),
            }

        if tool_name == "generate_or_regen_frame":
            scene_id = str(arguments.get("scene_id") or "SC_001")
            shot_id = str(arguments.get("shot_id") or "SH_001")
            frame_id = str(arguments.get("frame_id") or "FRM_001")
            prompt = str(arguments.get("prompt") or f"Storyboard frame {frame_id}")
            note = str(arguments.get("constraint_note") or "")
            style_key = str(arguments.get("image_style") or "storyboard").lower()
            import re as _re

            from previs.agents.asset_bible import (
                build_continuity_injection,
                build_descriptive_continuity_lock,
                load_bible,
            )
            from previs.agents.image_styles import (
                DEFAULT_IMAGE_STYLE,
                LEGACY_ALIASES,
                apply_image_style,
                strip_known_style_positives,
            )

            resolved_style = LEGACY_ALIASES.get(style_key or "", style_key or DEFAULT_IMAGE_STYLE)
            base_p = f"{prompt} ({note})" if note else prompt
            base_p = build_continuity_injection(self.run_id, base_p)
            # Inject planned asset IDs so camera routing can match master-sheet angles.
            _doc_for_refs = await store.get_record(namespace=vault_ns, record_id=scene_id) or {}
            _shot_speakers: list[str] = []
            _matched_shot: dict | None = None
            for _shot in _doc_for_refs.get("planned_shots") or []:
                if str(_shot.get("shot_id")) == shot_id:
                    _matched_shot = _shot
                    if _shot.get("referenced_asset_ids"):
                        base_p = f"{base_p} Assets: {', '.join(_shot['referenced_asset_ids'])}."
                    _shot_speakers = [str(x) for x in (_shot.get("speakers") or [])]
                    break
            # Descriptive continuity lock: appearance/environment text the
            # model can actually follow (bare asset IDs carry no visual
            # information, which is why consecutive frames used to
            # re-invent characters and architecture).
            try:
                _lock_ids = list((_matched_shot or {}).get("referenced_asset_ids") or [])
                _bible_for_lock = load_bible(self.run_id)
                if _bible_for_lock:
                    _name_to_id: dict[str, str] = {}
                    for _a in _bible_for_lock.assets:
                        _name_to_id[_a.identity.canonical_name.lower()] = _a.identity.asset_id
                        for _al in _a.identity.aliases:
                            _name_to_id.setdefault(_al.lower(), _a.identity.asset_id)
                    for _spk in _shot_speakers:
                        _aid = _name_to_id.get(_spk.lower())
                        if _aid and _aid not in _lock_ids:
                            _lock_ids.append(_aid)
                _lock = build_descriptive_continuity_lock(
                    self.run_id,
                    _lock_ids,
                    heading=str(_doc_for_refs.get("heading") or ""),
                    bible=_bible_for_lock,
                )
                if _lock:
                    base_p = f"{base_p} {_lock}"
            except Exception:
                pass
            # Previous-moment context: the immediately preceding shot's
            # action in this scene, so poses/positions continue naturally.
            _planned_for_ctx = _doc_for_refs.get("planned_shots") or []
            _planned_ids = [str(x.get("shot_id") or "") for x in _planned_for_ctx]
            if shot_id in _planned_ids and _planned_ids.index(shot_id) > 0:
                _prev_action = " ".join(
                    str(_planned_for_ctx[_planned_ids.index(shot_id) - 1].get("action_text") or "").split()
                )[:220]
                if _prev_action:
                    base_p = f"{base_p} Previous moment in the same scene immediately before this frame: {_prev_action}."
            # Continuity context: tracked state for this shot's entities.
            try:
                from previs.agents.continuity import continuity_context_for_entities

                _entity_keys = [f"char:{s.upper()}" for s in _shot_speakers]
                for _shot in _doc_for_refs.get("planned_shots") or []:
                    if str(_shot.get("shot_id")) == shot_id:
                        _entity_keys += [f"asset:{a}" for a in (_shot.get("referenced_asset_ids") or [])]
                        break
                _ctx = continuity_context_for_entities(state.continuity_ledger or {}, _entity_keys)
                if _ctx:
                    base_p = f"{base_p} {_ctx}"
            except Exception:
                pass
            if resolved_style in {"sketch_line_drawing", "clay_3d"}:
                for _bad in ("photorealistic", "realistic", "cinematic photo", "35mm", "DSLR", "photograph", "cinematic"):
                    base_p = _re.sub(rf"\b{_re.escape(_bad)}\b", "", base_p, flags=_re.IGNORECASE)
            # The render-time style is authoritative: strip any style
            # block baked into the compiled prompt at parse time so a
            # changed selection restyles instead of stacking conflicts.
            full_prompt, neg_prompt = apply_image_style(
                strip_known_style_positives(base_p.strip()), resolved_style
            )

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

            out_path = self._frames_dir() / f"{frame_id}_rev{rev}.png"
            from previs.agents.camera_angle_router import route_master_references

            route_info = route_master_references(run_id=self.run_id, prompt_text=full_prompt, shot_id=shot_id)
            _asset_domains: dict[str, str] = {}
            try:
                _bible_for_refs = load_bible(self.run_id)
                if _bible_for_refs:
                    _asset_domains = {
                        a.identity.asset_id: a.identity.domain for a in _bible_for_refs.assets
                    }
            except Exception:
                _asset_domains = {}
            _ref_sel = select_frame_reference(
                frames=frames,
                planned_shots=_doc_for_refs.get("planned_shots") or [],
                shot_id=shot_id,
                frame_id=frame_id,
                route_info=route_info,
                asset_domains=_asset_domains,
            )
            ref_png_path = _ref_sel["reference_image_path"]
            reference_source = _ref_sel["reference_source"]
            previous_frame_id = _ref_sel["previous_frame_id"]
            frame_denoise = float(_ref_sel["denoise"])
            if previous_frame_id:
                full_prompt = (
                    f"{full_prompt} Continue the same scene from the previous frame: "
                    "identical characters, costumes, architecture and lighting; "
                    "change only the action described."
                )
            elif route_info.get("reconstruction_note"):
                full_prompt = f"{full_prompt} {route_info['reconstruction_note']}"

            render_meta = await asyncio.to_thread(
                self.router.render,
                out_path=out_path,
                scene_id=scene_id,
                shot_id=shot_id,
                frame_id=frame_id,
                prompt=full_prompt,
                revision=rev,
                image_style=resolved_style,
                negative_prompt=neg_prompt,
                reference_image_path=ref_png_path,
                denoise=frame_denoise,
                adapter_override=arguments.get("image_backend") or self.image_backend,
                model_name=arguments.get("model_name") or self.model_name,
            )
            # Visual criticism: VLM primary when enabled, Pillow validity
            # checks always. Runs off the event loop.
            critic_result = await evaluate_frame_critique(out_path, full_prompt)
            passed = bool(critic_result.get("passed"))
            defect = "" if passed else str(critic_result.get("defect_reason") or "visual_critic_failed")
            # Canvas continuity guard: a chained frame must keep the exact
            # canvas of the frame it continues (size drift breaks animatics
            # and signals that the chain did not take effect).
            if passed and previous_frame_id:
                try:
                    from PIL import Image as _PILImage

                    _prev_art = next(
                        (
                            str(f.get("artifact_path") or "")
                            for f in frames
                            if str(f.get("frame_id") or "") == previous_frame_id
                        ),
                        "",
                    )
                    if _prev_art and Path(_prev_art).is_file() and out_path.is_file():
                        with _PILImage.open(_prev_art) as _im_prev, _PILImage.open(out_path) as _im_cur:
                            if _im_cur.size != _im_prev.size:
                                passed = False
                                defect = (
                                    f"continuity_frame_size_mismatch:"
                                    f"{_im_cur.size[0]}x{_im_cur.size[1]}!=previous:{_im_prev.size[0]}x{_im_prev.size[1]}"
                                )
                except Exception:
                    pass
            image_url = f"/runs/{self.run_id}/agent/artifacts/frames/{out_path.name}"

            _camera_plan: dict[str, Any] = {}
            if _matched_shot:
                for _ck in ("lens_mm", "camera_height_m", "azimuth_deg", "elevation_deg", "framing", "movement", "axis_id", "axis_deg", "screen_direction", "camera_cue", "camera_pos_m", "set_layout_distance_m"):
                    if _matched_shot.get(_ck) is not None:
                        _camera_plan[_ck] = _matched_shot[_ck]
            if not _camera_plan:
                try:
                    from previs.agents.workers import derive_camera_fields

                    _camera_plan = derive_camera_fields("", full_prompt)
                except Exception:
                    _camera_plan = {}

            frame_record = {
                "scene_id": scene_id,
                "shot_id": shot_id,
                "frame_id": frame_id,
                "camera": _camera_plan,
                "revision": rev,
                "status": "approved" if passed else "flagged",
                "prompt": full_prompt,
                "artifact_path": str(out_path),
                "image_url": image_url,
                "render_meta": render_meta,
                "image_backend_requested": arguments.get("image_backend") or self.image_backend,
                "critic": critic_result,
                "defect_reason": defect,
                "camera_route": {
                    "reference_image_path": ref_png_path,
                    "reconstruction_note": route_info.get("reconstruction_note"),
                    "reference_source": reference_source,
                    "previous_frame_id": previous_frame_id,
                    "denoise": frame_denoise,
                },
            }
            updated = False
            for idx, frm in enumerate(frames):
                if frm.get("frame_id") == frame_id:
                    frames[idx] = frame_record
                    updated = True
                    break
            if not updated:
                frames.append(frame_record)
                state.frames_count = int(state.frames_count or 0) + 1

            scene_doc["frames"] = frames
            await store.upsert_record(namespace=vault_ns, record_id=scene_id, data=scene_doc)
            if passed:
                # A passing regeneration supersedes any rejection reviews for
                # this frame (matched by frame_id, whatever the record key).
                for _rid, _rec in await store.list_records_with_ids(namespace=f"frame_reviews:{self.run_id}"):
                    if str(_rec.get("frame_id") or "") == frame_id and str(_rec.get("decision", "")).lower() == "rejected":
                        await store.delete_record(namespace=f"frame_reviews:{self.run_id}", record_id=_rid)
                state.rejected_frames = [r for r in state.rejected_frames if str(r.get("frame_id") or "") != frame_id]
            state.flagged_frames = [f for f in state.flagged_frames if str(f.get("frame_id") or "") != frame_id]
            if not passed:
                state.flagged_frames.append(frame_record)
            return {**frame_record, "generated": True}

        if tool_name == "lock_scene_continuity":
            scene_id = str(arguments.get("scene_id") or "SC_001")
            scene_doc = await store.get_record(namespace=vault_ns, record_id=scene_id)
            if not isinstance(scene_doc, dict):
                return {"scene_id": scene_id, "locked": False, "reason": "scene_not_found"}
            audit = self.auditor.audit([scene_doc], state.rejected_frames)
            if not scene_doc.get("frames"):
                return {"scene_id": scene_id, "locked": False, "reason": "no_frames_yet"}
            if not audit["healthy"]:
                return {
                    "scene_id": scene_id,
                    "locked": False,
                    "reason": "scene_not_healthy",
                    "flagged_frames_count": audit["flagged_frames_count"],
                    "rejected_count": audit["rejected_count"],
                }
            scene_doc["locked"] = True
            await store.upsert_record(namespace=vault_ns, record_id=scene_id, data=scene_doc)
            state.unlocked_continuity_scenes = [s for s in state.unlocked_continuity_scenes if s != scene_id]
            return {"scene_id": scene_id, "locked": True, "continuity_audit": audit}

        if tool_name in {"build_animatic_manifest", "build_animatic"}:
            from previs.agents.export_agent import ExportAgent, build_animatic_mp4

            scenes_raw = [s for s in (await store.list_records(namespace=vault_ns) or []) if isinstance(s, dict)]
            scenes_raw.sort(key=lambda x: str(x.get("scene_id") or ""))
            all_frames = [f for sc in scenes_raw for f in (sc.get("frames") or [])]

            media = await asyncio.to_thread(build_animatic_mp4, self.run_id, all_frames)
            manifest_path = self._run_dir() / "animatic_manifest.json"
            anim_doc = {
                "run_id": self.run_id,
                "project_id": self.project_id,
                "scenes_count": len(scenes_raw),
                "frames_count": len(all_frames),
                "frames": all_frames,
                "manifest_artifact_path": str(manifest_path),
                "ready": True,  # manifest-ready (legacy field); see manifest_ready/media_ready below
                "manifest_ready": True,
                "media_ready": bool(media.get("media_ready")),
                "animatic": media,
                "bundle": None,  # filled below, after the bundle includes this manifest
                "created_at_utc": utc_now_iso(),
            }
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(json.dumps(anim_doc, indent=2), encoding="utf-8")
            exporter = ExportAgent()
            bundle = await asyncio.to_thread(exporter.export_bundle, self.run_id, frames=all_frames)
            anim_doc["bundle"] = bundle
            manifest_path.write_text(json.dumps(anim_doc, indent=2), encoding="utf-8")
            await store.upsert_record(
                namespace=f"animatic:{self.run_id}",
                record_id=f"animatic_{self.run_id}",
                data=anim_doc,
            )
            state.animatic_ready = bool(anim_doc["manifest_ready"] and not state.rejected_frames and not state.flagged_frames)
            return {
                "animatic_ready": state.animatic_ready,
                "manifest_ready": True,
                "animatic_media_ready": bool(media.get("media_ready")),
                "manifest_artifact_path": str(manifest_path),
                "media": media,
                "bundle": {k: bundle.get(k) for k in ("exported", "uri", "download_uri", "checksum_sha256", "media_ready")},
                "frames_count": len(all_frames),
            }

        raise ToolValidationError(f"Unknown tool {tool_name!r} reached executor")  # pragma: no cover


class AgentController:
    """Director loop with hard kill-switches and a true single-step mode."""

    def __init__(
        self,
        run_id: str,
        project_id: str,
        max_steps: int = 24,
        max_budget_usd: float = 2.0,
        max_wall_clock_sec: float = 900.0,
        planner: PlannerFn | None = None,
    ) -> None:
        validate_safe_id(run_id, "run_id")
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

    def _result(self, state: AgentRunState, steps_executed: int) -> AgentStepResult:
        manifest_ready = bool(state.animatic_ready)
        media_ready = False
        # The animatic document carries the authoritative media flag.
        anim_path = resolve_contained_path(self.run_id, "animatic_manifest.json")
        if anim_path.is_file():
            try:
                doc = json.loads(anim_path.read_text(encoding="utf-8"))
                manifest_ready = bool(doc.get("manifest_ready", doc.get("ready")))
                media_ready = bool(doc.get("media_ready"))
            except Exception:
                manifest_ready = bool(state.animatic_ready)
        return AgentStepResult(
            run_id=self.run_id,
            steps_executed=steps_executed,
            final_status=state.status,
            spent_budget_usd=state.spent_budget_usd,
            animatic_ready=state.animatic_ready,
            manifest_ready=manifest_ready,
            animatic_media_ready=media_ready,
            state=state,
        )

    async def _decide_and_act(
        self, state: AgentRunState, initial_args: dict[str, Any] | None, step_t0: float
    ) -> tuple[AgentDecision, dict[str, Any], float]:
        """One perceive→decide→act cycle. Returns (decision, tool_output, cost)."""

        obs = await self.tools.execute("inspect_run_state", {}, state)
        if initial_args:
            for key in ("screenplay_text", "default_frame_count", "image_style", "model_name", "image_backend"):
                if initial_args.get(key) not in (None, ""):
                    obs[key] = initial_args[key]
        try:
            decision = await self.planner(state, obs)
        except Exception as exc:
            decision = AgentDecision(
                status="abort",
                action=None,
                reason=f"Planner failed: {exc}",
                confidence=0.0,
                planner_source="llm",
                fallback_reason=str(exc),
            )
        state.step_count += 1

        if decision.status in {"finish", "escalate", "abort"}:
            state.history.append(
                AgentStepRecord(
                    step_number=state.step_count,
                    phase="decide",
                    decision=decision,
                    observation_summary=obs,
                    cost_delta_usd=0.0,
                )
            )
            return decision, {}, 0.0

        action = decision.action
        tool_name = action.tool_name if action else ""
        tool_args = dict(action.arguments) if action else {}
        try:
            spec = validate_tool_call(tool_name, tool_args)
        except ToolValidationError as exc:
            state.history.append(
                AgentStepRecord(
                    step_number=state.step_count,
                    phase="evaluate",
                    decision=decision,
                    observation_summary=obs,
                    tool_output={"error": str(exc)},
                    cost_delta_usd=0.0,
                    error=str(exc),
                )
            )
            state.last_error = str(exc)
            state.status = "escalated"
            return decision, {"error": str(exc)}, 0.0

        if state.spent_budget_usd + spec.estimated_cost_usd > state.max_budget_usd:
            state.status = "budget_exhausted"
            state.history.append(
                AgentStepRecord(
                    step_number=state.step_count,
                    phase="decide",
                    decision=decision,
                    observation_summary=obs,
                    cost_delta_usd=0.0,
                    error="budget_exhausted_before_tool",
                )
            )
            return decision, {"error": "budget_exhausted_before_tool"}, 0.0

        try:
            tool_out = await execute_with_retry_and_timeout(
                lambda: self.tools.execute(tool_name, tool_args, state),
                timeout_s=float(spec.timeout_s),
                max_retries=int(spec.max_retries),
                backoff_s=float(settings.tool_retry_backoff_s),
            )
        except AdapterUnavailableError as exc:
            # Requested image backend (e.g. ComfyUI) is unreachable. Stop the
            # run loudly instead of silently rendering placeholder cards.
            msg = f"Image backend unavailable: {exc}"
            state.history.append(
                AgentStepRecord(
                    step_number=state.step_count,
                    phase="evaluate",
                    decision=decision,
                    observation_summary=obs,
                    tool_output={"error": msg, "backend_error": True},
                    cost_delta_usd=0.0,
                    error=msg,
                )
            )
            state.last_error = msg
            state.status = "backend_unavailable"
            return decision, {"error": msg, "backend_error": True}, 0.0
        except Exception as exc:
            state.history.append(
                AgentStepRecord(
                    step_number=state.step_count,
                    phase="evaluate",
                    decision=decision,
                    observation_summary=obs,
                    tool_output={"error": str(exc)},
                    cost_delta_usd=0.0,
                    error=f"{tool_name} failed: {exc}",
                )
            )
            state.last_error = f"{tool_name} failed: {exc}"
            state.status = "escalated"
            return decision, {"error": str(exc)}, 0.0

        cost_delta = compute_actual_tool_cost_usd(tool_name, tool_out)
        state.spent_budget_usd = round(state.spent_budget_usd + cost_delta, 6)
        latency_ms = round((time.monotonic() - step_t0) * 1000, 2)
        await self.bus.publish(
            "agent.tool_executed",
            {
                "run_id": self.run_id,
                "step": state.step_count,
                "tool_name": tool_name,
                "planner_source": decision.planner_source,
                "estimated_cost_usd": spec.estimated_cost_usd,
                "actual_cost_usd": cost_delta,
                "latency_ms": latency_ms,
                "critic": tool_out.get("critic"),
                "provider": settings.infra_provider,
                "timestamp_utc": utc_now_iso(),
            },
        )
        new_fp = _fingerprint_state(state)
        if new_fp == state.last_state_fingerprint and tool_name != "build_animatic_manifest" and tool_name != "build_animatic":
            state.no_progress_streak += 1
        else:
            state.no_progress_streak = 0
            state.last_state_fingerprint = new_fp
        state.history.append(
            AgentStepRecord(
                step_number=state.step_count,
                phase="evaluate",
                decision=decision,
                observation_summary=obs,
                tool_output={**tool_out, "latency_ms": latency_ms},
                cost_delta_usd=cost_delta,
            )
        )
        return decision, tool_out, cost_delta

    def _apply_initial_render_defaults(self, initial_args: dict[str, Any] | None) -> None:
        if not initial_args:
            return
        if initial_args.get("image_backend"):
            self.tools.image_backend = str(initial_args["image_backend"])
        if initial_args.get("model_name"):
            self.tools.model_name = str(initial_args["model_name"])

    async def run_step(
        self, goal: str | None = None, initial_args: dict[str, Any] | None = None
    ) -> AgentStepResult:
        """Execute exactly one planner decision (used by POST /step)."""

        state = await self.load_or_init_state(goal=goal)
        self._apply_initial_render_defaults(initial_args)
        if state.status in {"completed", "failed"}:
            return self._result(state, steps_executed=0)
        state.status = "running"
        await wait_if_paused_async(self.run_id)
        step_t0 = time.monotonic()
        decision, _tool_out, _cost = await self._decide_and_act(state, initial_args, step_t0)
        if decision.status in {"finish", "escalate", "abort"} and state.status == "running":
            state.status = {"finish": "completed", "escalate": "escalated", "abort": "failed"}[decision.status]
        await self._persist_state(state)
        return self._result(state, steps_executed=1)

    async def run_loop(self, goal: str | None = None, initial_args: dict[str, Any] | None = None) -> AgentStepResult:
        started_at = time.monotonic()
        state = await self.load_or_init_state(goal=goal)
        self._apply_initial_render_defaults(initial_args)
        state.status = "running"
        # Fresh invocation: drop any stale pause/cancel flags left behind by
        # a previous run so they cannot freeze/kill this one.
        clear_control_flags(self.run_id)
        steps_this_call = 0

        await self.bus.publish(
            "agent.loop_started",
            {
                "run_id": self.run_id,
                "project_id": self.project_id,
                "max_steps": state.max_steps,
                "max_budget_usd": state.max_budget_usd,
                "provider": settings.infra_provider,
                "timestamp_utc": utc_now_iso(),
            },
        )

        while steps_this_call < self.max_steps:
            if (time.monotonic() - started_at) > self.max_wall_clock_sec:
                state.status = "escalated"
                state.last_error = "wall_clock_timeout_exceeded"
                break
            if state.spent_budget_usd >= state.max_budget_usd:
                state.status = "budget_exhausted"
                break
            if is_cancel_requested(self.run_id):
                state.status = "cancelled"
                state.last_error = "cancelled_by_user"
                break

            await wait_if_paused_async(self.run_id)
            step_t0 = time.monotonic()
            decision, _tool_out, _cost = await self._decide_and_act(state, initial_args, step_t0)
            steps_this_call += 1
            await self._persist_state(state)

            if decision.status in {"finish", "escalate", "abort"}:
                if state.status == "running":
                    state.status = {"finish": "completed", "escalate": "escalated", "abort": "failed"}[decision.status]
                break
            if state.status in {"escalated", "budget_exhausted", "failed"}:
                break
            if is_cancel_requested(self.run_id):
                state.status = "cancelled"
                state.last_error = "cancelled_by_user"
                break
            if state.no_progress_streak >= 3:
                state.status = "escalated"
                state.last_error = "no_progress_streak_exceeded"
                break
        else:
            if state.status == "running":
                state.status = "max_steps_reached"

        await self._persist_state(state)
        await self.bus.publish(
            "agent.loop_completed",
            {
                "run_id": self.run_id,
                "project_id": self.project_id,
                "steps_executed": steps_this_call,
                "final_status": state.status,
                "spent_budget_usd": state.spent_budget_usd,
                "animatic_ready": state.animatic_ready,
                "elapsed_ms": round((time.monotonic() - started_at) * 1000, 2),
                "timestamp_utc": utc_now_iso(),
            },
        )
        return self._result(state, steps_executed=steps_this_call)
