from __future__ import annotations

import asyncio
import json
import urllib.request
from typing import Any

from previs.agents.planner import default_dynamic_planner
from previs.agents.state import AgentAction, AgentDecision, AgentRunState
from previs.agents.tool_registry import ALLOWED_TOOL_NAMES, validate_tool_call
from previs.config.settings import settings


class PlannerUnavailableError(RuntimeError):
    pass


def _normalise_llm_plan(plan: dict[str, Any]) -> AgentDecision:
    """Convert supported LLM JSON shapes into the canonical decision type."""

    if not isinstance(plan, dict):
        raise ValueError("LLM planner returned a non-object plan")

    action_raw = plan.get("action")
    if isinstance(action_raw, dict):
        tool_name = str(action_raw.get("tool_name") or "")
        arguments = dict(action_raw.get("arguments") or action_raw.get("tool_args") or {})
        rationale = str(action_raw.get("rationale") or plan.get("rationale") or "")
        agent = str(action_raw.get("agent") or plan.get("agent") or "DirectorAgent")
    else:
        tool_name = str(plan.get("tool_name") or "")
        arguments = dict(plan.get("tool_args") or plan.get("arguments") or {})
        rationale = str(plan.get("rationale") or "")
        agent = str(plan.get("agent") or "DirectorAgent")

    status = str(plan.get("status") or ("continue" if tool_name else "finish"))
    if status not in {"continue", "finish", "escalate", "abort"}:
        raise ValueError(f"LLM planner returned invalid status: {status!r}")

    action = None
    if status == "continue":
        validate_tool_call(tool_name, arguments)
        action = AgentAction(tool_name=tool_name, arguments=arguments, rationale=rationale, agent=agent)

    confidence = plan.get("confidence", 0.65)
    try:
        confidence_f = max(0.0, min(1.0, float(confidence)))
    except Exception:
        confidence_f = 0.65

    return AgentDecision(
        status=status,  # type: ignore[arg-type]
        action=action,
        reason=str(plan.get("reason") or rationale or "LLM planner decision"),
        confidence=confidence_f,
        planner_source="llm",
    )


def _call_ollama_sync(prompt: str) -> dict[str, Any]:
    body = json.dumps(
        {
            "model": settings.llm_model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
        }
    ).encode("utf-8")
    url = f"{settings.llm_base_url.rstrip('/')}/api/generate"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=settings.llm_timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    plan = json.loads(data.get("response", "{}"))
    if not isinstance(plan, dict):
        raise ValueError("LLM returned invalid plan JSON")
    return plan


async def model_driven_planner(state: AgentRunState, obs: dict[str, Any]) -> AgentDecision:
    """Async LLM planner implementing the same contract as the controller.

    Falls back to the deterministic planner only when ``require_real_llm`` is
    false, and always records that fact on the returned decision.
    """

    planned = list(obs.get("planned_shots") or [])[:20]
    prompt = (
        "You are the director planner for a film previsualisation run. "
        "Respond strictly with JSON matching one of:\n"
        '{"status":"continue","tool_name":str,"tool_args":object,"rationale":str,"confidence":number}\n'
        '{"status":"finish"|"escalate"|"abort","reason":str,"confidence":number}\n'
        f"Allowed tools: {', '.join(ALLOWED_TOOL_NAMES)}\n"
        f"Goal: {state.goal}\n"
        f"Step: {state.step_count}\n"
        f"Scenes: {state.scenes_count}; frames: {state.frames_count}; "
        f"rejected: {len(obs.get('rejected_frames') or [])}; "
        f"flagged: {len(obs.get('flagged_frames') or [])}; "
        f"unlocked: {state.unlocked_continuity_scenes}; animatic_ready: {state.animatic_ready}\n"
        f"Planned shots sample: {json.dumps(planned)[:3000]}\n"
    )
    try:
        plan = await asyncio.to_thread(_call_ollama_sync, prompt)
        return _normalise_llm_plan(plan)
    except Exception as exc:
        if settings.require_real_llm:
            raise PlannerUnavailableError(f"LLM planner failed: {exc}") from exc
        fallback = await default_dynamic_planner(state, obs)
        fallback.planner_source = "deterministic_fallback"
        fallback.fallback_reason = str(exc)
        return fallback
