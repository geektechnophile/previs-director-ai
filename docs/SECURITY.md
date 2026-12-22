# Previs Director AI — Security Design & Hardening Guide

| Field | Value |
|---|---|
| Status | Accepted — reflects the codebase as of 2026-12-21 |
| Audience | Security reviewers, platform engineers, evaluators |
| Scope | Trust boundaries, current controls, known gaps, production hardening requirements |
| Companion docs | [HLD](HLD.md) · [Deployment](DEPLOYMENT.md) · [Runbook](PRODUCTION_RUNBOOK.md) |

---

## 1. Posture summary (read this first)

Previs Director AI is a **single-team creative-tooling system**. Its security design is
deliberately honest: the application layer implements strong **input-safety, path-safety
and fail-closed** controls, while **authentication, TLS and network perimeter are
deployment-layer responsibilities** (reverse proxy / cloud ALB) — as is standard for
internal tools, but a hard requirement before any internet exposure. This document states
exactly what exists today and what production must add; nothing is oversold.

## 2. Assets & trust boundaries

| Asset | Sensitivity | Notes |
|---|---|---|
| Screenplay text & project bible | **High** — unreleased creative IP | Treat like customer source code |
| Generated artefacts (frames, sheets, animatics) | High | Same handling as screenplay |
| Run state / audit trail | Medium | Provenance + cost data |
| Provider credentials (LLM API keys, broker creds) | High | Env/secret-store only, never in repo or image |
| GPU renderer (ComfyUI) | Medium | Unauthenticated HTTP locally — must stay VPC-internal in prod |

```mermaid
flowchart LR
    OP["Operator browser"] -- "TLS (prod)" --> EDGE["Reverse proxy / ALB<br/>authN · TLS · rate limit"]
    EDGE --> API["previs-api<br/>input validation · safe-ids"]
    API --> DB[("SQLite / Postgres")]
    API -- "private network only" --> SIDE["ComfyUI · Ollama · SearXNG · Kafka"]
    OP -. "direct (local dev only)" .-> API
```

Trust rule: **everything left of the proxy is untrusted; everything right of the API
process must be private-network only.** Sidecar admin surfaces (ComfyUI `:8188`,
Ollama `:11434`, Redpanda console) are never published publicly.

## 3. Controls implemented in the application today

| Control | Mechanism |
|---|---|
| Path traversal prevention | Every `run_id`/`project_id`/asset id passes `validate_safe_id` before filesystem or store use |
| Destructive-operation guard | Reset refuses targets outside the data root; clears control flags; UI requires explicit modal confirmation (focus on Cancel) |
| Fail-closed backends | Missing/unreachable ComfyUI/LLM ⇒ loud `AdapterUnavailableError` / `backend_unavailable`; placeholders only when explicitly selected or labelled `is_placeholder` |
| Capability honesty | Status derived from live probes, not env vars — operators can't be misled into trusting a dead backend |
| Bounded autonomy (cost/abuse) | Per-run `max_steps`, `max_budget_usd`, `max_wall_clock_s`, no-progress streak; cooperative cancel/pause |
| Secrets hygiene | All credentials via env (`LLM_BASE_URL` keys, DSNs, broker servers); `.env` is git-ignored; no secrets baked into the image |
| Provenance & audit | Every artefact records adapter/model/revision; evidence carries authority + content hash; full run audit trail |
| Dependency hygiene | Pinned broker image (`redpandadata/redpanda:v26.3.2`); CI runs ruff/mypy/claim-verification/tests on every push |

## 4. Known gaps & required production hardening

| Gap | Risk | Required mitigation (production) |
|---|---|---|
| **No built-in authentication/authorization** | Anyone reaching the API can drive runs | Terminate identity at reverse proxy/ALB (OIDC, mTLS, or cloud IAM); never expose the API bare |
| **No TLS in the app** | Screenplay IP in cleartext on the wire | TLS at ALB/ingress (ACM/managed certs); HSTS; redirect HTTP→HTTPS |
| **Sidecars unauthenticated** | ComfyUI/Ollama abuse, GPU theft | VPC-private placement; security groups/NSGs; optional mTLS |
| **Secrets in `.env` (local)** | Host compromise ⇒ credential leak | Cloud secret manager (Deployment §4.4); short-lived DB creds; rotation runbook |
| **`comfyui:latest` floating tag** | Supply-chain drift | Pin by digest in prod compose/ECS task def; review upgrades deliberately |
| **No rate limiting / quotas per user** | Cost abuse via runaway runs | Edge rate limits + per-run budget caps (already in-app) + per-tenant quotas at proxy |
| **Backups unencrypted by default** | Artefact IP exposure at rest | Encrypted volume/object storage (KMS-managed keys); encrypted backup archives |
| **Container runs as root (base image default)** | Container escape impact amplified | Add non-root `USER`, read-only rootfs where feasible, drop capabilities in prod task defs |
| **SearXNG/Redpanda default configs** | Info disclosure, open relay behaviour | Prod settings review: bind internal only, disable public instances/metrics endpoints |

## 5. Data protection

- **In transit:** TLS everywhere outside the VPC; internal sidecar traffic stays in the
  private network (add mTLS for regulated environments).
- **At rest:** encrypted data volume + encrypted backups (cloud-managed keys).
- **Retention:** prune run artefacts per Runbook §7.5; screenplay text should have a
  documented retention window agreed with the content owners.
- **Erasure:** `DELETE /runs/{id}/agent/reset` removes state + artefacts + flags for a run;
  verify backups age out per retention schedule.

## 6. Supply-chain & SDLC controls

- CI gates (ruff, mypy, `verify_claims`, pytest, frontend build) run on every push/PR.
- Pin production images by digest; treat `comfyui:latest` as a dev convenience only.
- Review new sidecar images against vendor registries (the Redpanda namespace move in
  Dec 2026 is the cautionary tale: `redpandadata/redpanda:v26.3.2` is the maintained path).
- Secrets scanning of the repo recommended (gitleaks/trufflehog in CI) as a fast follow.

## 7. Incident response (security)

1. Suspected credential leak ⇒ rotate secret in manager, roll service, review audit events
   (`GET /runs/{id}/audit`) and proxy access logs.
2. Suspected data exposure ⇒ §2 asset table defines blast radius; freeze by stopping the
   API tier (`docker compose stop previs-api` / scale service to 0) per Runbook §11.
3. Malicious/buggy automation ⇒ use cooperative cancel (`POST /runs/{id}/agent/cancel`);
   budget caps bound financial impact meanwhile.

## 8. Pre-production checklist

- [ ] Auth + TLS terminated at edge; API unreachable except via proxy
- [ ] Sidecars VPC-private; no public `:8188`/`:11434`/broker listeners
- [ ] Images pinned by digest; vulnerability scan clean (Trivy/Inspector)
- [ ] Secrets in manager; `.env` only in local dev; rotation tested
- [ ] Encrypted volume + backups; restore drill completed
- [ ] Rate limits + budget alerts wired to Observability dashboards
- [ ] SearXNG/Redpanda prod config reviewed; contact_url set; metrics endpoints restricted
