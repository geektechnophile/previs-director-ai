import re

from pydantic import BaseModel, Field

from previs.config.settings import settings

SLUGLINE_WITH_TOD_RE = re.compile(
    r"^(INT\.|EXT\.|INT\./EXT\.|EXT\./INT\.|I/E\.)\s+(.+)\s+-\s+(NIGHT|DAY|DAWN|DUSK|MORNING|EVENING|CONTINUOUS|LATER|MOMENTS LATER|SUNSET|SUNRISE)$"
)
SLUGLINE_NO_TOD_RE = re.compile(r"^(INT\.|EXT\.|INT\./EXT\.|EXT\./INT\.|I/E\.)\s+(.+)$")
CHARACTER_CUE_RE = re.compile(r"^([A-Z][A-Z0-9 _'-]{1,32})(?:\s*\([^)]+\))?$")
DIRECTIVE_TAG_RE = re.compile(r"^\[([A-Z_]+):\s*(.+)\]$")

STOPWORDS = {
    "the", "and", "with", "from", "into", "onto", "over", "under", "across",
    "toward", "towards", "through", "beneath", "behind", "beside", "along",
    "while", "when", "that", "this", "their", "her", "his", "its", "for",
    "off", "out", "down", "above", "below", "near", "against", "level",
    "frame", "left", "right", "center", "third", "background", "midground",
    "foreground", "camera", "lens", "prime", "angle", "height", "depth",
    "field", "focus", "shot", "profile", "perspective", "light", "shadow",
    "shadows", "highlights", "sketch", "graphite", "monochrome", "grayscale",
    "hand-drawn", "pencil", "ink", "add", "modern", "not",
}


class ParsedDialogueTurn(BaseModel):
    char_id: str
    speaker_name: str
    parenthetical: str = ""
    exact_text: str


class SpecifiedCaptureInputs(BaseModel):
    """Explicitly stated technical/camera parameters extracted from screenplay (source='specified')."""
    aspect_ratio: str | None = None
    lens_mm: int | None = None
    lens_type: str | None = None
    camera_height: str | None = None
    camera_angle: str | None = None
    aperture: str | None = None
    shutter_exposure: str | None = None
    focus_target: str | None = None
    support_or_rig: str | None = None
    camera_or_sensor_format: str | None = None
    frame_rate: str | None = None


class ParsedScreenplayScene(BaseModel):
    env_id: str
    location_heading: str
    main_location: str = ""
    sub_location: str = ""
    time_of_day: str
    weather_conditions: list[str] = Field(default_factory=list)
    detected_props: list[str] = Field(default_factory=list)
    is_stylized_or_fantastical: bool = False
    active_char_ids: list[str] = Field(default_factory=list)
    action_beats: list[str] = Field(default_factory=list)
    visual_directives: dict[str, str] = Field(default_factory=dict)
    specified_capture: SpecifiedCaptureInputs = Field(default_factory=SpecifiedCaptureInputs)
    dialogue_turns: list[ParsedDialogueTurn] = Field(default_factory=list)

    @property
    def primary_speaker_char_id(self) -> str | None:
        return self.dialogue_turns[0].char_id if self.dialogue_turns else None

    @property
    def verbatim_lines(self) -> list[str]:
        return [t.exact_text for t in self.dialogue_turns]

    @property
    def combined_synopsis(self) -> str:
        directive_prefix = " ".join(
            f"[{k}: {v}]" for k, v in self.visual_directives.items()
        ).strip()
        beats = " ".join(self.action_beats).strip()
        parts = [f"{self.location_heading} ({self.time_of_day})."]
        if directive_prefix:
            parts.append(directive_prefix)
        if beats:
            parts.append(beats)
        return " ".join(parts).strip()


def _slug_to_env_id(location: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9]+", "_", location.upper()).strip("_")
    return f"ENV_{cleaned or 'UNKNOWN_SET'}"


def _name_to_char_id(name: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")
    return f"CHAR_{cleaned}"


def _split_compound_location(raw_loc: str) -> tuple[str, str]:
    """Splits 'SUB-LOCATION - MAIN LOCATION' into (sub_location, main_location)."""
    parts = [p.strip() for p in raw_loc.split(" - ") if p.strip()]
    if len(parts) >= 2:
        return parts[0], " - ".join(parts[1:])
    return "", raw_loc.strip()


def extract_dynamic_props(
    text: str,
    exclude_names: set[str] | None = None,
    max_items: int = 12,
) -> list[str]:
    """Dynamically extracts tangible noun/prop phrases from scene prose, freeform prompts, and directives."""
    excluded = {n.lower() for n in (exclude_names or set())}
    excluded.update(STOPWORDS)
    excluded.update(w.lower() for w in settings.weather_lexicon)

    # Remove negative/exclusion clauses ("do not add ...") so excluded items are not treated as scene props
    cleaned = re.sub(r"(?:do not|don't|without|exclude|avoid)\s+[^.;,\n]+", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\[([A-Z_]+):", " ", cleaned).replace("]", " ")
    cleaned = re.sub(r"\b(?:INT\.|EXT\.|INT\./EXT\.|EXT\./INT\.|I/E\.)[^\n]+", " ", cleaned)

    candidates: list[str] = []

    def _push_phrase(raw_phrase: str) -> None:
        phrase = raw_phrase.strip(" ,.;:!?\"'").lower()
        words = [w for w in phrase.split() if w not in excluded and len(w) > 2]
        if words:
            normalized = " ".join(words[-2:]) if len(words) > 2 else " ".join(words)
            if normalized not in candidates and normalized not in excluded:
                candidates.append(normalized)

    # Pass 1: Prepositional / determiner noun phrases ("the vintage sedan", "with twin rectangular headlights")
    for match in re.finditer(
        r"\b(?:a|an|the|her|his|their|its|with|beside|beneath|across|inside|from|of)\s+([a-z0-9'-]+(?:\s+[a-z0-9'-]+){0,3})",
        cleaned,
        re.IGNORECASE,
    ):
        _push_phrase(match.group(1))
        if len(candidates) >= max_items:
            return candidates

    # Pass 2: Comma-delimited descriptive noun phrases ("vintage boxy sedan with twin rectangular headlights")
    for chunk in re.split(r"[,;\n]+", cleaned):
        head = re.split(r"\b(?:with|above|below|under|beside|on|in)\b", chunk, maxsplit=1, flags=re.IGNORECASE)[0]
        _push_phrase(head)
        if len(candidates) >= max_items:
            break

    return candidates


def _extract_specified_capture(directives: dict[str, str], full_text: str) -> SpecifiedCaptureInputs:
    cam_blob = f"{directives.get('CAMERA', '')} {directives.get('CAPTURE', '')} {directives.get('FRAMING', '')}".strip()
    search_space = f"{cam_blob}\n{full_text}"

    lens_match = re.search(r"\b(\d{2,3})\s*mm\b", cam_blob, re.IGNORECASE)
    lens_type_match = re.search(
        r"\b(anamorphic(?:\s+prime)?|spherical(?:\s+prime)?|wide-angle|telephoto|zoom|macro|fisheye)\b",
        cam_blob,
        re.IGNORECASE,
    )
    height_match = re.search(r"Height:\s*([^|\]]+)", cam_blob, re.IGNORECASE)
    angle_match = re.search(r"Angle:\s*([^|\]]+)", cam_blob, re.IGNORECASE)
    aperture_match = re.search(r"\b(f/\d+(?:\.\d+)?)\b", cam_blob, re.IGNORECASE)
    shutter_match = re.search(r"\b(\d{2,3}-degree\s+shutter|1/\d+s)\b", search_space, re.IGNORECASE)

    rig_pattern = "|".join(re.escape(r) for r in settings.camera_rig_lexicon)
    rig_match = re.search(rf"\b({rig_pattern})\b", search_space, re.IGNORECASE) if rig_pattern else None

    sensor_pattern = "|".join(re.escape(s) for s in settings.sensor_format_lexicon)
    sensor_match = re.search(rf"\b({sensor_pattern})\b", search_space, re.IGNORECASE) if sensor_pattern else None

    fps_match = re.search(r"\b(\d{2,3}\s*fps)\b", search_space, re.IGNORECASE)
    focus_match = re.search(r"keeping\s+([^|\],]+?)\s+(?:sharp|crisp|in focus)", cam_blob, re.IGNORECASE)

    return SpecifiedCaptureInputs(
        aspect_ratio=directives.get("ASPECT_RATIO"),
        lens_mm=int(lens_match.group(1)) if lens_match else None,
        lens_type=lens_type_match.group(1) if lens_type_match else None,
        camera_height=height_match.group(1).strip() if height_match else None,
        camera_angle=angle_match.group(1).strip() if angle_match else None,
        aperture=aperture_match.group(1) if aperture_match else None,
        shutter_exposure=shutter_match.group(1) if shutter_match else None,
        focus_target=focus_match.group(1).strip() if focus_match else None,
        support_or_rig=rig_match.group(1) if rig_match else None,
        camera_or_sensor_format=sensor_match.group(1) if sensor_match else None,
        frame_rate=fps_match.group(1) if fps_match else None,
    )


def parse_screenplay_scene(
    script_text: str,
    default_env_id: str = "ENV_STAGE_01",
    default_char_ids: list[str] | None = None,
) -> ParsedScreenplayScene:
    """Deterministically parses Fountain screenplay text, separating visual directives, capture specs, and dialogue."""
    lines = [line.strip() for line in script_text.strip().splitlines()]
    env_id = default_env_id
    location_heading = "UNSPECIFIED LOCATION"
    main_location = ""
    sub_location = ""
    time_of_day = "NIGHT"

    char_ids: list[str] = list(default_char_ids or [])
    speaker_names: set[str] = set()
    action_beats: list[str] = []
    visual_directives: dict[str, str] = {}
    dialogue_turns: list[ParsedDialogueTurn] = []

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line:
            i += 1
            continue

        slug_match = SLUGLINE_WITH_TOD_RE.match(line) or SLUGLINE_NO_TOD_RE.match(line)
        if slug_match:
            groups = slug_match.groups()
            prefix = groups[0]
            loc = groups[1]
            tod = groups[2] if len(groups) > 2 else None
            location_heading = f"{prefix} {loc.strip()}"
            time_of_day = (tod or "NIGHT").strip()
            sub_location, main_location = _split_compound_location(loc)
            env_id = _slug_to_env_id(main_location)
            i += 1
            continue

        tag_match = DIRECTIVE_TAG_RE.match(line)
        if tag_match:
            key, val = tag_match.groups()
            visual_directives[key.strip()] = val.strip()
            i += 1
            continue

        cue_match = CHARACTER_CUE_RE.match(line)
        if cue_match and not line.endswith(".") and (i + 1 < len(lines) and lines[i + 1]):
            speaker_name = cue_match.group(1).strip()
            speaker_names.add(speaker_name)
            cid = _name_to_char_id(speaker_name)
            if cid not in char_ids:
                char_ids.append(cid)

            i += 1
            parenthetical = ""
            spoken_parts: list[str] = []
            while i < len(lines) and lines[i]:
                part = lines[i]
                if part.startswith("(") and part.endswith(")"):
                    parenthetical = part.strip("()")
                else:
                    spoken_parts.append(part)
                i += 1

            if spoken_parts:
                dialogue_turns.append(
                    ParsedDialogueTurn(
                        char_id=cid,
                        speaker_name=speaker_name,
                        parenthetical=parenthetical,
                        exact_text=" ".join(spoken_parts),
                    )
                )
            continue

        for cap_word in re.findall(r"\b([A-Z]{3,24})\b", line):
            if cap_word not in {"INT", "EXT", "NIGHT", "DAY", "DAWN", "DUSK", "POV", "OTS", "SFX", "VFX"}:
                cid = _name_to_char_id(cap_word)
                speaker_names.add(cap_word)
                if cid not in char_ids:
                    char_ids.append(cid)

        action_beats.append(line)
        i += 1

    lower_all = script_text.lower()
    weather_found = [w for w in settings.weather_lexicon if re.search(rf"\b{re.escape(w)}\b", lower_all)]
    is_stylized = any(s in lower_all for s in settings.surreal_lexicon)
    specified_capture = _extract_specified_capture(visual_directives, script_text)

    prop_source_text = "\n".join(
        [
            visual_directives.get("FOREGROUND", ""),
            visual_directives.get("MIDGROUND", ""),
            visual_directives.get("BACKGROUND", ""),
            *action_beats,
        ]
    )
    props_found = extract_dynamic_props(prop_source_text, exclude_names=speaker_names)

    return ParsedScreenplayScene(
        env_id=env_id,
        location_heading=location_heading,
        main_location=main_location,
        sub_location=sub_location,
        time_of_day=time_of_day,
        weather_conditions=weather_found,
        detected_props=props_found,
        is_stylized_or_fantastical=is_stylized,
        active_char_ids=char_ids,
        action_beats=action_beats,
        visual_directives=visual_directives,
        specified_capture=specified_capture,
        dialogue_turns=dialogue_turns,
    )