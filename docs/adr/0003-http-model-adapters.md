# ADR-0003 — External model backends as HTTP sidecars with live capability probes

- **Status:** Accepted (2026-12-21)
- **Context:** Image rendering (ComfyUI), LLM/VLM (Ollama), search (SearXNG) and 3D
  (TripoSR) are heavy, GPU-bound, and independently evolving. Early env-only capability
  checks falsely reported ComfyUI as available when merely configured.
- **Decision:** Adapters talk plain HTTP to sidecar services and fail loudly
  (`AdapterUnavailableError` → `backend_unavailable`). Capability status in
  `services/capabilities.py` is gated on cached live probes (15 s TTL) against candidate
  URLs, never on env presence alone. Each adapter resolves what is actually installed
  (e.g. ComfyUI checkpoint discovery via `/object_info`).
- **Alternatives considered:** In-process model loading (GPU coupling, fat API image);
  env-based feature flags (proven misleading).
- **Consequences:** (+) Sidecars swap to managed cloud services by URL; honest operator
  UX; graceful degradation per feature. (−) Probe cache can lag reality by ≤15 s;
  candidate-URL probing adds minor complexity.
