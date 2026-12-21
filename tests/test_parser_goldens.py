"""Parser golden fixtures (roadmap item 12): transitions, montage headings,
dual dialogue, parentheticals, unusual headings, dialogue grouping and
source-span fidelity.
"""

from __future__ import annotations

from previs.agents.workers import ScreenplayParserWorker


def _parse(text: str):
    return ScreenplayParserWorker().parse(text)


def test_transitions_are_recorded_not_scenes():
    scenes = _parse(
        "INT. LAB - DAY\n"
        "Ada calibrates the plasma coil.\n"
        "CUT TO:\n"
        "EXT. ROOF - DAY\n"
        "Ada watches the storm roll in.\n"
        "SMASH CUT:\n"
        "INT. CONTROL ROOM - NIGHT\n"
        "Ada hits the alarm.\n"
        "FADE OUT.\n"
    )
    assert [s.scene_id for s in scenes] == ["SC_001", "SC_002", "SC_003"]
    assert scenes[0].directives.get("TRANSITION") == "CUT TO:"
    assert scenes[1].directives.get("TRANSITION") == "SMASH CUT:"
    assert scenes[2].directives.get("TRANSITION") == "FADE OUT."
    # No shot may consist solely of a transition line.
    for scene in scenes:
        for shot in scene.shots:
            assert "CUT TO" not in shot.dialogue_text


def test_montage_heading_and_end_marker():
    scenes = _parse(
        "INT. WORKSHOP - DAY\n"
        "Ada assembles the engine.\n"
        "BEGIN MONTAGE\n"
        "Sparks fly as the engine turns over.\n"
        "Ada grins at the gauges.\n"
        "END MONTAGE\n"
        "INT. ROAD - DAY\n"
        "The car pulls away.\n"
    )
    headings = [s.heading for s in scenes]
    assert any("MONTAGE" in h for h in headings)
    assert not any(h.strip().upper() == "END MONTAGE" for h in headings)
    assert len(scenes) == 3


def test_dual_dialogue_marker_and_separator():
    scenes = _parse(
        "INT. COCKPIT - NIGHT\n"
        "Mara and Jonah strap in as the engines roar.\n"
        "MARA ^\n"
        "Pull up—pull up!\n"
        "JONAH ^\n"
        "^^ \n"
        "I can't, the yoke is stuck!\n"
    )
    assert len(scenes) == 1
    shot = scenes[0].shots[0]
    assert {"MARA", "JONAH"} <= set(shot.speakers)
    assert "Pull up" in shot.dialogue_text
    assert "yoke is stuck" in shot.dialogue_text
    assert "^^" not in shot.dialogue_text
    assert all("^" not in s for s in shot.speakers)


def test_parenthetical_preserved_in_dialogue():
    scenes = _parse(
        "INT. VAULT - NIGHT\n"
        "Mara crouches by the safe.\n"
        "MARA\n"
        "(whispering)\n"
        "Almost there.\n"
    )
    shot = scenes[0].shots[0]
    assert "(whispering)" in shot.dialogue_text
    assert "Almost there" in shot.dialogue_text


def test_unusual_headings():
    scenes = _parse(
        "I/E. SUBWAY CAR - DAWN\n"
        "Riders sway as the train lurches.\n"
        "INT./EXT. AIRPORT TERMINAL - GOLDEN HOUR\n"
        "Ada runs for the gate.\n"
        "EXT. ROOFTOP — NIGHT\n"
        "Ada watches the city.\n"
    )
    assert len(scenes) == 3
    assert scenes[0].heading.startswith("I/E.")
    assert scenes[1].heading.startswith("INT./EXT.")
    assert "ROOFTOP" in scenes[2].heading


def test_dialogue_grouped_with_preceding_action_shot():
    scenes = _parse(
        "INT. LAB - DAY\n"
        "Ada calibrates the plasma coil.\n"
        "ADA\n"
        "Steady... steady...\n"
        "\n"
        "The coil flares blue and hums.\n"
    )
    shots = scenes[0].shots
    assert len(shots) >= 2
    assert "Steady" in shots[0].dialogue_text
    assert "flares blue" in shots[1].action_text
    assert "Steady" not in shots[1].action_text


def test_source_spans_point_at_raw_lines():
    text = (
        "INT. LAB - DAY\n"  # line 1
        "Ada calibrates the plasma coil.\n"  # line 2
        "ADA\n"  # line 3
        "Steady now.\n"  # line 4
    )
    scenes = _parse(text)
    scene = scenes[0]
    assert scene.source_start_line == 1
    assert scene.source_end_line == 4
    shot = scene.shots[0]
    assert shot.source_start_line == 2
    assert shot.source_end_line == 4
    assert "ADA" in shot.speakers
