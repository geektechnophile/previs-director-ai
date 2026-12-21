from __future__ import annotations

from typing import Any


class StepReflector:
    """Evaluates each tool output and decides CONTINUE, RETRY, or ESCALATE."""

    def __init__(self, max_retries_per_step: int = 2) -> None:
        self.max_retries_per_step = max_retries_per_step

    def evaluate(self, step: str, output: dict[str, Any], prior_failures: int) -> dict[str, Any]:
        if output.get("ok"):
            return {"decision": "CONTINUE", "reason": "tool_succeeded"}
        if prior_failures < self.max_retries_per_step:
            return {"decision": "RETRY", "reason": output.get("error", "transient_failure")}
        return {"decision": "ESCALATE", "reason": f"max_retries_exceeded ({self.max_retries_per_step})"}
