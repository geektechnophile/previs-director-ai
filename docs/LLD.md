# Previs Director AI — Low-Level Design (LLD)

| Field | Value |
|---|---|
| Status | Accepted — reflects the codebase as of 2026-12-21 |
| Audience | Backend/frontend engineers, reviewers, integrators |
| Scope | Module map, state models, control-loop mechanics, adapter contracts, persistence layout, API surface, configuration |
| Companion docs | [HLD](HLD.md) · [Deployment](DEPLOYMENT.md) · [Runbook](PRODUCTION_RUNBOOK.md) |

---

## 1. Repository & module map

```
src/previs/
  api/            FastAPI app, routers, SPA serving, pause-state flags
  agents/         controller, planners, specialist agents, state models
  domain/         pure domain logic (densities, camera math, style taxonomy)
  model_adapters/ ComfyUI / placeholder / image-to-3D HTTP adapters
  flow_adapters/  persistence adapters (SQLite canonical; Postgres/MinIO seam)
  messaging/      event bus, durable outbox, Kafka relay publisher
  services/       capabilities registry, job queue, artifact store, probes
  config/         settings (env-driven), runtime path resolution
frontend/src/     React Studio (components, api client, hooks)
tests/            pytest suites (unit + e2e + capability/accuracy gates)
scripts/          verify_claims.py and operational utilities
deploy/           sidecar configuration (e.g. SearXNG settings)
```

## 2. State models (Pydantic)

**`AgentRunState`** (`agents/state.py`) — the persisted run aggregate:

| Field | Type / notes |
|---|---|
| `run_id`, `project_id` | Safe-id validated (`validate_safe_id`) — used as path/query keys |
| `goal` | Natural-language goal handed to the planner |
| `status` | `initialized · running · paused · completed · escalated · budget_exhausted · max_steps_reached · failed · backend_unavailable` (+ `cancelled` at runtime via the cooperative-cancel flag) |
| `step_count`, `max_steps` | Step accounting (default 24 in controller, request-overridable) |
| `spent_budget_usd`, `max_budget_usd` | Budget accounting (default $2.00) |
| `no_progress_streak`, `last_state_fingerprint` | Livelock guard: SHA-256 fingerprint of (scenes, frames, rejected, flagged, unlocked, animatic) |
| `history[]` | `AgentStepRecord` per executed step: decision, observation summary, tool output, `cost_delta_usd`, latency |
| `scenes_count`, `frames_count`, `rejected_frames`, `flagged_frames`, `unlocked_continuity_scenes`, `animatic_ready` | Derived progress counters feeding the fingerprint |

**`AssetBible` / `Asset`** — Phase 1 output: identity (id, canonical name, category, domain),
properties with evidence refs, artefacts (kind, uri, adapter/model provenance, revision,
`is_placeholder` flag, generation metadata incl. elapsed ms, evidence provenance), review
status (`pending → approved/rejected`), waivers. Approval is the HITL gate for Phase 2.

**`PersistentJobQueue`** (`services/job_queue.py`) — SQLite-backed durable jobs
(`status`, `run_id`, attempts) in the same DB file as run state; survives restarts;
`cancel(job_id)` marks cancellation. `max_workers` default 2.

## 3. Control loop mechanics

`AgentController.run_loop()` (`agents/controller.py`) executes a bounded perceive→decide→
act→evaluate cycle. Guards are evaluated **every iteration, before acting**:

| Guard | Trigger | Terminal status |
|---|---|---|
| Wall clock | `elapsed > max_wall_clock_sec` (900 s) | `escalated` (`wall_clock_timeout_exceeded`) |
| Budget | `spent_budget_usd >= max_budget_usd` | `budget_exhausted` |
| Cooperative cancel | `is_cancel_requested(run_id)` flag file (`POST /agent/cancel`) | `cancelled` (`cancelled_by_user`) |
| Pause | `is_paused(run_id)` flag file — loop waits (0.25 s poll) | resumes; does not consume steps |
| No progress | identical state fingerprint 3× consecutively | `escalated` (`no_progress_streak_exceeded`) |
| Step cap | `steps_this_call >= max_steps` | `max_steps_reached` |
| Planner decision | `finish / escalate / abort` | `completed / escalated / failed` |
| Backend unavailable | adapter raises during render | `backend_unavailable` (fail-closed stop with remediation message) |

`run_step()` executes exactly one cycle (single-step mode used by tests/debug tooling).
State is persisted after **every** step (`_persist_state`) and lifecycle events are
published (`agent.loop_started`, `agent.tool_executed` with latency+cost,
`agent.loop_completed`). Stale pause/cancel flags are cleared at loop start so a previous
invocation cannot freeze or kill a fresh run. Cancellation is cooperative: the in-flight
step finishes (a render already sent to ComfyUI completes), then the loop stops — the
current step is never half-written.

## 4. Planner contract

```python
PlannerFn = Callable[[AgentRunState, dict[str, Any]], Awaitable[AgentDecision]]
```

- **Deterministic planner** (default): explicit rule sequencing — rejected-frame regeneration
  first, then parse/generate/critic/continuity/animatic progression. Deterministic given the
  same state; no network calls; used in CI and whenever `PLANNER_BACKEND` is unset.
- **LLM planner** (`agents/llm_planner.py`): same contract against any OpenAI-compatible
  endpoint (`LLM_BASE_URL`, e.g. Ollama). Falls back to deterministic decisions on planner
  failure (`planner_source="deterministic_fallback"`), never blocks the loop.
- `AgentDecision{status: continue|finish|escalate|abort, action?, reason, confidence, planner_source}`.

## 5. Tool registry & specialist agents

`DynamicToolExecutor` dispatches planner actions to tools; each tool is a narrow function
with a typed output recorded in `history[].tool_output`. Specialist modules (`agents/`):

| Area | Modules | Role |
|---|---|---|
| Intake | `asset_extractor`, `asset_bible_extractor`, `asset_bible`, `unified_pipeline` | Screenplay → parser/scene graph → asset bible; style-aware prompting |
| Imaging | `image_styles`, `master_sheet_templates`, `multi_angle_generator` | Finish×Medium×Colour taxonomy → 11 style presets; master-sheet composition |
| Camera | `camera_angle_router`, `set_layout_solver`, `measurement` | Shot-type routing; 3D set layout with camera positions stored on frame records |
| Continuity | `continuity` | Continuity ledger, locked descriptive tokens, scene-stable seeds, frame chaining |
| Critic | visual critic in controller flow + `governance_validator` | PASS/FLAGGED verdicts, defect reasons, false-pass-rate gate |
| Physicality | `geometry_agent`, `material_agent`, `simulation_agent`, `rigging_agent`, `structure_agent`, `domain/densities` | Densities (~37 materials), inverse-distance² rigging top-4 → skinned vs skeleton-only |
| CAD/export | `cad_agent`, `export_agent` | CadQuery solids, STEP/STL/GLB export, animatic manifest (FFmpeg) |
| Evidence | `evidence_search`, `evidence_resolver`, `reference_research` | SearXNG-backed reference research with authority/hash provenance |
| Governance | `gates` (validation), `run_control`, `checkpoints`, `audit`, `metrics`, `overview`, `replay` | Approval gate matrix, reset/replay, per-run audit + metrics rollups |

## 6. Model adapter contracts

Adapters implement one loud contract: succeed with real artefacts or raise
`AdapterUnavailableError`. There is no silent placeholder substitution when a real backend
was requested (`require_real_image_backend` enforces this at the settings layer).

| Adapter | Backend | Contract details |
|---|---|---|
| Placeholder renderer | Pillow (in-process) | Deterministic stand-in frames; labelled `is_placeholder` |
| `ComfyUIHttpAdapter` | ComfyUI HTTP | Resolves installed checkpoints via `/object_info`; workflows: FLUX.1-schnell (GGUF `UnetLoaderGGUF` + dual CLIP + AE VAE), Z-Image Turbo (native `UNETLoader` + lumina2 CLIP + AE), SDXL (`CheckpointLoaderSimple`); candidate URL probing (`COMFYUI_URL` + fallbacks); continuity via reference upload (IP-Adapter path) + chained denoise |
| `image3d` | TripoSR (local → HTTP service → proxy box) | `PREVIS_IMAGE3D_URL` or in-image install (`INSTALL_IMAGE3D=true`); honest fallback to proxy mesh |

**Capability gating.** `services/capabilities.py` derives each capability's status from
*live probes*, not env presence: the ComfyUI claim additionally requires a cached (15 s TTL)
`/system_stats` (or `/object_info`) success against candidate URLs — "configured but down"
reports `adapter_required` with exact operator remediation. `verify_claims()` cross-checks
the registry against the test-suite evidence and the 12-metric accuracy gate (11 labelled
metrics at 1.0, `critic_false_pass_rate` 0.0, 82 labelled cases).

## 7. Persistence layout

Canonical root = `PREVIS_DATA_DIR` → `LOCAL_DATA_DIR` → `settings.data_dir` → `/tmp/previs_data`
(`config/runtime_paths.py:get_runtime_paths`, resolved dynamically — tests override via env).

```
<data_root>/
  previs_state.db          SQLite: agent_runs, jobs, outbox, namespaces
  <run_id>/                per-run artefacts (frames, sheets, animatic, exports)
  _pause_flags/            <run_id>.paused / <run_id>.cancel flag files (cooperative control)
  persistence/             namespace record files (adapter seam)
```

- **Record store:** `get_record/upsert_record(namespace, record_id, data)` over SQLite;
  `PostgresPersistenceAdapter` (same interface, JSON-file fallback) exists in
  `flow_adapters/postgres_minio_adapter.py` as the multi-instance migration path.
- **Path safety:** every run/project id passes `validate_safe_id`; reset refuses any target
  outside the data root and clears control flags.
- **Outbox:** `messaging/outbox.py` — events written transactionally with state;
  `kafka_publisher.relay_outbox()` drains with `limit` batching; broker outage ⇒ backlog grows, nothing lost.

## 8. API surface

Routers (`api/app.py`): `agent_router` + `agent_batch_router` (`/runs/{run_id}/agent`, 20
routes), `asset_routes_router` (15), `studio_router` (live logs/sys-metrics + legacy page),
`studio_stages_router` (stages inspector). Full machine-readable surface: OpenAPI at `/docs`.
Representative endpoints:

| Method & path | Purpose |
|---|---|
| `POST /runs/{id}/assets/extract-and-generate` | Phase 1: extract + render master sheets (abortable client-side) |
| `POST /runs/{id}/assets/{assetId}/approve`, `.../approve-all` | HITL approval |
| `POST /runs/{id}/agent/run` | Phase 2: run the controller loop (long-polling; abort via cancel) |
| `POST /runs/{id}/agent/step` | Single-step execution (debug/tests) |
| `POST /runs/{id}/agent/cancel` | Cooperative stop → run finishes `cancelled` |
| `POST /runs/{id}/agent/jobs/{jobId}/cancel`, `GET .../jobs` | Durable job control/visibility |
| `DELETE /runs/{id}/agent/reset` | Wipe run (state, artefacts, flags) |
| `GET /runs/{id}/state`, `/runs/{id}/gates`, `/runs/{id}/audit`, `/runs/{id}/metrics` | Operator read models |
| `GET /health` | Doctor + capability counts + adapter probes |
| `GET /capabilities` | Claim registry with live statuses |
| `GET /studio/sys-metrics` | CPU/RAM/GPU/VRAM sampler (nvidia-smi → ComfyUI `/system_stats` fallback) |
| `GET /studio` | React SPA entry (legacy inline page when unbuilt) |

Runs execute **in-request** on the ASGI worker (the `run` POST blocks until the loop
terminates); the SPA polls state/logs at 1.5 s and aborts via the cancel endpoint. Batch
runs (`/agent/batch`) reuse the same controller with `max_batch_concurrency`.

## 9. Frontend architecture

React 19 SPA (`frontend/src/`): `App.tsx` orchestrates views (Genie home → Masters →
Storyboard) and phase handlers; components include `SysHud` (docked metrics, drag-to-undock),
`GalleryPager` (windowed pagination), `FramesGrid`/`AssetBiblePanel` (staggered cards +
click Lightbox), `ImageHoverPreview` (cursor thumbnail), `ConfirmModal` (spring sheet),
`SectionNav` (ARIA tabs), `AgentLogsPanel`, `StagesInspector`, `MetricsBar`, `AdapterChips`.
State is server-owned: the SPA polls `getAgentState/getAssets` (1.5 s, busy-guarded) and
renders derived counts (frames, approvals). Motion is a CSS token system
(`--ease-spring/--ease-out/--ease-pop`) with `prefers-reduced-motion` support. Phase buttons
morph Start↔Stop and cross-disable while busy.

## 10. Configuration reference (key env vars)

All via `config/settings.py` (env-prefixed by field name, `PREVIS_*` overrides in compose `.env`):

| Variable | Default | Meaning |
|---|---|---|
| `PREVIS_PORT` | `8000` | Host port for previs-api |
| `PREVIS_DATA_DIR` | `/tmp/previs_data` | Canonical data root |
| `PERSISTENCE_ADAPTER` | `sqlite` | `postgres` currently resolves with a doctor warning (see §7) |
| `COMFYUI_URL` | `http://comfyui:8188` | ComfyUI base URL (`host.docker.internal:8188` for a host instance) |
| `COMFYUI_UNET_MODEL` / `COMFYUI_CLIP_MODEL` / `COMFYUI_VAE_MODEL`, `COMFYUI_FLUX_*` | z-image/flux GGUF defaults | Checkpoint filenames |
| `IMAGE_BACKEND` (`image_backend`) | `placeholder` | Default render backend; the Studio defaults runs to `comfyui` |
| `LLM_BASE_URL` / `LLM_MODEL` / `PLANNER_BACKEND` | ollama / `qwen2.5:3b` / `deterministic` | Planner LLM (optional) |
| `VLM_ENABLED` / `VLM_MODEL` | `false` / `llava:7b` | Visual critic model (optional) |
| `EVIDENCE_SEARCH_PROVIDER` / `EVIDENCE_SEARXNG_URL` | `none` / — | SearXNG evidence search |
| `KAFKA_BOOTSTRAP_SERVERS` | — | Enables outbox→Kafka relay when set |
| `PREVIS_IMAGE3D_URL` | — | TripoSR HTTP service (optional) |
| `MAX_RUN_BUDGET_USD`, `MAX_WALL_CLOCK_S`, `TOOL_TIMEOUT_S` | `2.0`, `900`, `120` | Autonomy bounds |
| `REQUIRE_REAL_IMAGE_BACKEND`, `REQUIRE_REAL_LLM` | `false` | Fail-loud hardening switches |

## 11. Testing strategy

- **Unit/integration:** pytest suites per phase (capabilities A–D, controller loop, ComfyUI
  e2e against a mock server, camera solver, continuity, studio SPA serving).
- **Accuracy gate:** `scripts/verify_claims.py` — must return `ok:true`; 12 gated metrics
  over labelled sets (extraction, camera routing, critic false-pass 0.0, …).
- **Static gates (CI):** `ruff check`, `mypy src/previs`, `compileall`.
- **Frontend:** `tsc --noEmit` + Vite build in CI (node job).
- Current baseline: **162 passed, 2 skipped** (STEP-export + native TripoSR tests skip
  without system GL libs; they run in the Docker image/CI).
