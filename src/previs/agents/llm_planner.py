from __future__ import annotations

import json
import urllib.request
from typing import Any

from previs.config.settings import settings


class PlannerUnavailableError(RuntimeError):
    pass


def model_driven_planner(goal: str, state: dict[str, Any]) -> dict[str, Any]:
    """Call configured Ollama/LLM endpoint to choose the next tool action.

    Falls back cleanly only when settings.require_real_llm is False, and always
    tags the response with planner_source so callers know whether an LLM ran.
    """
    prompt = (
        "You are a film previs continuity planner. "
        "Respond strictly with JSON: {\"tool_name\": str, \"tool_args\": dict, \"rationale\": str}.\n"
        f"Goal: {goal}\n"
        f"Current step: {state.get('step', 0)}\n"
        f"Frames count: {len(state.get('frames', []))}\n"
    )
    req_body = json.dumps({
        "model": settings.llm_model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
    }).encode("utf-8")

    url = f"{settings.llm_base_url.rstrip('/')}/api/generate"
    req = urllib.request.Request(
        url,
        data=req_body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=settings.llm_timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        plan = json.loads(data.get("response", "{}"))
        if not isinstance(plan, dict) or not plan.get("tool_name"):
            raise ValueError("LLM returned invalid plan JSON")
        plan["planner_source"] = "llm"
        plan["model"] = settings.llm_model
        return plan
    except Exception as exc:
        if settings.require_real_llm:
            raise PlannerUnavailableError(f"LLM planner failed ({url}): {exc}") from exc
        from previs.agents.planner import default_dynamic_planner
        fallback = default_dynamic_planner(goal, state)
        if isinstance(fallback, dict):
            fallback["planner_source"] = "deterministic_fallback"
            fallback["fallback_reason"] = str(exc)
        return fallback
