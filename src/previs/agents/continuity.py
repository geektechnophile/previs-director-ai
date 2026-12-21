from pydantic import BaseModel, Field
from typing import Any

from previs.agents.state import AgentRunState
from previs.flow_adapters.registry import resolve_persistence_adapter


class ContinuityAuditReport(BaseModel):
    run_id: str
    total_scenes: int = 0
    unlocked_scenes: list[str] = Field(default_factory=list)
    rejected_frames_count: int = 0
    healthy: bool = True


async def inspect_agent_continuity(run_id: str) -> ContinuityAuditReport:
    store = resolve_persistence_adapter()
    raw = await store.get_record(namespace="agent_runs", record_id=run_id)
    if not isinstance(raw, dict):
        return ContinuityAuditReport(run_id=run_id, healthy=False)
    state = AgentRunState.model_validate(raw)
    unlocked = list(state.unlocked_continuity_scenes or [])
    return ContinuityAuditReport(
        run_id=run_id,
        total_scenes=max(state.scenes_count, len(unlocked)),
        unlocked_scenes=unlocked,
        rejected_frames_count=len(state.rejected_frames or []),
        healthy=len(unlocked) == 0 and len(state.rejected_frames or []) == 0,
    )


# ---------------------------------------------------------------------------
# Continuity ledger: heuristic per-entity state tracking across scenes.
#
# Rule-based tracker (not semantic understanding): extracts condition,
# wardrobe, carrying and damage cues from action text plus heading metadata
# (time of day, weather), tracks last-known value per entity, and reports
# changes with scene/shot provenance for human audit.
# ---------------------------------------------------------------------------

import re as _re

_CONDITION_CUES = (
    "bandaged", "bleeding", "injured", "limping", "unconscious",
    "drenched", "soaked", "exhausted", "shivering", "burned", "wounded",
)
_WARDROBE_RE = _re.compile(r"\b(?:wearing|dressed in|clad in)\s+([^.,;:.]+)", _re.IGNORECASE)
_CARRYING_RE = _re.compile(r"\b(?:holding|carrying|clutching|gripping|brandishing)\s+([^.,;:.]+)", _re.IGNORECASE)
_DIALOGUE_SPEAKER_RE = _re.compile(r"^([A-Z][A-Z0-9 _'-]{0,34}?)(?:\s*\([^)]*\))?:", _re.MULTILINE)
_DAMAGE_RE = _re.compile(r"\b(cracked|broken|shattered|torn|dented|crushed)\b\s*([a-z][a-z ]{0,24})?", _re.IGNORECASE)
_TIME_OF_DAY = ("DAWN", "MORNING", "MIDDAY", "AFTERNOON", "DUSK", "GOLDEN HOUR", "NIGHT", "DAY", "LATER", "CONTINUOUS")
_WEATHER = ("RAIN", "STORM", "SNOW", "FOG", "WIND", "HEAT", "HAIL")


def _trim_phrase(text: str, max_words: int = 7) -> str:
    words = [w for w in _re.sub(r"\s+", " ", text).strip().split(" ") if w]
    return " ".join(words[:max_words]).strip(" .,")


def _sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _re.split(r"(?<=[.!?])\s+", text or "") if p.strip()]
    return parts or ([text.strip()] if text and text.strip() else [])


def _heading_facts(heading: str) -> dict[str, str]:
    upper = (heading or "").upper()
    facts: dict[str, str] = {}
    for tod in _TIME_OF_DAY:
        if tod in upper:
            facts["time_of_day"] = tod.lower()
            break
    for wx in _WEATHER:
        if wx in upper:
            facts["weather"] = wx.lower()
            break
    return facts


def _cues_from_sentence(sentence: str) -> dict[str, str]:
    cues: dict[str, str] = {}
    lower = sentence.lower()
    for cue in _CONDITION_CUES:
        if cue in lower:
            cues["condition"] = cue
            break
    m = _WARDROBE_RE.search(sentence)
    if m:
        cues["wardrobe"] = _trim_phrase(m.group(1))
    m = _CARRYING_RE.search(sentence)
    if m:
        cues["carrying"] = _trim_phrase(m.group(1))
    m = _DAMAGE_RE.search(sentence)
    if m:
        obj = _trim_phrase(m.group(2) or "")
        cues["damage"] = f"{m.group(1).lower()} {obj}".strip()
    return cues


def build_continuity_ledger(
    scenes: list[dict[str, Any]],
    asset_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build the ledger from scene documents (store dicts or parser output).

    ``asset_names`` maps referenced asset IDs to display names so prose
    mentions can be associated with asset entities.
    """

    asset_names = asset_names or {}

    # Pre-pass: every speaker named anywhere (shot speakers + dialogue
    # prefixes) is a candidate character entity for prose matching.
    global_speakers: set[str] = set()
    for _scene in scenes:
        for _shot in _scene.get("planned_shots") or _scene.get("shots") or []:
            for _spk in _shot.get("speakers") or []:
                if str(_spk).strip():
                    global_speakers.add(str(_spk).strip().upper())
            for _m in _DIALOGUE_SPEAKER_RE.finditer(str(_shot.get("dialogue_text") or "")):
                global_speakers.add(_m.group(1).strip().upper())

    entities: dict[str, dict[str, Any]] = {}
    changes: list[dict[str, Any]] = []
    headings: dict[str, dict[str, str]] = {}

    def ensure(key: str, label: str, kind: str, scene_id: str) -> dict[str, Any]:
        ent = entities.get(key)
        if ent is None:
            ent = {
                "key": key,
                "label": label,
                "kind": kind,
                "first_scene_id": scene_id,
                "last_scene_id": scene_id,
                "appearances": [],
                "state": {},
            }
            entities[key] = ent
        ent["last_scene_id"] = scene_id
        return ent

    for scene in scenes:
        scene_id = str(scene.get("scene_id") or "SC_001")
        heading = str(scene.get("heading") or "")
        facts = _heading_facts(heading)
        if facts:
            headings[scene_id] = facts
        for shot in scene.get("planned_shots") or scene.get("shots") or []:
            shot_id = str(shot.get("shot_id") or "")
            action = str(shot.get("action_text") or shot.get("compiled_prompt") or "")
            speakers = [str(s).strip() for s in (shot.get("speakers") or []) if str(s).strip()]
            asset_ids = [str(a) for a in (shot.get("referenced_asset_ids") or []) if str(a).strip()]

            shot_entities: dict[str, tuple[str, str]] = {}
            for spk in speakers:
                shot_entities[f"char:{spk.upper()}"] = (spk.title(), "character")
            for aid in asset_ids:
                shot_entities[f"asset:{aid}"] = (asset_names.get(aid, aid), "asset")

            known_names = set(global_speakers)
            known_names.update(s.upper() for s in speakers)
            for name in known_names:
                if _re.search(rf"\b{_re.escape(name)}\b", action.upper()):
                    shot_entities.setdefault(f"char:{name}", (name.title(), "character"))
            # Prose-only mentions: capitalized name in a cue-bearing sentence
            # (e.g. "Mara wearing a jacket.") registers a character entity.
            for _sentence in _sentences(action):
                if not _cues_from_sentence(_sentence):
                    continue
                for _cand in _re.findall(r"\b([A-Z][a-z]{1,30})\b", _sentence):
                    if _cand.lower() in {"the", "a", "an", "gold", "black", "white", "his", "her", "their"}:
                        continue
                    shot_entities.setdefault(f"char:{_cand.upper()}", (_cand, "character"))

            for key, (label, kind) in shot_entities.items():
                ensure(key, label, kind, scene_id)

            for sentence in _sentences(action):
                cues = _cues_from_sentence(sentence)
                if not cues:
                    continue
                upper_sentence = sentence.upper()
                targets: list[str] = []
                for key, (label, kind) in shot_entities.items():
                    probe = label.upper() if kind == "character" else (asset_names.get(key.split(":", 1)[1], "") or key.split(":", 1)[1]).upper()
                    if probe and probe in upper_sentence:
                        targets.append(key)
                if not targets and speakers:
                    targets = [f"char:{speakers[0].upper()}"]
                for key in targets:
                    ent = entities[key]
                    ent["appearances"].append({"scene_id": scene_id, "shot_id": shot_id, "cues": dict(cues)})
                    for dim, value in cues.items():
                        previous = ent["state"].get(dim)
                        if previous != value:
                            if previous is not None:
                                changes.append(
                                    {
                                        "entity": key,
                                        "label": ent["label"],
                                        "dimension": dim,
                                        "from": previous,
                                        "to": value,
                                        "scene_id": scene_id,
                                        "shot_id": shot_id,
                                    }
                                )
                            ent["state"][dim] = value

    return {"entities": entities, "changes": changes, "scene_facts": headings}


def continuity_context_for_entities(ledger: dict[str, Any], entity_keys: list[str]) -> str:
    """Prompt-ready continuity context for the given entity keys (may be '')."""

    entities = (ledger or {}).get("entities") or {}
    parts: list[str] = []
    for key in entity_keys:
        ent = entities.get(key)
        if not ent or not ent.get("state"):
            continue
        rendered = "; ".join(f"{dim}: {val}" for dim, val in sorted(ent["state"].items()))
        parts.append(f"{ent.get('label', key)} [{rendered}]")
    if not parts:
        return ""
    return "Continuity: " + "; ".join(parts) + "."
