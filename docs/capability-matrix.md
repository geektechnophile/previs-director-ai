# Capability Matrix

Single source of truth: `src/previs/services/capabilities.py` (`build_capability_report()`),
surfaced at `GET /capabilities` and checked by `make verify-claims`.
Statuses below describe the **default local prototype profile** unless a
condition is noted. `implemented` means the default path executes without an
unconfigured external service; `partial` means a real but limited
implementation; `adapter_required` means an external service must be
configured; `not_implemented` means no working implementation is bundled.

| Capability ID | Status (default profile) | Adapter / implementation | Limitations |
| --- | --- | --- | --- |
| screenplay_parsing | implemented | canonical Fountain-ish parser (`ScreenplayParserWorker`) with dialogue grouping, camera-cue shot splits, source line spans | Deterministic grouping rules; unusual proprietary formats may need human review |
| asset_extraction | partial | heuristic rules (slugline/dialogue/NLP-free noun phrases) + optional Ollama LLM extraction | LLM mode is optional; heuristic mode is conservative and reviewable, not semantic understanding |
| evidence_resolution | partial | user uploads, bounded URL fetch, optional DuckDuckGo search (candidates only), datasheet text extraction, unit-normalising weighted conflict resolution with human review | Search provider is optional (`EVIDENCE_SEARCH_PROVIDER=duckduckgo`); sources are human-reviewed before attach |
| camera_planning | partial | rule-based structured `ShotPlan` fields (lens, height, azimuth/elevation, framing, movement, axis, screen direction) derived from cue text | No physical set-layout or 180-degree solver; axis values are planning metadata |
| image_generation_placeholder | implemented | explicit local placeholder cards (`LocalPlaceholderAdapter`, Pillow) | Demo/profile output only; placeholders are labelled and cannot pass approval gates without a waiver |
| image_generation_comfyui | adapter_required | ComfyUI HTTP adapter (txt2img/img2img with inpaint-capable workflow fields when configured) | Requires a reachable ComfyUI service and compatible workflows/models |
| visual_critic | partial | Pillow technical validity checks always; Ollama VLM semantic critic when `VLM_ENABLED=true` | Semantic criticism requires an enabled VLM profile; human agreement not yet measured (see docs/evaluation.md) |
| proxy_geometry | partial (implemented when the `geometry` extra / trimesh is installed) | Trimesh bounding-box proxy mesh with topology report (`geometry.mode = "proxy_box"`) | A box proxy is not object reconstruction and is labelled as such everywhere |
| image_to_3d | adapter_required (partial when `PREVIS_IMAGE3D_URL` is set) | HTTP image-to-3D adapter (`ImageTo3DHttpAdapter`): submit master-sheet image, poll job, download GLB, rescale to target extents | No reconstruction model is bundled; labelled proxy-box fallback when the service is unavailable |
| cad_step | partial | CadQuery STEP export when installed (`cad` extra); otherwise a parametric JSON spec | STEP files only exist with CadQuery installed |
| pbr_materials | implemented | material definitions + deterministic procedural PBR maps (base_color/roughness/normal PNGs) generated per material | Maps are procedural (synthesised from declared parameters), not scanned textures; unspecified materials fail approval gates |
| rigging | partial | procedural skeleton generation for biological assets (humanoid/quadruped joint hierarchies, validated, written as JSON artefacts) | Skeleton-only: skin weights are not generated (proxy meshes are unskinned); static assets are explicitly `not_rigged` |
| static_physics_checks | partial | Trimesh static mass/centre-of-mass checks + tip-over angle/stability class + ground-contact and degenerate-face checks | Not a dynamic physics solver; density is a category estimate unless a sourced density property is attached; requires a valid watertight mesh |
| animatic_mp4 | partial (implemented when system ffmpeg or the `export` extra is present) | FFmpeg concat-demuxer encode with slate timing, optional silent scratch-audio track, and ffmpeg probe validation | Without FFmpeg the manifest honestly reports `media_ready=false`; scratch audio is silent placeholder audio, not dialogue |
| export_bundle | implemented | ZIP bundle + SHA-256 `bundle_manifest.json` | Contains only artefacts present for the selected profile |
| sqlite_persistence | implemented | canonical SQLite store (WAL, CAS versions, transactional outbox, jobs) | Prototype profile; Postgres is an optional legacy extra, not the canonical store |
| kafka_event_streaming | adapter_required | outbox-to-Kafka relay publisher (`KafkaPublisher` + `relay_outbox`) draining the durable SQLite outbox | Requires `KAFKA_BOOTSTRAP_SERVERS` + kafka-python (or an injected producer); the SQLite outbox remains canonical |

## Naming honesty

- Geometry produced by the default path is a **proxy box**, never presented as reconstruction.
- Physics is **static checks** (mass/CoM/stability), never presented as dynamic simulation.
- The animatic JSON is **manifest-ready**; only a playable MP4 is **media-ready**.
- The deterministic planner is labelled `planner_source="deterministic"`;
  LLM fallbacks are labelled `deterministic_fallback` with the failure reason.
- Placeholder frames are labelled `is_placeholder=true` end-to-end.

## Verification

- `make verify-claims` — checks this matrix and README against the registry.
- `make test` — contract, golden, gate false-pass, persistence-CAS, export-bundle tests.
- `GET /capabilities` — live registry report (statuses adapt to installed extras).
