# Previs Director AI — Documentation Index

| Document | Contents |
|---|---|
| [HLD.md](HLD.md) | High-level design: system context, architecture, components, data flow, stack, deployment topology |
| [LLD.md](LLD.md) | Low-level design: module map, state models, control-loop mechanics, adapter contracts, persistence, API surface, configuration |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Local deployment (Docker Compose, GPU profile, own-ComfyUI mode) and cloud reference architecture (AWS/GCP/Azure), scaling & migration path |
| [PRODUCTION_RUNBOOK.md](PRODUCTION_RUNBOOK.md) | SLOs, standard ops, deploy/rollback, backup & restore, incident playbooks, alert thresholds, maintenance |
| [SECURITY.md](SECURITY.md) | Trust boundaries, implemented controls, known gaps, production hardening checklist |
| [OBSERVABILITY.md](OBSERVABILITY.md) | Signals, event taxonomy, metrics catalogue, dashboards, tracing roadmap |
| [capability-matrix.md](capability-matrix.md) | Per-capability implementation status and evidence |
| [evaluation.md](evaluation.md) | Accuracy evaluation: labelled sets, gated metrics, claim verification |
| [adr/](adr/) | Architecture Decision Records (0001 single controller · 0002 SQLite outbox + Kafka relay · 0003 HTTP sidecar adapters) |

**Start here:** HLD for the *what/why*, LLD for the *how*, DEPLOYMENT to run it,
RUNBOOK to operate it. All documents reflect the codebase as of 2026-12-21.
