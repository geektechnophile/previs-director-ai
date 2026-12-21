import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from previs.agents.controller import AgentController
from previs.agents.health import check_agent_health
from previs.agents.llm_planner import model_driven_planner
from previs.agents.metrics import load_agent_run_metrics
from previs.agents.replay import build_agent_replay, reset_agent_run


async def _run_stack_checks(run_id: str, project_id: str) -> dict[str, Any]:
    health_before = await check_agent_health(run_id=run_id)
    controller = AgentController(
        run_id=run_id,
        project_id=project_id,
        max_steps=8,
        max_budget_usd=1.0,
        planner=model_driven_planner,
    )
    result = await controller.run_loop(
        initial_args={
            "screenplay_text": "INT. STAGE - DAY\n[FRAME_COUNT:2]\nWide shot of camera dolly.\nClose-up of lens.",
            "default_frame_count": 2,
        }
    )
    health_after = await check_agent_health(run_id=run_id)
    metrics = await load_agent_run_metrics(run_id=run_id)
    replay = await build_agent_replay(run_id=run_id)
    await reset_agent_run(run_id=run_id)

    return {
        "health_before": health_before.model_dump(mode="json"),
        "run_status": result.final_status,
        "steps_executed": result.steps_executed,
        "spent_budget_usd": result.spent_budget_usd,
        "animatic_ready": result.animatic_ready,
        "health_after": health_after.model_dump(mode="json"),
        "metrics": metrics.model_dump(mode="json") if metrics else None,
        "replay_steps": replay.steps_count if replay else 0,
    }


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    src_dir = str(repo_root / "src")
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}:{existing_pp}" if existing_pp else src_dir

    test_file = repo_root / "tests" / "test_previs_agent_loop.py"
    pytest_cmd = [sys.executable, "-m", "pytest", "-q", str(test_file)]
    proc = subprocess.run(pytest_cmd, cwd=str(repo_root), env=env, capture_output=True, text=True)

    summary = asyncio.run(
        _run_stack_checks(run_id="run_verify_stack_001", project_id="proj_verify_stack")
    )
    output = {
        "pytest_returncode": proc.returncode,
        "pytest_stdout": proc.stdout.strip(),
        "pytest_stderr": proc.stderr.strip(),
        "stack_check": summary,
    }
    print(json.dumps(output, indent=2))
    if proc.returncode != 0:
        sys.exit(proc.returncode)


if __name__ == "__main__":
    main()