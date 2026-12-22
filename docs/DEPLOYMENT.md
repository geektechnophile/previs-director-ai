# Previs Director AI — Deployment Guide

| Field | Value |
|---|---|
| Status | Accepted — reflects the codebase as of 2026-12-21 |
| Audience | DevOps/SRE, platform engineers, evaluators |
| Scope | Local (Docker Compose + bare metal) and cloud deployment, configuration, verification, updates, rollback |
| Companion docs | [HLD](HLD.md) · [LLD](LLD.md) · [Production Runbook](PRODUCTION_RUNBOOK.md) · [Security](SECURITY.md) |

---

## 1. Deployment model at a glance

The system is **container-first**. One image (`previs-api`) contains the FastAPI backend
and the built React SPA (multi-stage Dockerfile: Node 22 build → Python 3.12-slim runtime,
`EXPOSE 8000`, built-in `HEALTHCHECK`, Uvicorn CMD). Everything heavy or optional —
GPU rendering, LLM inference, search, streaming — is a **sidecar behind plain HTTP**, so
each can be swapped for a managed cloud equivalent without code changes.

```mermaid
flowchart LR
    subgraph Local["Local — docker compose (default)"]
        L1["previs-api :8000<br/>(host-published)"]
        L2["ollama · searxng · redpanda<br/>(compose network only)"]
        L3["comfyui :8188<br/>(--profile gpu)"]
        L1 --- L2
        L1 -.-> L3
    end
    subgraph Cloud["Cloud — reference (see §4)"]
        C1["ALB + TLS"]
        C2["API service (1 replica today)<br/>Fargate / Cloud Run / ACI"]
        C3["RDS Postgres* + S3 artifacts<br/>*migration path, §4.3"]
        C4["MSK / Confluent / Event Hubs"]
        C5["GPU VM: ComfyUI"]
        C6["Managed LLM API<br/>(OpenAI-compatible)"]
        C1 --> C2 --> C3
        C2 --> C4 & C5 & C6
    end
```

| Service | Image / source | Published port | Profile | Role |
|---|---|---|---|---|
| `previs-api` | built from `./Dockerfile` | `${PREVIS_PORT:-8000}:8000` | default | API + SPA + controller |
| `ollama` | `ollama/ollama` | internal | default | LLM/VLM inference (CPU) |
| `ollama-init` | `ollama/ollama` (one-shot) | — | default | Pulls `qwen2.5:3b` + `moondream` |
| `searxng` | `searxng/searxng` | internal | default | Evidence search (`deploy/searxng/settings.yml`) |
| `redpanda` | `docker.redpanda.com/redpandadata/redpanda:v26.3.2` | internal | default | Kafka API broker (dev-container mode) |
| `comfyui` | `yanwk/comfyui:latest` | `8188:8188` | **`gpu`** | Image rendering (needs NVIDIA GPU + checkpoint) |

## 2. Local deployment (Docker Compose)

### 2.1 Prerequisites

- Docker Engine / Docker Desktop with Compose v2.
- (Optional, only for the bundled ComfyUI) NVIDIA GPU + driver + `nvidia-container-toolkit`.
- ~4 GB free disk for images/models (more with the ComfyUI checkpoint).

### 2.2 Configure

```bash
cp .env.example .env   # then edit
```

Key `.env` values (see [LLD §10](LLD.md#10-configuration-reference-key-env-vars) for the full reference):

```dotenv
PREVIS_PORT=8000
COMFYUI_URL=http://comfyui:8188          # bundled ComfyUI (gpu profile)
# COMFYUI_URL=http://host.docker.internal:8188   # your own ComfyUI on the host instead
```

### 2.3 Start

```bash
docker compose up -d --build                      # API + ollama + searxng + redpanda
docker compose --profile gpu up -d comfyui        # optional: bundled GPU rendering
```

Open the studio at **http://localhost:8000/studio** and check
`GET /health` (doctor + capability counts + adapter probes) and the Metrics panel —
ComfyUI flips to *implemented* within ~15 s of answering probes.

**Using your own ComfyUI** (already configured with checkpoints): start it with
`python main.py --listen 0.0.0.0 --port 8188` so the container can reach it, set
`COMFYUI_URL=http://host.docker.internal:8188` in `.env`, and skip the `gpu` profile.
Verify from inside the API container:

```bash
docker compose exec previs-api python -c \
  "import urllib.request; print(urllib.request.urlopen('http://host.docker.internal:8188/system_stats').status)"
# → 200
```

Then pick **FLUX.1 schnell** or **Z-Image Turbo** in the Studio model dropdown. Defaults
expect `flux1-schnell-Q4_K_S.gguf` (+ t5-xxl/clip_l GGUF text encoders, `ae` VAE) or
`z_image_turbo_bf16.safetensors` (+ `qwen_3_4b` lumina2 CLIP, `ae` VAE); override with
`COMFYUI_UNET_MODEL` / `COMFYUI_CLIP_MODEL` / `COMFYUI_VAE_MODEL` / `COMFYUI_FLUX_*` if your
filenames differ.

### 2.4 Optional components

| Component | Enable with |
|---|---|
| Bundled ComfyUI | `--profile gpu` + a checkpoint in the `comfyui_models` volume |
| TripoSR image-to-3D | `docker compose build --build-arg INSTALL_IMAGE3D=true` or set `PREVIS_IMAGE3D_URL` to a TripoSR HTTP service |
| Kafka event relay | Set `KAFKA_BOOTSTRAP_SERVERS=redpanda:9092` (broker is already in the stack; relay drains the outbox) |
| LLM planner / VLM critic | `PLANNER_BACKEND=llm`, `VLM_ENABLED=true` (models pulled by `ollama-init`) |
| SearXNG evidence | `EVIDENCE_SEARCH_PROVIDER=searxng`, `EVIDENCE_SEARXNG_URL=http://searxng:8080` |

### 2.5 Updating

```bash
git pull
docker compose up -d --build     # recreate containers with the new image/config
```

> **Do not use `docker compose restart` after a pull.** Mounted config files
> (e.g. `deploy/searxng/settings.yml`, mounted as a directory) and images only refresh on
> recreate (`up -d`); a stale single-file bind mount previously broke SearXNG startup.
> Prefer `up -d` for every config/code change.

### 2.6 Everyday operations

```bash
docker compose ps                       # service health
docker compose logs -f previs-api       # API logs
docker compose exec previs-api python scripts/verify_claims.py   # capability/accuracy gate
curl localhost:8000/health              # doctor + probes
curl localhost:8000/studio/sys-metrics  # CPU/GPU sampler
```

Data persists in the `previs_data` volume (SQLite + run artefacts). Back up before upgrades — see [Runbook](PRODUCTION_RUNBOOK.md#6-backup--restore).

### 2.7 Bare-metal / development (no Docker)

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev,geometry,export]"
cd frontend && npm ci && npm run build && cd ..     # SPA → frontend/dist (auto-detected)
PREVIS_DATA_DIR=./data PYTHONPATH=src .venv/bin/uvicorn previs.api.app:app --port 8000
```

Useful dev commands: `make test` (pytest), `ruff check src tests`, `mypy src/previs`,
`python scripts/verify_claims.py`, `cd frontend && npm run dev` (Vite HMR with proxy).

## 3. Environment matrix

| Concern | Local (dev) | Staging | Production |
|---|---|---|---|
| Topology | Compose on one host | Compose on a VM or single container service | Managed container service + GPU VM (§4) |
| Persistence | SQLite (volume) | SQLite on persistent disk | Postgres migration path (§4.3); until then 1 replica + persistent disk |
| Image backend | Host ComfyUI or `gpu` profile / placeholder | Dedicated ComfyUI VM | GPU VM(s), health-probed via `/capabilities` |
| LLM | Ollama CPU (bundled) | Ollama or hosted API | Managed OpenAI-compatible API (`LLM_BASE_URL`) |
| Broker | Redpanda container | Redpanda container | Managed Kafka (MSK/Confluent/Event Hubs) |
| TLS/auth | None (localhost) | Reverse proxy + TLS | ALB/ingress + TLS; auth at proxy (see Security) |
| Secrets | `.env` (git-ignored) | CI/CD secrets | Cloud secret manager (§4.4) |

## 4. Cloud deployment

### 4.1 Reference architecture

```mermaid
flowchart TB
    Internet((Internet)) --> CDN["CDN / WAF (optional)<br/>cache /studio-assets"]
    CDN --> ALB["ALB / Ingress<br/>TLS termination · auth forwarding"]
    ALB --> API["previs-api service<br/>Fargate / Cloud Run / GKE / ACI<br/>health: GET /health"]
    API --> DB[("PostgreSQL (RDS / Cloud SQL / Azure PG)<br/>migration path — §4.3")]
    API --> OBJ[("Object storage (S3 / GCS / Blob)<br/>artefacts")]
    API --> KAF["Kafka (MSK / Confluent / Event Hubs)"]
    API --> GPUVM["GPU VM — ComfyUI<br/>(VPC-internal, no public ingress)"]
    API --> LLM["Managed LLM API<br/>OpenAI-compatible"]
    API --> SX["SearXNG (container service)<br/>or disable evidence search"]
```

Design rules that make this a lift-and-shift rather than a rewrite:

1. **The API image is unchanged.** Same Dockerfile; configuration is env-only.
2. **Sidecars become managed services** by URL: `COMFYUI_URL`, `LLM_BASE_URL`,
   `EVIDENCE_SEARXNG_URL`, `KAFKA_BOOTSTRAP_SERVERS`, `PREVIS_IMAGE3D_URL`.
3. **GPU stays off the API tier.** ComfyUI needs a GPU node/VM in the same VPC; the API
   reaches it privately. Never expose `:8188` publicly.
4. **State before scale.** SQLite is single-writer: run **one** API replica on persistent
   storage until the Postgres adapter is the resolver default (§4.3). Long runs execute
   in-request, so put a generous ALB idle timeout (≥ 15 min) or run behind an internal
   queue — see Runbook.

### 4.2 Provider mapping

| Concern | AWS | GCP | Azure |
|---|---|---|---|
| API compute | ECS Fargate / App Runner | Cloud Run / GKE | Container Apps / AKS |
| GPU VM (ComfyUI) | EC2 G5/G6 (e.g. `g5.xlarge`) | Compute Engine G2 (`g2-standard-*`) | VM NC-series (`NC6s_v3`+) |
| Database | RDS PostgreSQL | Cloud SQL PostgreSQL | Azure Database for PostgreSQL |
| Artefacts | S3 | Cloud Storage | Blob Storage |
| Kafka | MSK (or Confluent Cloud) | Confluent Cloud / Managed Kafka | Event Hubs (Kafka endpoint) |
| LLM | Bedrock / OpenAI API via `LLM_BASE_URL` | Vertex AI / OpenAI API | Azure OpenAI |
| Secrets | Secrets Manager / SSM | Secret Manager | Key Vault |
| Registry | ECR | Artifact Registry | ACR |
| Edge/TLS | ALB + ACM | Cloud Load Balancing + managed certs | Application Gateway + Key Vault certs |

### 4.3 Persistence migration path (SQLite → Postgres)

Today `resolve_persistence_adapter()` deliberately returns SQLite and warns via the config
doctor if `PERSISTENCE_ADAPTER` says otherwise; `PostgresPersistenceAdapter` (same
namespace record interface, `DATABASE_URL`/`POSTGRES_DSN`, JSON-file fallback) already
exists in `flow_adapters/postgres_minio_adapter.py`. **Before running >1 API replica:**

1. Provision managed Postgres; create the namespace tables per the adapter's DDL.
2. Flip resolver wiring (small, tested change — the adapter interface is identical).
3. Move artefact files to object storage (MinIO/S3 adapter is the seam in the same module).
4. Only then scale API replicas and/or move run execution to workers.

Until that lands: **single replica + EFS/persistent disk for `PREVIS_DATA_DIR`**, snapshot
the volume on the Runbook schedule.

### 4.4 Secrets & configuration in production

- Inject via the platform secret store (above) as env vars; never bake into the image.
- Minimum prod set: DB DSN (post-migration), `KAFKA_BOOTSTRAP_SERVERS`, `LLM_BASE_URL`
  (+ API key env for your provider), `COMFYUI_URL` (internal), `EVIDENCE_SEARXNG_URL`,
  `REQUIRE_REAL_IMAGE_BACKEND=true`, `REQUIRE_REAL_LLM=true` where applicable.
- Rotate by issuing new secret versions and rolling the service — no rebuild needed.

### 4.5 CI/CD outline (extends the existing GitHub Actions pipeline)

Existing CI already gates every push: ruff → mypy → `verify_claims` → pytest → frontend
build. Production rollout adds:

1. **Build & publish** (on tag `v*`): `docker build` (multi-stage) → push to GHCR/ECR/ACR
   with immutable tag = git SHA + semver. Optional: `--build-arg INSTALL_IMAGE3D=true`.
2. **Deploy**: update the container service to the new image tag (Blue/green or rolling);
   readiness probe = `GET /health` returning doctor `ok`.
3. **Smoke**: `GET /studio` 200, `GET /capabilities` shows expected statuses,
   `POST /runs/{smoke}/agent/cancel` returns `cancel_requested:true`.
4. **Rollback**: redeploy previous image tag (Runbook §5). Data dir is backward-compatible
   within a minor version; snapshot before major migrations.

### 4.6 Networking checklist

- API ingress: TLS only; `/studio-assets` cacheable at CDN.
- Egress from API: only to ComfyUI VM, LLM API, SearXNG, Kafka, object storage, DB.
- ComfyUI/Ollama/Redpanda ports **never** published publicly (VPC-internal or mTLS).
- SearXNG `general.contact_url` must be set (engines refuse to register without it) —
  already in `deploy/searxng/settings.yml`.

## 5. Verification after any deployment

```bash
curl -sf $BASE/health | jq '.status, .capability_counts'          # doctor ok, counts sane
curl -sf $BASE/capabilities | jq '.capabilities[] | select(.id=="image_generation_comfyui")'
curl -sf $BASE/studio/sys-metrics                                  # sampler alive
curl -sf $BASE/studio -o /dev/null -w '%{http_code}\n'             # 200 SPA
# Phase smoke: create run → extract (placeholder backend OK for smoke) → cancel mid-run
curl -sf -X POST $BASE/runs/smoke/agent/cancel                     # {"cancel_requested": true, ...}
```

If ComfyUI shows `adapter_required` while you expect it live, the probe is telling the
truth — see Runbook incident **"ComfyUI unreachable"** before assuming a code regression.
