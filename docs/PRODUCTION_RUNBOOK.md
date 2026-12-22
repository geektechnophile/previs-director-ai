# Previs Director AI — Production Runbook

| Field | Value |
|---|---|
| Status | Accepted — reflects the codebase as of 2026-12-21 |
| Audience | SRE / on-call engineers |
| Scope | SLOs, standard operations, deployment & rollback, backup/restore, incident playbooks, maintenance |
| Companion docs | [Deployment](DEPLOYMENT.md) · [Security](SECURITY.md) · [Observability](OBSERVABILITY.md) |

---

## 1. System summary (60-second version)

One container (`previs-api`) serves the React Studio and the agent controller; state lives
in SQLite under `PREVIS_DATA_DIR` (volume) with a transactional outbox that optionally
relays to Kafka. Image rendering (ComfyUI), LLM (Ollama/hosted), search (SearXNG) and the
broker (Redpanda/managed Kafka) are HTTP sidecars. If in doubt: `GET /health` tells you the
doctor status, capability counts and live adapter probes; `GET /capabilities` tells you
what the system believes is working — **trust these endpoints over assumptions**.

## 2. Service-level targets (proposed production SLOs)

| Indicator | Target | Source |
|---|---|---|
| API availability (`/health` 200) | 99.9% monthly | Uptime probe |
| Studio interactive latency (poll endpoints p95) | < 300 ms | APM / access logs |
| Run completion without infra failure | ≥ 99% of started runs reach a terminal status | Audit events |
| Outbox relay lag (oldest pending event) | < 60 s when broker configured | §4 metrics |
| Recovery point (data) | ≤ 15 min of lost state | §6 backups |
| Recovery time (service) | ≤ 30 min | §5 rollback / §6 restore |

Error budget policy: below-budget ⇒ page on-call; burning fast ⇒ freeze deploys, fix first.

## 3. Standard operations

```bash
# Local/compose stack (see DEPLOYMENT.md for cloud equivalents)
docker compose ps                                # health of every service
docker compose logs -f --tail=200 previs-api     # API logs
curl -s localhost:8000/health | jq               # doctor + capability counts + probes
curl -s localhost:8000/capabilities | jq '.capabilities[] | {id,status}'
curl -s localhost:8000/studio/sys-metrics | jq   # cpu/gpu/ram/vram now
docker compose exec previs-api python scripts/verify_claims.py   # must print ok:true
```

Run lifecycle from the API (useful in incidents):

```bash
curl -s localhost:8000/runs/<run_id>/state          # status, steps, budget spend
curl -s localhost:8000/runs/<run_id>/agent/jobs     # durable jobs for the run
curl -s -X POST localhost:8000/runs/<run_id>/agent/cancel   # cooperative stop
```

## 4. Key metrics & log references

Full catalogue in [Observability](OBSERVABILITY.md). The three numbers to check first in
any incident: `/health` doctor status, outbox backlog (pending rows in SQLite),
and `backend_unavailable` frequency in run audits.

## 5. Deployment & rollback

**Deploy (compose):**

```bash
docker compose cp .env previs-api:/dev/null 2>/dev/null || true   # no-op guard
git pull
docker compose up -d --build        # ALWAYS up -d after pull — never `restart`
docker compose exec previs-api python scripts/verify_claims.py
curl -sf localhost:8000/health && curl -sf localhost:8000/studio -o /dev/null
```

> Why not `restart`: bind-mounted config (SearXNG settings directory) and images refresh
> only on recreate. A stale single-file mount previously caused engine-registration
> failure after a pull.

**Deploy (cloud):** push new immutable image tag → rolling update of the API service →
readiness = `/health` doctor `ok` → smoke checks in [Deployment §5](DEPLOYMENT.md#5-verification-after-any-deployment).

**Rollback:** redeploy the previous image tag (compose: `git checkout <prev-tag> &&
docker compose up -d --build`). Data compatibility: SQLite schema is additive within a
minor version; snapshot (§6) before any major-version jump. If rollback follows a failed
migration, restore the pre-deploy snapshot instead.

## 6. Backup & restore

**What to back up** (single source of truth = `PREVIS_DATA_DIR`):

| Path | Contents | Criticality |
|---|---|---|
| `previs_state.db` | Runs, jobs, outbox, namespaces | **Critical** — back up first |
| `<run_id>/` dirs | Frames, master sheets, animatic, exports | High (regenerable at GPU cost) |
| `_pause_flags/` | Pause/cancel flags | Ephemeral — do not back up |

**Backup (SQLite-consistent — never copy a hot WAL file blindly):**

```bash
docker compose exec previs-api \
  python -c "import sqlite3; sqlite3.connect('/data/previs_state.db').backup(sqlite3.connect('/data/backup.db'))"
# or with the sqlite3 CLI inside the container:
sqlite3 /data/previs_state.db ".backup /data/backup-<timestamp>.db"
tar czf previs-backup-<timestamp>.tgz -C /data previs_state.db <run_id>...   # + artefacts
```

Schedule: snapshot volume + DB dump every 15 min–1 h (prod), copy off-host (object
storage with encryption, see Security). Retain ≥ 7 daily + 4 weekly.

**Restore:**

```bash
docker compose stop previs-api
# place previs_state.db (+ run dirs) into the data volume, verify integrity:
docker compose exec previs-api python -c \
  "import sqlite3; print(sqlite3.connect('/data/previs_state.db').execute('PRAGMA integrity_check').fetchone())"
docker compose up -d previs-api
curl -sf localhost:8000/health
```

**Targets:** RPO ≤ 15 min, RTO ≤ 30 min. Test a restore quarterly (staging).

## 7. Incident playbooks

### 7.1 ComfyUI unreachable (`backend_unavailable`, capability `adapter_required`)

Symptoms: Phase 2 stops immediately with an actionable message; `/capabilities` reports
`image_generation_comfyui: adapter_required`; Metrics panel agrees within ~15 s (probe TTL).

1. Check reachability from the API: `docker compose exec previs-api python -c "…/system_stats"` expecting 200.
2. Bundled profile: `docker compose --profile gpu ps comfyui` — running? checkpoint present in `comfyui_models` volume?
3. External instance: started with `--listen 0.0.0.0`? `COMFYUI_URL` points at it (`host.docker.internal:8188`)?
4. Model filenames match env (`COMFYUI_UNET_MODEL` etc.)? FLUX safetensors (non-GGUF) requires the native-workflow branch — see HLD §11.
5. Workaround: switch the run's Image backend to **Placeholder** to unblock pipeline testing.

### 7.2 Broker/Kafka down (Redpanda / MSK unreachable)

Impact: **none on runs** — the SQLite outbox is canonical; events accumulate.
1. Confirm backlog: pending outbox rows (SQL on `previs_state.db`).
2. Restart broker service; relay drains automatically (`relay_outbox`, batched ≤50).
3. If backlog grows unboundedly, check `KAFKA_BOOTSTRAP_SERVERS` typo first — relay is disabled when unset (by design, doctor warns).

### 7.3 Ollama / LLM endpoint down

Impact: LLM planner (if enabled) falls back to deterministic decisions; VLM critic (if
enabled) returns Pillow-verdict with `vlm_error` recorded — runs continue degraded, never corrupt.
1. `curl $LLM_BASE_URL/api/tags`; check `ollama-init` completed (models pulled).
2. Prod recommendation: point `LLM_BASE_URL` at the managed OpenAI-compatible API instead.

### 7.4 Stuck or runaway run

1. `GET /runs/<id>/state` — status `running` + step_count advancing?
2. Cooperative stop: `POST /runs/<id>/agent/cancel` (finishes current step → `cancelled`).
3. Nuclear option: delete `_pause_flags/<run_id>.paused` if a pause flag froze the loop
   (the loop polls it every 0.25 s); `POST …/agent/jobs/<job>/cancel` for job-level stops.
4. Hard bounds should have prevented true runaway: steps ≤ `max_steps`, spend ≤
   `max_budget_usd`, wall clock ≤ `max_wall_clock_s` — if a run exceeds these, file a bug with the audit trail attached.

### 7.5 Disk full / artefact growth

1. `df -h` on the data volume; `du -sh` per `<run_id>` dir.
2. Prune old run artefacts (keep `previs_state.db` + audits); reset runs via
   `DELETE /runs/<id>/agent/reset` to reclaim cleanly (also clears flags).
3. Long-term: archive artefacts to object storage; alert at 80% (§8).

### 7.6 Capability endpoint disagrees with reality

The registry is probe-gated (15 s cache). If `/capabilities` says implemented but rendering
fails: check probe target ≠ render target (candidate URL fallback list), then ComfyUI logs.
The system is designed to err toward `adapter_required` — a false *negative* is safe, a
false *positive* is a P2 bug: capture `/capabilities` + ComfyUI `/system_stats` in the ticket.

### 7.7 SearXNG engines not registering

Classic cause: missing `general.contact_url` in `deploy/searxng/settings.yml` (fixed in
repo) or stale mount after pull — recreate with `docker compose up -d searxng`, never `restart`.

## 8. Alerting thresholds (initial)

| Signal | Warn | Page | First action |
|---|---|---|---|
| `/health` doctor not `ok` | 2 min | 5 min | §7 triage by failing component |
| Outbox backlog age | > 5 min | > 30 min | §7.2 |
| `backend_unavailable` rate | > 5% of runs/1h | > 20%/1h | §7.1 |
| Disk usage | > 80% | > 90% | §7.5 |
| GPU utilisation (if bundled) | idle 30 min while runs queued | — | §7.1 |

## 9. Scaling notes

- **Today:** 1 API replica (SQLite single-writer). Scale sidecars instead: ComfyUI GPUs,
  Ollama, broker partitions.
- **Before multi-replica:** Postgres migration (Deployment §4.3) + shared artefact storage.
  Runs are the parallelism unit — many concurrent runs on one replica work fine; replicas
  are for HA/throughput, not correctness.
- **Batch:** `/agent/batch` with `max_batch_concurrency` for parallel scenario sweeps.

## 10. Routine maintenance

| Cadence | Task |
|---|---|
| Weekly | Review capability report + accuracy gate (`verify_claims`), disk usage, outbox backlog trend |
| Monthly | Dependency/image updates (Redpanda pinned `v26.3.2`; review `comfyui:latest` pinning), restore drill |
| Per release | Full CI green (ruff/mypy/claims/pytest/frontend build), snapshot backup before deploy |

## 11. Escalation

1. On-call SRE → runbook §7 playbook match by symptom.
2. No match ⇒ capture: `/health`, `/capabilities`, run audit (`GET /runs/<id>/audit`),
   `docker compose logs --tail=500`, sys-metrics snapshot → attach to incident ticket.
3. Data-loss suspicion ⇒ freeze writes (stop API), snapshot volume, then follow §6 restore.
