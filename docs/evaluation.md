# Evaluation & Accuracy Notes

Metrics below are measured on the checked-in labelled fixtures by the test
suite (`make test`). They describe the **deterministic prototype profile**;
they are deliberately narrow claims, not generalisation guarantees.

Every metric carries a published **threshold** (regression budget). The test
suite recomputes the measured values (`tests/test_evaluation_metrics.py`)
and `scripts/verify_claims.py` fails CI when a measured value drops below
its threshold or when this block is missing/malformed.

## Labelled-set metrics (thresholds enforced)

| Metric | Labelled set | Measured | Threshold | Test |
| --- | --- | --- | --- | --- |
| Critic agreement with construction labels | 8 synthetic frames (2 good, 6 defective: blank, tiny, blurred, low-contrast, corrupt, truncated) | 1.00 (8/8) | ≥ 0.85 | `tests/test_critic_labelled_eval.py` |
| Critic false-pass rate on defective frames | 6 defective frames above | 0.00 (0/6) | ≤ 0.00 | `tests/test_critic_labelled_eval.py` |
| Character precision / recall | 3 labelled scripts, 5 characters | 1.00 / 1.00 | ≥ 0.80 each | `tests/test_extraction_corpus_eval.py` |
| Location precision / recall | 3 labelled scripts, 4 locations | 1.00 / 1.00 | ≥ 0.80 each | `tests/test_extraction_corpus_eval.py` |
| Salient-prop recall | 9 labelled props across 3 scripts | 1.00 (9/9) | ≥ 0.50 | `tests/test_extraction_corpus_eval.py` |
| Dialogue-attribution accuracy | 3 scenes with expected speakers | 1.00 (3/3) | ≥ 0.80 | `tests/test_extraction_corpus_eval.py` |
| Entity-merge correctness | "SARAH CHEN" + "SARAH" in one script | 1.00 (1/1 merged) | ≥ 1.00 | `tests/test_extraction_corpus_eval.py` |
| Parser golden pass rate | 7 golden cases: transitions (CUT TO/SMASH CUT/FADE OUT), montage headings + END MONTAGE, Fountain dual-dialogue `^`/`^^`, parentheticals, `I/E.` + `INT./EXT.` + em-dash headings, dialogue grouping, source spans | 1.00 (7/7) | ≥ 0.85 | `tests/test_parser_goldens.py` |
| Camera routing accuracy | 14 framing/lens/elevation/movement cues + 11 angle-classifier cues (front/back/left/right/overhead/close-up/three-quarter/…) | 1.00 (25/25) | ≥ 0.90 | `tests/test_camera_routing_eval.py` |
| Evidence resolution accuracy | 5 labelled cases: cross-unit agreement (ft/cm, lb/kg), cross-unit conflict, confidence weighting, datasheet ft/lb extraction with spans | 1.00 (5/5) | ≥ 0.80 | `tests/test_evidence_eval.py` |

Scope honesty: the critic labels encode **technical validity only**
(decodable, sufficient dimensions, visible structure). Semantic defects
(wrong subject, anatomy, style drift) are out of scope for the Pillow
critic by design; the optional VLM critic's human agreement remains
unmeasured and is not claimed. All labelled sets above are small and
synthetic — they are regression budgets, not generalisation estimates.

<!-- metrics:start -->
```json
{
  "critic_human_agreement": {"threshold": 0.85, "measured": 1.0, "operator": ">=", "cases": 8, "test": "tests/test_critic_labelled_eval.py"},
  "critic_false_pass_rate": {"threshold": 0.0, "measured": 0.0, "operator": "<=", "cases": 6, "test": "tests/test_critic_labelled_eval.py"},
  "extraction_character_precision": {"threshold": 0.8, "measured": 1.0, "operator": ">=", "cases": 5, "test": "tests/test_extraction_corpus_eval.py"},
  "extraction_character_recall": {"threshold": 0.8, "measured": 1.0, "operator": ">=", "cases": 5, "test": "tests/test_extraction_corpus_eval.py"},
  "extraction_location_precision": {"threshold": 0.8, "measured": 1.0, "operator": ">=", "cases": 4, "test": "tests/test_extraction_corpus_eval.py"},
  "extraction_location_recall": {"threshold": 0.8, "measured": 1.0, "operator": ">=", "cases": 4, "test": "tests/test_extraction_corpus_eval.py"},
  "extraction_prop_recall": {"threshold": 0.5, "measured": 1.0, "operator": ">=", "cases": 9, "test": "tests/test_extraction_corpus_eval.py"},
  "extraction_dialogue_attribution": {"threshold": 0.8, "measured": 1.0, "operator": ">=", "cases": 3, "test": "tests/test_extraction_corpus_eval.py"},
  "extraction_merge_correctness": {"threshold": 1.0, "measured": 1.0, "operator": ">=", "cases": 1, "test": "tests/test_extraction_corpus_eval.py"},
  "parser_golden_pass_rate": {"threshold": 0.85, "measured": 1.0, "operator": ">=", "cases": 7, "test": "tests/test_parser_goldens.py"},
  "camera_routing_accuracy": {"threshold": 0.9, "measured": 1.0, "operator": ">=", "cases": 25, "test": "tests/test_camera_routing_eval.py"},
  "evidence_resolution_accuracy": {"threshold": 0.8, "measured": 1.0, "operator": ">=", "cases": 5, "test": "tests/test_evidence_eval.py"}
}
```
<!-- metrics:end -->

## Fixture-based correctness (enforced by tests)

| Check | Fixture | Expected behaviour | Test |
| --- | --- | --- | --- |
| Scene segmentation accuracy | 2-scene golden script | 2/2 scenes, correct IDs/order | `tests/test_golden_eval.py::test_multi_scene_parser` |
| Dialogue-to-shot grouping | Dialogue after action paragraphs | speakers attributed to the correct shot; dialogue does not leak into the next action block | `tests/test_screenplay_and_assets.py` |
| Unit-change must not create a false conflict | 180 cm (datasheet) vs 1.79 m (estimate); 6 ft vs 183 cm | agreeing values across units resolve to a weighted mean with **no** conflict raised | `tests/test_evidence_eval.py`, `tests/test_evidence_conflicts.py` |
| True conflict must surface for review | 1.80 m vs 2.60 m; 6 ft vs 2.60 m | reviewable conflict, never silently averaged away | `tests/test_evidence_conflicts.py`, `tests/test_evidence_eval.py` |
| Unit normalisation | cm→m, lb→kg, ft→m | exact SI factors (0.01, 0.45359237, 0.3048) | `tests/test_evidence_conflicts.py::test_unit_normalisation` |
| Gate false-passes on negative fixtures | corrupt PNG frame record; estimate-only assets at approval; placeholder-only renders | 0 false-passes: corrupt frame fails `valid_png`; estimates fail dimensional approval; placeholders fail multi_view approval | `tests/test_camera_and_gates.py` |
| Export validity | placeholder frames → bundle + MP4 (when ffmpeg present) | ZIP entries match SHA-256 manifest; MP4 probe reports a valid video container with duration > 0 | `tests/test_geometry_physics_export.py` |
| Missing mesh blocks export | asset with real image but mesh file deleted / `mesh_uri` unset | geometry + export gates fail at export stage | `tests/test_failure_injection.py` |
| Persistence integrity | SQLite CAS/outbox/jobs + reopen | stale-version writes rejected; outbox row commits with its record; data survives reopen | `tests/test_persistence_and_planner.py` |

## Not yet measured (explicitly)

- **Semantic/VLM critic agreement**: no human semantic judgments exist yet;
  no agreement percentage is claimed for the VLM profile.
- **Generalisation beyond the labelled sets**: the sets above are small and
  synthetic. Real-screenplay extraction P/R and camera-quality-vs-ground-truth
  require a larger annotated corpus and a set-layout solver to score against.
- **Merge/split corpus correctness**: merge/split are exercised via API
  contract tests; the corpus metric covers the single-alias case only.

## Bundled-profile capability coverage (roadmap phases A-D)

Every capability status is a live, probe-based claim (see
`src/previs/services/capabilities.py`); statuses below describe the
shipped docker-compose stack, while a bare `pip install .` environment
honestly reports a lower profile (services unreachable, native libs
absent). Covered by tests in this repo:

- **A** — CadQuery STEP in the default profile (`libgl1`/`libegl1` in the
  image); sourced density table with token-phrase matching; real
  inverse-distance skin weights (`tests/test_phase_a_capabilities.py`).
- **B** — Ollama LLM extraction + `moondream` VLM critic, SearXNG
  evidence provider; deterministic fallbacks preserved
  (`tests/test_phase_b_capabilities.py`).
- **C** — 2D set-layout camera solver (one camera side per scene,
  room-clamped positions, lens widening when a wide shot cannot fit)
  (`tests/test_phase_c_camera_solver.py`).
- **D1** — ComfyUI bundled under the compose `gpu` profile (status
  follows a cached live reachability probe, not env vars alone —
  compose always sets `COMFYUI_URL`, even with the profile off); **D2** — local TripoSR adapter (in-process,
  renderer-injectable) with HTTP-service and proxy-box fallbacks;
  **D3** — Kafka relay to the bundled Redpanda broker
  (`tests/test_phase_d_capabilities.py`).

## Failure-injection coverage

- Unknown tool / missing required tool arguments → fail-closed validation errors.
- Planner LLM unreachable → labelled deterministic fallback; strict mode raises.
- Corrupt PNG / missing artifact → critic and frame gate fail.
- Stale CAS version → `PersistenceConflictError`.
- Traversal-style artifact paths → contained-path 400/404.
- Approval with estimates/placeholders → 409 with per-gate defects until a
  human supplies evidence or records a waiver.
- Cancelled job → terminal `cancelled` with `cancelled_by_request`, no result
  applied (`tests/test_failure_injection.py`, `tests/test_persistent_jobs.py`).
- Missing mesh file → export blocked at the geometry + export gates
  (`tests/test_failure_injection.py`).
