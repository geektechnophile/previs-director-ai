# Previs Director AI

Local-first film previsualization prototype: turn a screenplay into a
reviewable asset bible, storyboard frames, a continuity-checked animatic
manifest (plus a playable MP4 when FFmpeg is available), and a checksummed
export bundle.

This README only claims what the capability registry can back up. Run
`make verify-claims` to check these statements against
`src/previs/services/capabilities.py` and `docs/capability-matrix.md`.

## What actually works today

- **Screenplay parsing** — deterministic Fountain-ish parser that groups
  dialogue into shots, splits on camera cues, and preserves source line spans.
- **Asset extraction** — reviewable draft bible (slugline locations, dialogue
  speakers with first-name alias resolution, animal/plant mentions, noun-phrase
  props) with confidence scores and explicit *estimate* dimensions. Humans can
  edit, merge, split, waive gates, and attach evidence; every change is audited.
- **Evidence resolution** — uploads and bounded URL fetches with SHA-256
  hashes, datasheet dimension extraction with source spans, unit normalisation
  (cm/mm/in/ft/lb → SI), and weighted conflict resolution that flags
  disagreements for human review instead of hiding them.
- **Storyboard generation** — frames rendered through a typed adapter
  interface. The default profile uses explicitly labelled placeholder cards;
  ComfyUI is supported when you configure `PREVIS_IMAGE_BACKEND=comfyui`.
- **Visual criticism** — Pillow technical validity checks always run; an
  Ollama VLM critic is primary when `VLM_ENABLED=true`. Critic-flagged frames
  are regenerated (bounded revisions) or escalated to a human.
- **Stage-aware gates** — one `GateEngine` with draft/render/approval/frame/
  export policies. Estimates, placeholders, missing meshes and unexecuted
  physics fail *approval* unless a human records a waiver with a reason.
- **Agent loop** — one async planner contract (`decide(state, obs)`) for the
  deterministic planner and the optional Ollama planner. Fallbacks are
  labelled, never silent. Tools are typed/validated; unknown tools fail.
- **Persistence** — canonical SQLite store (WAL, compare-and-swap versions,
  transactional outbox, job table). Runs survive restarts; corrupt records
  fail loudly instead of being silently reset.
- **Export** — animatic manifest + ZIP bundle with a SHA-256 manifest.
  With FFmpeg (system or the `export` extra) you also get a playable
  `animatic.mp4` with probe validation; without it, `media_ready=false`
  is reported honestly.
- **Proxy geometry & static physics** — with the `geometry` extra, assets get
  bounding-box proxy meshes (always labelled `proxy_box`, never sold as
  reconstruction) and static mass/centre-of-mass/stability checks with
  category-estimate densities.

## What is partial or not implemented

See `docs/capability-matrix.md` for the full matrix. In short: image-to-3D
reconstruction and rigging are **not implemented** in the default profile;
CAD STEP needs the optional `cad` extra; PBR map generation is not bundled;
there is no Kafka wiring (memory bus + SQLite outbox instead) and no
physical camera/set-layout solver (structured shot intent only).

## Quick start

Requires Python 3.11+.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,geometry,export]"
.venv/bin/python scripts/demo.py     # or: make demo
```

The demo runs a sample screenplay end-to-end in the placeholder profile and
prints artefact paths. Artifacts land under `PREVIS_DATA_DIR` (default
`./.previs_demo` for the demo script).

Run the API + Studio UI:

```bash
.venv/bin/uvicorn previs.api.app:app --port 8000
# open http://localhost:8000/studio
```

The Studio opens on an animated genie-lamp home offering **Masters**
(Master Sheet Generation) and **Storyboard** (Storyboard Generation)
options; each opens an enterprise workspace on the same page with a sticky
destination navigation (Inputs, created Images, Agent logs, Metrics,
Inspector) showing one clean panel at a time — responsive for phone,
tablet and laptop. See
[`frontend/README.md`](frontend/README.md) for the UI design note.

Docker (single service, FFmpeg included, `/healthz` healthcheck):

```bash
docker compose up --build
```

The compose stack bundles the full capability profile: Ollama
(`qwen2.5:3b` + `moondream` VLM), SearXNG evidence search, and Redpanda
(Kafka-compatible outbox relay) start by default; ComfyUI image
generation runs under the GPU profile (`docker compose --profile gpu up`,
put a checkpoint in the `comfyui_models` volume). Local TripoSR
image-to-3D is opt-in at image build time
(`docker build --build-arg INSTALL_IMAGE3D=true .`). Every consumer
probes its service and falls back to a labelled deterministic path when
it is unreachable, so the bare `pip install .` profile also works —
capability statuses in `src/previs/services/capabilities.py` report the
live profile honestly per environment (17/17 implemented in the bundled
stack; see `docs/evaluation.md`).

## Common commands

```bash
make test            # pytest suite
make demo            # one-command placeholder demo
make verify-claims   # README/matrix vs capability registry
make lint            # compile-check
```

## Configuration

One canonical data root (`RuntimePaths`): `PREVIS_DATA_DIR` >
`LOCAL_DATA_DIR` > `settings.data_dir`. Defaults target the local prototype
profile (SQLite, memory bus, placeholder images, deterministic planner).
See `.env.example` — no credentials are needed for the default profile.

## Documentation

Production documentation lives in [`docs/`](docs/README.md):

- [`docs/HLD.md`](docs/HLD.md) — high-level design (architecture, components, data flow)
- [`docs/LLD.md`](docs/LLD.md) — low-level design (modules, state models, control loop, adapters, API, config)
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — local (Docker Compose) and cloud deployment
- [`docs/PRODUCTION_RUNBOOK.md`](docs/PRODUCTION_RUNBOOK.md) — SLOs, operations, backup/restore, incident playbooks
- [`docs/SECURITY.md`](docs/SECURITY.md) — trust boundaries, controls, hardening checklist
- [`docs/OBSERVABILITY.md`](docs/OBSERVABILITY.md) — signals, metrics, alerting, dashboards

## Accuracy / evaluation notes

Fixture-based measurements (parser, extraction precision/recall, gate
false-pass checks on negative fixtures, export validity) live in
`docs/evaluation.md` and are enforced by the test suite.
