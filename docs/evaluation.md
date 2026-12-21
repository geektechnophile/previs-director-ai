# Evaluation & Accuracy Notes

Metrics below are measured on the checked-in golden fixtures by the test
suite (`make test`). They describe the **deterministic prototype profile**;
they are deliberately narrow claims, not generalisation guarantees.

## Fixture-based metrics (enforced by tests)

| Metric | Fixture | Measured | Test |
| --- | --- | --- | --- |
| Scene segmentation accuracy | 2-scene golden script | 2/2 scenes, correct IDs/order | `tests/test_golden_eval.py::test_multi_scene_parser` |
| Dialogue-to-shot grouping | Dialogue after action paragraphs | speakers attributed to the correct shot; dialogue does not leak into the next action block | `tests/test_screenplay_and_assets.py` |
| Character extraction (fixture precision/recall) | MARA/JONAH bunker script | both speakers found; slugline location found; props found via noun phrases; no fabricated characters on fixture | `tests/test_screenplay_and_assets.py::test_extraction_precision_on_fixture` |
| Alias resolution | "SARAH CHEN" + later "SARAH" | merged into one asset | `tests/test_screenplay_and_assets.py::test_first_name_alias_resolution` |
| Evidence conflict resolution | 180 cm vs 1.79 m (agree) / 1.80 m vs 2.60 m (conflict) | weighted mean within tolerance = no conflict; spread > tolerance = reviewable conflict, never silently averaged away | `tests/test_evidence_conflicts.py` |
| Unit normalisation | cm→m, lb→kg, ft→m | exact SI factors (0.01, 0.45359237, 0.3048) | `tests/test_evidence_conflicts.py::test_unit_normalisation` |
| Gate false-passes on negative fixtures | corrupt PNG frame record; estimate-only assets at approval; placeholder-only renders | 0 false-passes: corrupt frame fails `valid_png`; estimates fail dimensional approval; placeholders fail multi_view approval | `tests/test_camera_and_gates.py` |
| Camera routing (rule-based) | cue text → framing/lens/elevation | close-up → 85mm close_up; aerial → elevated wide; tracking/dolly → movement labels | `tests/test_camera_and_gates.py`, `tests/test_screenplay_and_assets.py::test_camera_derivation_rules` |
| Export validity | placeholder frames → bundle + MP4 (when ffmpeg present) | ZIP entries match SHA-256 manifest; MP4 probe reports a valid video container with duration > 0 | `tests/test_geometry_physics_export.py` |
| Persistence integrity | SQLite CAS/outbox/jobs + reopen | stale-version writes rejected; outbox row commits with its record; data survives reopen | `tests/test_persistence_and_planner.py` |

## Not yet measured (explicitly)

- **Critic ↔ human agreement**: no labelled human judgments exist yet, so no
  agreement percentage is claimed. The Pillow critic is a technical validity
  check; semantic VLM criticism requires an enabled VLM profile.
- **Extraction precision/recall beyond fixtures**: heuristic extraction is
  conservative and reviewable; corpus-level P/R awaits a labelled screenplay set.
- **Camera-quality metrics**: shot intent is rule-derived planning metadata;
  there is no set-layout solver to score against ground truth.
- **Merge/split correctness**: exercised via API contract tests (merge keeps
  aliases/occurrences, split creates a new draft asset); no corpus metric yet.

## Failure-injection coverage

- Unknown tool / missing required tool arguments → fail-closed validation errors.
- Planner LLM unreachable → labelled deterministic fallback; strict mode raises.
- Corrupt PNG / missing artifact → critic and frame gate fail.
- Stale CAS version → `PersistenceConflictError`.
- Traversal-style artifact paths → contained-path 400/404.
- Approval with estimates/placeholders → 409 with per-gate defects until a
  human supplies evidence or records a waiver.
