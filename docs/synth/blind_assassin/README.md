# MITHYA: The GLASS — Synthetic Screenplay Data

Complete synth screenplay + storyboard frame manifest generated from the uploaded
story bible (`blind_assassin_story_bible (1).md`), preserving its locked scene order,
characters (Kavya/GLASS, Mr. K, Arjun, Murthy, Dr. Lakshmi, Col. Rajasekhar, Prakash,
the hitman couple), locations (Kochi/Periyar), set-pieces (15-min sunset fight,
sauna partner hit, stalled-elevator climax) and voice rules (silent showing, short dry
dialogue, dark-comedy engine).

## Structure (exactly as specified)

| Level | Count |
|---|---|
| Acts | 3 — *The Sighted Blade* → *The Blind Craft* → *The Glass Archive* |
| Subacts per act | 4 (12 total) |
| Scenes per subact | 3 (36 total) |
| Frames per scene | 10 |
| **Frames per subact** | **30** |
| **Total frames** | **360** |

## Files

| File | Contents |
|---|---|
| `blind_assassin_screenplay.fountain` | Full Fountain screenplay (36 scenes, act/subact headings, 70 dialogue turns) |
| `blind_assassin_frames.json` | Machine-readable manifest: 360 records with `frame_id` FRM_001–FRM_360, scene/shot ids, camera plan (lens/framing/movement/height/az/el), prompt, cast, location, lighting, continuity chaining (master_strip → master_sheet → previous_frame @ denoise 0.5) |
| `blind_assassin_frames.md` | Human-readable frame list grouped by act/subact |

## Subact map

- **Act 1 — The Sighted Blade:** 1.1 What the River Saw · 1.2 The Ring & The Album · 1.3 Recruitment & The Machine · 1.4 Prakash
- **Act 2 — The Blind Craft:** 2.1 Hospital Bed Rest · 2.2 The Re-Engineered Flat · 2.3 Blind Kill #2 (Interval) · 2.4 Cargo Van & The Visit
- **Act 3 — The Glass Archive:** 3.1 Sunset Water · 3.2 Two Weeks · 3.3 Sauna & Warehouse · 3.4 The Stalled Lift (+ post-credits café)

## Validation (2026-12-21)

- Frames JSON: 360 unique ids, 30 per subact, 10 per scene, sequential numbering verified.
- Fountain parsed with the project's own `previs.tools.screenplay_parser`: **36/36 scenes OK**, 70 dialogue turns, 24 speakers.
