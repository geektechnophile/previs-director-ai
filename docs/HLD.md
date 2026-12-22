# Previs Director AI — High-Level Design (HLD)

| Field | Value |
|---|---|
| Status | Accepted — reflects the codebase as of 2026-12-21 |
| Audience | Engineering, SRE/Platform, product stakeholders |
| Scope | System context, architecture, components, data flow, technology choices, deployment topology |
| Companion docs | [LLD](LLD.md) · [Deployment](DEPLOYMENT.md) · [Production Runbook](PRODUCTION_RUNBOOK.md) · [Security](SECURITY.md) · [Observability](OBSERVABILITY.md) |

---

## 1. Purpose

Previs Director AI turns a screenplay into a **previsualization (previs) package**:
extracted asset bible with approved master reference sheets (Phase 1), a continuity-locked
storyboard of generated frames (Phase 2), and a playable animatic. A single bounded
autonomous controller orchestrates ~15 specialist agents/tools under hard step, budget and
wall-clock limits, with human-approval (HITL) gates between phases. Every capability claim
the system makes is verified against live probes and a labelled accuracy gate
(`scripts/verify_claims.py`) — the system is designed to **fail closed and report honestly**
rather than pretend a missing backend works.

## 2. System context

**Actors**

| Actor | Interaction |
|---|---|
| Director / operator | Drives the React Studio: submits screenplays, approves assets & shots, starts/stops runs |
| ComfyUI operator | Provides the image-generation backend (bundled GPU sidecar or an external ComfyUI instance) |
| Downstream consumers | Subscribe to run lifecycle events on Kafka (optional relay, see §6) |
| CI | GitHub Actions: lint, types, claim verification, full test suite, frontend build |

**External systems**

- **ComfyUI** (HTTP) — image rendering (FLUX.1 / Z-Image / SDXL workflows).
- **Ollama** (HTTP, OpenAI-compatible) — LLM planner (optional) and VLM critic (optional).
- **SearXNG** (HTTP JSON API) — web evidence/reference search.
- **Kafka-compatible broker** (Redpanda locally) — optional event relay fed from a durable outbox.
- **TripoSR** (optional HTTP service) — image-to-3D mesh generation.

## 3. Architecture overview

```mermaid
flowchart TB
    subgraph Client["Operator client"]
        SPA["React Studio SPA<br/>Vite build, served by FastAPI<br/>/studio"]
    end

    subgraph API["previs-api (FastAPI, single container)"]
        R["Routers<br/>agent · assets · studio · stages"]
        C["AgentController<br/>bounded loop + HITL gates"]
        T["Tool executor + specialist agents<br/>(~15: extraction, camera, continuity,<br/>critic, geometry, rigging, CAD, export…)"]
        A["Model adapters<br/>placeholder · ComfyUI HTTP · image-to-3D"]
        DB[("SQLite canonical store<br/>runs · assets · jobs · outbox")]
        BUS["In-process event bus<br/>+ durable outbox relay"]
    end

    subgraph Sidecars["Sidecar services (compose network)"]
        OLL["Ollama<br/>LLM / VLM inference"]
        SX["SearXNG<br/>evidence search"]
        RP["Redpanda (Kafka API)<br/>event streaming"]
        GPU["ComfyUI (gpu profile)<br/>image rendering"]
    end

    SPA -- "REST + polling" --> R
    R --> C --> T --> A
    T --> DB
    C --> BUS --> DB
    BUS -. "relay when configured" .-> RP
    A -- "HTTP /prompt, /object_info" --> GPU
    T -- "chat completions (optional)" --> OLL
    T -- "JSON search API" --> SX
    A -- "HTTP (optional)" --> TRI["TripoSR service"]
```

Key structural choices (see ADRs in [`docs/adr/`](adr/)):

1. **One controller, many tools** — a single deterministic-or-LLM planner drives a bounded
   loop; domain smarts live in specialist tools, not in a peer-to-peer agent mesh ([ADR-0001](adr/0001-single-controller.md)).
2. **SQLite is canonical; Kafka is a relay** — all state lands in a transactional outbox
   first; Kafka publication is an at-least-once drain of that outbox, never the source of truth ([ADR-0002](adr/0002-sqlite-outbox-kafka-relay.md)).
3. **Sidecars over HTTP with live probes** — GPU/heavy models stay outside the API process;
   capability status is gated on live reachability, not on env vars ([ADR-0003](adr/0003-http-model-adapters.md)).

## 4. Component responsibilities

| Component | Responsibility | Tech | Scaling note |
|---|---|---|---|
| React Studio SPA | Operator console: run inputs, Phase 1/2 control, galleries, lightbox, live logs, system metrics HUD | React 19 + Vite, served as static assets by FastAPI | Stateless; CDN-friendly |
| FastAPI routers | REST surface (38+ endpoints): agent runs, asset bible, studio logs/metrics, stages inspector | FastAPI / Uvicorn | Stateless except in-flight runs (see §8) |
| AgentController | The bounded loop: perceive → decide → act → evaluate; budget/steps/wall-clock kill-switches; cooperative pause/cancel | Python asyncio | One run loop per request; runs are the unit of parallelism |
| Planner | Turns state + observations into the next tool decision. Deterministic by default; LLM-backed when `PLANNER_BACKEND=llm` | Python (`PlannerFn` contract) | Swap without touching the loop |
| Tool executor + specialists | Extraction, camera routing/solving, continuity ledger, visual critic, set layout, geometry, rigging, simulation, materials, CAD, export, evidence | Python modules under `agents/` + `domain/` | Pure functions where possible; individually testable |
| Model adapters | Render images (placeholder / ComfyUI), image→3D (TripoSR), with loud `AdapterUnavailableError` on failure | HTTP clients | Stateless; pool-friendly |
| Persistence | Run state, asset bible, job queue, audit, outbox — namespace record store | SQLite (canonical), Postgres adapter present as migration path | Single-writer today; see Deployment §"Scaling" |
| Event bus + outbox | Domain events (`agent.loop_started`, `tool_executed`, …) persisted transactionally, relayed to Kafka when configured | In-process bus + SQLite outbox | Relay is resumable; backlog is visible |
| Job queue | Durable background jobs per run (survive restarts), cancellable | SQLite-backed `PersistentJobQueue` | Worker count configurable |
| Capability registry | Single source of truth for what is implemented/partial/adapter-required; live-probe gated | `services/capabilities.py` | Read-only at runtime |
| Sidecars | Ollama (LLM/VLM), SearXNG (search), Redpanda (Kafka API), ComfyUI (GPU rendering) | Official images, compose-managed | Independently scalable/replaceable |

## 5. End-to-end data flow

**Phase 1 — Asset bible.** Screenplay text → extraction (asset extractor + style taxonomy)
→ bible persisted → master sheets rendered per asset via the image adapter (ComfyUI or
placeholder) → operator approves/rejects each sheet (HITL gate) → approved bible unlocks Phase 2.

**Phase 2 — Storyboard.** Controller loop iterates: inspect state → planner decision →
frame generation (continuity-chained: scene-stable seeds, master-strip reference, denoise
chaining) → visual critic verdict → rejected frames regenerate with reviewer notes →
animatic manifest built → events persisted to outbox and (optionally) relayed to Kafka.

```mermaid
sequenceDiagram
    participant U as Operator (SPA)
    participant API as FastAPI
    participant C as Controller
    participant T as Tools/Agents
    participant M as ComfyUI / Adapters
    participant DB as SQLite + Outbox

    U->>API: POST /runs/{id}/assets/extract-and-generate
    API->>T: extract assets, render master sheets
    T->>M: render (per asset)
    M-->>T: PNG artifacts
    T->>DB: persist bible + artefacts
    DB-->>U: bible (polling)
    U->>API: approve assets (HITL gate)
    U->>API: POST /runs/{id}/agent/run
    loop bounded steps (budget / wall-clock / cancel-aware)
        API->>C: decide → act
        C->>T: generate frame, critic, continuity
        T->>M: render frame (chained seed/reference)
        M-->>T: PNG + metadata
        T->>DB: persist frame + event (outbox)
    end
    DB-->>U: storyboard + animatic manifest
```

## 6. Messaging & eventing

Domain events are published to an in-process bus **and** written to the durable SQLite
outbox in the same transaction as the state change. When `KAFKA_BOOTSTRAP_SERVERS` is set,
a relay drains the outbox to Kafka topics at-least-once; if the broker is down, events
accumulate safely and relay resumes later. Consumers must deduplicate on event id
(at-least-once semantics).

## 7. Technology stack

| Layer | Choice |
|---|---|
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic v2 |
| Frontend | React 19, TypeScript, Vite 6 |
| Canonical store | SQLite (WAL-backed job queue/outbox tables) |
| Events | Transactional outbox → Kafka API (Redpanda locally; any Kafka-compatible broker) |
| Rendering | ComfyUI HTTP API (FLUX.1 schnell GGUF / Z-Image Turbo / SDXL workflows), Pillow placeholder renderer |
| LLM/VLM | Ollama or any OpenAI-compatible endpoint (`LLM_BASE_URL`) |
| Search | SearXNG JSON API |
| Geometry/CAD | CadQuery (OCCT), Trimesh; STEP/STL export |
| Video | FFmpeg animatic assembly |
| Packaging | Multi-stage Dockerfile (Node build → Python runtime), Docker Compose for local topology |
| CI | GitHub Actions: ruff, mypy, `verify_claims`, pytest, frontend build |

## 8. Deployment topology (summary)

Locally everything runs via Docker Compose on one host (see [Deployment](DEPLOYMENT.md)):
`previs-api` (the only always-published port, `${PREVIS_PORT:-8000}`), plus Ollama, SearXNG
and Redpanda internally, and ComfyUI under the `gpu` profile on `:8188`. In the cloud the
API moves to a managed container service and ComfyUI to a GPU VM; the sidecar contracts
(HTTP) are unchanged. **Current constraint:** SQLite is single-writer, so run the API as a
single instance until the Postgres adapter is wired in (it exists in
`flow_adapters/postgres_minio_adapter.py` but resolution intentionally falls back to SQLite).

## 9. Failure philosophy

- **Fail closed:** missing backend ⇒ `backend_unavailable`, capabilities report
  `adapter_required`, gates block approval. Nothing silently degrades to fake success.
- **Bounded autonomy:** `max_steps`, `max_budget_usd`, `max_wall_clock_sec`, no-progress
  streak — every run terminates; the operator can pause or cooperatively cancel mid-run.
- **Durable first:** state and events persist before they are published; a crash loses at
  most the in-flight step, never committed history.

## 10. Non-functional requirements

| Concern | Target / mechanism |
|---|---|
| Availability | API restart-safe (state in SQLite); sidecar loss degrades features, never corrupts runs. Prod targets in [Runbook](PRODUCTION_RUNBOOK.md#2-service-level-targets). |
| Performance | Polling UI at 1.5 s; render latency bounded by `tool_timeout_s` (120 s default) with retries. |
| Security | See [Security](SECURITY.md) — note: authentication is a deployment-layer responsibility today. |
| Observability | Health/capability endpoints, audit trail, sys-metrics, outbox depth. See [Observability](OBSERVABILITY.md). |
| Cost control | Per-run budget cap (`max_budget_usd`); steps/wall-clock caps; measured latency+cost per tool in audit events. |

## 11. Known limitations & roadmap

- Single-instance SQLite canonical store (Postgres adapter present, not yet the resolver default).
- No built-in authentication/authorization — terminate identity at a reverse proxy / cloud ALB (see Security).
- ComfyUI FLUX support uses the GGUF workflow; native-safetensors FLUX is a follow-up adapter branch.
- Full HTML→3D fidelity of TripoSR output requires the optional GPU image; default path ships a proxy mesh.
- Multi-replica API requires the Postgres migration plus shared artifact storage (MinIO/S3 adapter is the seam).
