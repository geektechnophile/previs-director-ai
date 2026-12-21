import asyncio
from pathlib import Path
from previs.agents.controller import AgentController
from previs.agents.replay import reset_agent_run
from previs.agents.workers import ScreenplayParserWorker, VisualCriticWorker


def test_multi_scene_parser():
    script = """INT. BUNKER - NIGHT
Wide shot of command table.
Close-up of radar console.
EXT. ROOFTOP - DAWN
Hero looks over the city skyline."""
    scenes = ScreenplayParserWorker().parse(script)
    assert len(scenes) == 2
    assert scenes[0].scene_id == "SC_001"
    assert len(scenes[0].shots) == 2
    assert scenes[1].scene_id == "SC_002"
    assert len(scenes[1].shots) == 1


def test_golden_end_to_end_run():
    async def _run():
        run_id = "golden_eval_001"
        await reset_agent_run(run_id)
        ctrl = AgentController(run_id=run_id, project_id="proj_golden", max_steps=16, max_budget_usd=1.0)
        res = await ctrl.run_loop(initial_args={
            "screenplay_text": "INT. LAB - DAY\nWide shot.\nEXT. STREET - NIGHT\nCar passes."
        })
        assert res.final_status == "completed"
        assert res.state.scenes_count == 2
        assert res.state.frames_count == 2
        assert res.animatic_ready is True
        await reset_agent_run(run_id)

    asyncio.run(_run())
