# previs-mvp — 8-Agent Film Pre-Visualization & Editorial Studio

Local-first, container-backed AI pre-visualization pipeline built with **FastAPI**, **LangGraph**, **PostgreSQL (`pgvector`)**, **Redis**, **MinIO**, **FFmpeg**, **Google GenAI (`gemini-3.5-flash-lite` / `gemini-3.8-flash`)**, and optional **Windows 11 RTX ComfyUI** rendering.

## Architecture
1. **Director Orchestrator (`director_orchestrator.py`)** — Validates lock snapshots and compiles execution directives.
2. **Continuity Registry (`continuity_registry.py`)** — Indexes 768-dim character, environment, and frame embeddings in `pgvector` for cross-scene visual anchoring.
3. **Script & Scene Breakdown (`script_breakdown.py`)** — Decomposes Fountain screenplays or beats into 3-shot cinematic coverage (`SH_001`..`SH_003`) at 4 or 5 FPS.
4. **Spatial Kinematics (`spatial_kinematics.py`)** — Computes lens focal length, camera height/angle, depth of field, and movement deltas.
5. **Frame Blueprint Compiler (`frame_compiler.py`)** — Assembles deterministic 3-layer visual compositions, audio cues, and continuity pointers.
6. **Visual Renderer (`visual_renderer.py`)** — Live-switchable between **Local GPU (ComfyUI 1024×576 16:9)** and **Cloud Gemini / Annotated Animatic Slates**.
7. **QC & Governance Auditor (`qc_audit.py` + `lock_interceptor.py`)** — Enforces verbatim dialogue integrity and HTTP `409` lock gates on approved characters, shots, and frames.
8. **Post-Production & Editorial Exporters (`src/previs/exporters/`)** — Generates 22,050 Hz PCM WAV scratch tracks, H.264 MP4 scene animatics, Master Reels, CMX3600 `timeline.edl`, and full `bundle.zip` production packages.

## Quick Start

### WSL2 / Ubuntu 24
```bash
chmod +x scripts/start_previs.sh
./scripts/start_previs.sh