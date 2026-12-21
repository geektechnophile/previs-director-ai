from __future__ import annotations

from typing import Any

from previs.agents.autonomous.memory import AgentMemory
from previs.agents.autonomous.planner import GoalPlanner
from previs.agents.autonomous.reflector import StepReflector
from previs.agents.autonomous.tool_registry import ToolRegistry
from previs.agents.checkpoints import save_checkpoint


class AutonomousPrevisAgent:
    """Runs Plan -> Act -> Observe -> Reflect -> Checkpoint with strict loop bounds."""

    def __init__(self, run_id: str, max_steps: int = 12) -> None:
        self.run_id = run_id
        self.max_steps = max_steps
        self.memory = AgentMemory(run_id)
        self.planner = GoalPlanner()
        self.tools = ToolRegistry()
        self.reflector = StepReflector(max_retries_per_step=2)

    def run(self, goal: dict[str, Any]) -> dict[str, Any]:
        plan = self.planner.create_plan(goal)
        steps_taken = 0
        final_status = "completed"
        trace: list[dict[str, Any]] = []

        for item in plan:
            step = item["step"]
            while True:
                if steps_taken >= self.max_steps:
                    final_status = "stopped_max_steps"
                    break
                steps_taken += 1
                out = self.tools.call(item["tool"], **item["kwargs"])
                prior_fails = self.memory.failures_for(step)
                verdict = self.reflector.evaluate(step, out, prior_fails)
                self.memory.record(step, item["tool"], "ok" if out.get("ok") else "error", out, verdict["decision"])
                trace.append({"step": step, "tool": item["tool"], "decision": verdict["decision"], "ok": out.get("ok")})

                if verdict["decision"] == "CONTINUE":
                    break
                if verdict["decision"] == "ESCALATE":
                    final_status = f"escalated_at_{step}"
                    break
            if final_status != "completed":
                break

        cp_uri = save_checkpoint(self.run_id, "autonomous_run", {"status": final_status, "steps": steps_taken, "trace": trace})
        return {
            "run_id": self.run_id,
            "status": final_status,
            "steps_taken": steps_taken,
            "available_tools": self.tools.list_tools(),
            "trace": trace,
            "checkpoint": cp_uri,
            "memory_file": str(self.memory.store_path),
        }
