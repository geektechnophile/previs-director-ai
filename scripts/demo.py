#!/usr/bin/env python3
"""One-command placeholder-profile demo.

Runs the sample screenplay through parsing, asset extraction, storyboard
frames, continuity locking and animatic/bundle export, then prints the
artifact locations and honest readiness flags. Exits non-zero unless the
loop completes. Set PREVIS_DATA_DIR to choose where artifacts are written
(default: ./.previs_demo).
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("PREVIS_IMAGE_BACKEND", "placeholder")
os.environ.setdefault("PREVIS_DATA_DIR", str(ROOT / ".previs_demo"))

from previs.agents.controller import AgentController
from previs.config.runtime_paths import get_runtime_paths

SAMPLE_SCREENPLAY = """INT. BUNKER - NIGHT
Wide shot of a command bunker. MARA stands by a metal table.

MARA
We move at dawn.

Close-up of the radar console as JONAH enters.

JONAH
The door is locked.
"""


async def _main() -> int:
    paths = get_runtime_paths()
    paths.ensure()
    controller = AgentController(
        run_id="demo_run",
        project_id="demo_project",
        max_steps=24,
        max_budget_usd=2.0,
    )
    result = await controller.run_loop(
        initial_args={
            "screenplay_text": SAMPLE_SCREENPLAY,
            "default_frame_count": 2,
            "image_style": "storyboard",
        }
    )
    run_dir = paths.run_dir("demo_run")
    print(f"status:             {result.final_status}")
    print(f"steps:              {result.steps_executed} (spent ${result.spent_budget_usd:.3f})")
    print(f"scenes / frames:    {result.state.scenes_count} / {result.state.frames_count}")
    print(f"manifest_ready:     {result.manifest_ready}")
    print(f"animatic_media_ready: {result.animatic_media_ready}  (requires ffmpeg or the imageio-ffmpeg extra)")
    print(f"run dir:            {run_dir}")
    print(f"asset bible:        {run_dir / 'asset_bible.json'}")
    print(f"animatic manifest:  {run_dir / 'animatic_manifest.json'}")
    print(f"export bundle:      {run_dir / 'exports' / 'bundle.zip'}")
    if (run_dir / "exports" / "animatic.mp4").is_file():
        print(f"animatic mp4:       {run_dir / 'exports' / 'animatic.mp4'}")
    print("Serve the Studio UI with:  uvicorn previs.api.app:app --port 8000  (then open /studio)")
    return 0 if result.final_status == "completed" else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
