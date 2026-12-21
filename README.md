# Previs Director AI

Screenplay → storyboard frames → animatic, driven by an autonomous agent
loop with hard kill-switches (step cap, USD budget, wall-clock timeout,
no-progress detection), plus a Phase-1 **Asset Bible** pipeline that
extracts the physical assets in a screenplay, attaches evidence to them,
runs domain specialists (geometry, CAD, materials, simulation, rigging)
and scores every asset against five validation gates.

> **Honesty by design:** placeholder renders are labelled
> `is_placeholder=True` and never passed off as real output, dimensions
> carry explicit provenance (`measured` / `sourced` / `estimated` / …),
> unavailable backends report `executed=False` with a reason, and batch
> reporting separates completed / escalated / budget-exhausted /
> incomplete runs instead of counting them all as done.

## Architecture

```
screenplay_text
      │
      ▼
AgentController            (agents/controller.py)  planner ↔ tool executor loop
      ├── plan_scenes_and_shots ─► ScreenplayParserWorker (agents/workers.py)
      │                            + Asset Bible extraction (unified_pipeline)
      ├── generate_or_regen_frame ─► RenderRouterWorker ─► image adapter
      │      (ComfyUI HTTP, or explicitly-labelled local placeholder)
      ├── lock_scene_continuity ─► ContinuityAuditorWorker
      └── build_animatic_manifest ─► animatic_manifest.json

Asset Bible pipeline        (agents/asset_bible.py, asset_extractor.py)
  extract → reference research → domain specialists → validation gates
  evidence · dimensional · multi_view · geometry · physics

Support services
  persistence  flow_adapters/registry.py  in-memory or JSON-file records
  event bus    messaging/bus.py           agent.* lifecycle topics → telemetry
  artifacts    services/artifact_store.py per-run files under BASE_DATA_DIR
```

### Layout

| Path | What |
|---|---|
| `src/previs/agents/` | Controller, planner, workers, asset bible/extractor, domain specialists, validation gates, telemetry, replay/metrics/overview, batch runs, audit/checkpoints |
| `src/previs/agents/domain/` | Per-domain evaluators (human, animal, plant, mechanical, product, architecture, environment) + branch dispatcher |
| `src/previs/agents/validation/` | The five asset validation gates |
| `src/previs/model_adapters/` | ComfyUI HTTP image adapter (+ routing/checkpoint resolution), optional IP-Adapter injection, placeholder adapter |
| `src/previs/domain/models/` | Pydantic domain models: `UniversalAsset`, `AssetBible`, evidence/tracked properties, validation reports |
| `src/previs/services/` | Artifact store (path-safe per-run files, atomic writes) and optional-backend capability registry |
| `src/previs/flow_adapters/` | Persistence adapter resolution (in-memory / JSON-file; inject your own for a real DB) |
| `src/previs/messaging/` | In-process event bus |
| `src/previs/config/` | Environment-driven settings |
| `tests/` | Unit + end-to-end tests (offline, placeholder renderer) |

## Quickstart

Requires Python ≥ 3.11. The only runtime dependency is `pydantic`;
heavy backends (trimesh, CadQuery, Pillow) are optional extras.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # add extras as needed: .[imaging,geometry,cad]
cp .env.example .env             # optional; defaults work out of the box
pytest                           # 39 tests, no network/services needed
ruff check src tests && ruff format --check src tests
```

Run the agent loop end-to-end with the labelled placeholder renderer
(real renders need a reachable ComfyUI — see Configuration):

```bash
PREVIS_IMAGE_BACKEND=local_placeholder PREVIS_STRICT_BACKEND=false python - <<'PY'
import asyncio
from previs.agents.controller import AgentController

async def main():
    controller = AgentController(run_id="demo_run", project_id="demo",
                                 max_steps=24, max_budget_usd=1.0)
    result = await controller.run_loop(initial_args={
        "screenplay_text": (
            "INT. ABANDONED WAREHOUSE - NIGHT\n"
            "MARA pushes a cracked lantern across the floor.\n"
        ),
        "default_frame_count": 1,
    })
    print(result.final_status, result.animatic_ready, result.spent_budget_usd)

asyncio.run(main())
PY
```

Outputs land in `.previs_state/<run_id>/`: rendered frames, the asset
bible (`asset_bible.json`), geometry/CAD exports, and
`animatic_manifest.json`.

## Configuration

All optional; see [`.env.example`](.env.example) for the full list.
Key variables:

| Variable | Default | Purpose |
|---|---|---|
| `PREVIS_DATA_DIR` / `LOCAL_DATA_DIR` | `.previs_state` | Per-run artifact root |
| `PREVIS_PERSISTENCE_BACKEND` | `memory` | `memory` or `json_file` record store |
| `PREVIS_IMAGE_BACKEND` | `comfyui_http` | Image backend (`local_placeholder` for the labelled stub) |
| `PREVIS_STRICT_BACKEND` | `true` | Fail instead of silently falling back to placeholders |
| `COMFYUI_URL` / `COMFYUI_CHECKPOINT` | `http://host.docker.internal:8188` / `sd_xl_base_1.0.safetensors` | ComfyUI endpoint |
| `ENABLE_IPADAPTER` | `false` | Condition renders on approved asset master sheets |
| `OLLAMA_URL` / `OLLAMA_MODEL` | unset | Optional LLM asset extraction (falls back to a deterministic parser) |

## Development

```bash
pip install -e ".[dev]"
ruff check src tests          # lint
ruff format src tests         # format
pytest                        # tests (offline; fixtures isolate all state)
```

CI (`.github/workflows/ci.yml`) runs ruff + pytest on every push/PR.

## Status & limitations

- **Real image rendering** requires ComfyUI with the configured
  checkpoint; without it, strict mode raises `AdapterUnavailableError`.
- **3D geometry / physics** need the `geometry` extra (trimesh);
  **CAD STEP export** needs the `cad` extra (CadQuery) and otherwise
  writes a verified parametric JSON spec.
- **Persistence** ships local adapters only (in-memory / JSON files).
  Inject a database-backed adapter with
  `previs.flow_adapters.registry.set_persistence_adapter(...)` for
  multi-process use.
- `model_driven_planner` is currently an alias of the deterministic
  `default_dynamic_planner` (kept for API compatibility); rigging and
  procedural PBR maps are stubs that report `executed=False`.
