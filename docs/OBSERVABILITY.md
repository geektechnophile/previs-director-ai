# Previs Director AI — Observability Guide

| Field | Value |
|---|---|
| Status | Accepted — reflects the codebase as of 2026-12-21 |
| Audience | SRE, on-call engineers, developers |
| Scope | Logs, health/capability endpoints, metrics, audit trail, alerting, dashboard recipes |
| Companion docs | [Runbook](PRODUCTION_RUNBOOK.md) · [LLD](LLD.md) · [Security](SECURITY.md) |

---

## 1. Signals available today

| Signal | Where | Notes |
|---|---|---|
| Application logs | Container stdout (`docker compose logs previs-api`) | Structured events for loop lifecycle and tool execution |
| Health | `GET /health` | Config doctor + capability counts + live adapter probes — the single "is it OK" answer |
| Capabilities | `GET /capabilities` | Per-capability `implemented / partial / adapter_required` with limitations text; probe-cached 15 s |
| Accuracy gate | `scripts/verify_claims.py` | `ok:true` required; 12 labelled metrics (see LLD §11) |
| System sampler | `GET /studio/sys-metrics` | CPU/RAM/GPU/VRAM now + used/total GB |
| Run audit | `record_agent_run_audit` → `GET /runs/{id}/audit` | `run_completed`/`step_completed` entries: final status, steps, budget spent |
| Event stream | In-process bus + outbox → Kafka | `agent.loop_started`, `agent.tool_executed` (latency, cost, critic), `agent.loop_completed` |
| UI telemetry | Studio status strip, Agents Logs panel, Metrics bar, SysHud | Operator-facing mirror of the above |

## 2. Event & log taxonomy

| Event / log | Fields | Use |
|---|---|---|
| `agent.loop_started` | run_id, project_id, max_steps, max_budget_usd, provider, timestamp | Run inventory, cost ceiling tracking |
| `agent.tool_executed` | run_id, step, tool_name, planner_source, estimated/actual cost, latency_ms, critic verdict | Per-step latency/cost SLOs, critic quality |
| `agent.loop_completed` | run_id, steps_executed, final_status, spent_budget_usd, animatic_ready, elapsed_ms | Terminal-status rates, budget burn |
| Outbox relay logs | topic, batch size, backlog | Broker health (§3) |
| Adapter errors | `AdapterUnavailableError` with backend detail | `backend_unavailable` triage (Runbook §7.1) |
| `verify_claims` report | ok, metrics[] | Release gate + accuracy regression alarm |

## 3. Metrics catalogue (derived from existing endpoints/events)

No `/metrics` exposition exists yet (roadmap §6); everything below is derivable today
from `/health`, `/capabilities`, `/studio/sys-metrics`, audit events and the outbox table.

| Metric | Source | Alert recipe |
|---|---|---|
| Service health | `GET /health` doctor `ok` | Page if false > 5 min |
| Capability regression | `/capabilities` status diff | Warn on `implemented → adapter_required` |
| Outbox backlog depth & age | SQLite `outbox` pending rows | Warn > 5 min age, page > 30 min (only when relay enabled) |
| Run terminal-status mix | audit `final_status` | Page if `backend_unavailable` > 20%/1h |
| Budget burn per run | audit `spent_budget_usd` | Warn if median approaches cap (planner inefficiency) |
| Step latency p95 | `tool_executed.latency_ms` | Warn on 2× baseline drift (GPU contention) |
| GPU utilisation / VRAM | `/studio/sys-metrics` (+ ComfyUI `/system_stats`) | Idle-with-queue ⇒ §7.1 of Runbook |
| CPU/RAM saturation | `/studio/sys-metrics` | Warn > 85% sustained |
| Critic false-pass rate | accuracy gate metric | Page on any regression > 0 (labelled-set gate) |
| Claim-verification | CI `verify_claims` | Block deploy on `ok:false` |

## 4. Dashboards (recipes)

**Operator dashboard (single pane):**
- Panels: `/health` doctor, capability grid (from `/capabilities`), sys-metrics gauges
  (CPU/GPU/RAM/VRAM trend), run-status histogram (audit), outbox backlog gauge,
  verify-claims last-run result.

**Pipeline dashboard:**
- Per-tool latency + cost heatmap from `tool_executed` events; critic PASS/FLAGGED ratio;
  frames-per-run, rejection rate, animatic-ready rate; budget spend per run_id.

Locally, the Studio already renders most of this (Metrics bar, Agents Logs, SysHud);
in production, scrape the same endpoints with Prometheus blackbox-exporter /
json-exporter (or ship events to your log stack via the Kafka relay → warehouse).

## 5. Tracing roadmap

The event bus is the natural trace seam: every step already carries run/step ids,
latency and cost. To add OpenTelemetry later: instrument `run_loop` as the root span,
tool executions as child spans, adapter HTTP calls as client spans — no architectural
change required, correlation ids (`run_id`, `step`) already exist.

## 6. Gaps & roadmap (honest list)

| Gap | Interim mitigation |
|---|---|
| No Prometheus `/metrics` endpoint | Scrape `/health` + `/studio/sys-metrics` via json-exporter; count events from Kafka/audit |
| No distributed tracing | Event-bus records as pseudo-traces; OTel instrumentation planned (§5) |
| Logs are stdout text/events, not centrally aggregated by default | Ship container logs to Loki/CloudWatch/ELK; the Kafka relay can feed a warehouse pipeline |
| Frontend has no RUM beacons | Studio status strip mirrors backend truth; add beaconing when the edge proxy supports it |

## 7. SLO linkage

Alert thresholds and SLO targets live in the [Runbook §2/§8](PRODUCTION_RUNBOOK.md#8-alerting-thresholds-initial);
this document defines *where the numbers come from*. Review both together after each incident.
