# Synthetic test screenplays

Small Fountain-format scripts for exercising Previs Director end to end.
Each file targets a different path; parse/extract expectations below were
measured against the current deterministic parser + extractor.

## How to use

**Studio:** open `/studio`, paste a file's contents into the screenplay box,
then run Phase 1 (assets) and/or Phase 2 (storyboard). Phase 1 is optional —
Phase 2 runs directly from the screenplay text.

**API:**

```bash
# Phase 1 (asset bible)
curl -X POST localhost:8000/runs/demo_run/assets/extract-and-generate \
  -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"demo\",\"screenplay_text\":$(jq -Rs . < 01_smoke_two_scene.fountain),\"image_backend\":\"placeholder\"}"

# Phase 2 directly (no Phase 1 first)
curl -X POST localhost:8000/runs/demo_run/agent/run \
  -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"demo\",\"screenplay_text\":$(jq -Rs . < 01_smoke_two_scene.fountain),\"image_backend\":\"comfyui\",\"model_name\":\"flux-1-schnell\"}"
```

## Pack contents

| File | Exercises | Scenes | Speakers (parser) | Characters / locations / props (extractor) |
| --- | --- | --- | --- | --- |
| `01_smoke_two_scene.fountain` | Basics: INT/EXT, two-hander dialogue, parenthetical | 2 | JONAH, MARA VANCE | Mara Vance, Jonah · Coffee Shop, City Street · Leather Satchel, Table, Door, Window |
| `02_dialogue_heavy.fountain` | `(CONT'D)` cues, `(V.O.)` extensions, interrupted lines | 1 | CLARA REYES, ELIAS HART | Clara Reyes, Elias Hart · Law Office · Desk, Notebook |
| `03_montage_transitions.fountain` | `BEGIN MONTAGE`/`END MONTAGE`, `CUT TO:`, `SMASH CUT:`, `DISSOLVE TO:` (recorded as directives, not scenes) | 5 (incl. montage) | — (action only) | — · Workshop, Test Track, Control Room, Harbor · Car, Screen |
| `04_action_props.fountain` | Prop-rich extraction: vehicles, carried items, containers | 3 | MARA, RIDER, WAITRESS | Mara, Rider, Waitress · Desert Highway, Roadside Diner, Diner Back Room · Motorcycle, Helmet, Backpack, Cracked Tablet, Mug, Brass Compass, Map, Sealed Envelope, Wooden Desk, Lantern, Table |
| `05_dual_dialogue.fountain` | Fountain dual dialogue: `^` cue markers + `^^` separator | 1 | JONAH IKEDA, MARA VANCE | Jonah Ikeda, Mara Vance · Cockpit · Console |
| `06_edge_headings.fountain` | `I/E.`, `INT./EXT.`, em-dash heading (`EXT. ROOFTOP — NIGHT`) | 3 | SOFIA | Sofia · Subway Car, Airport Terminal, Rooftop · Suitcase, Phone |
| `07_continuity_arc.fountain` | Continuity arc: bandaged → drenched → shivering; envelope stays dry in plastic sleeve | 3 | MARA, REYES | Mara, Reyes · Field Hospital, Rain-Soaked Street, Safehouse · Envelope, Table |

## Known deterministic-parser limits (by design)

- Character cues containing periods (e.g. `DR. REYES`) are not recognized as
  dialogue cues — use `REYES` or `DOCTOR REYES` (see file 07).
- Characters mentioned only in action prose without dialogue may not be
  extracted (e.g. Ada in file 03); add a cue line if you need her in the bible.
- Extraction is heuristic + lexicon-based (props) and intentionally proposes
  reviewable candidates; treat bible output as a draft for HITL review.
