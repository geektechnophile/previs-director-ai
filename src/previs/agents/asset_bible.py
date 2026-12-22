from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from previs.agents.asset_extractor import UniversalAssetExtractor
from previs.agents.domain.specialists import enrich_assets_parallel
from previs.agents.master_sheet_templates import build_master_sheet_prompt
from previs.agents.reference_research import ReferenceResearchAgent
from previs.agents.validation.gates import run_all_validation_gates
from previs.domain.models.asset import ArtefactRecord, AssetBible, UniversalAsset
from previs.model_adapters.registry import (
    AdapterUnavailableError,
    resolve_image_adapter,
)
from previs.services.artifact_store import (
    atomic_write_text,
    resolve_contained_path,
    sha256_file,
    validate_safe_id,
)


def _bible_path(run_id: str) -> Path:
    validate_safe_id(run_id, "run_id")
    return resolve_contained_path(run_id, "asset_bible.json")


def save_bible(bible: AssetBible) -> Path:
    bible.updated_at = datetime.now(timezone.utc).isoformat()
    if bible.all_approved():
        bible.phase_status = "approved"
    p = _bible_path(bible.run_id)
    atomic_write_text(p, bible.model_dump_json(indent=2))
    return p


def load_bible(run_id: str) -> AssetBible | None:
    p = _bible_path(run_id)
    if not p.exists():
        return None
    return AssetBible.model_validate_json(p.read_text(encoding="utf-8"))


class AssetExtractorAgent:
    """Facade combining UniversalAssetExtractor + ReferenceResearch + Domain Branching."""

    def extract(self, run_id: str, project_id: str, screenplay_text: str, image_style: str = "storyboard") -> AssetBible:
        validate_safe_id(run_id, "run_id")
        extractor = UniversalAssetExtractor()
        researcher = ReferenceResearchAgent()
        assets = extractor.extract(screenplay_text=screenplay_text)
        for a in assets:
            researcher.flag_unknowns(a)
        # Specialist enrichment (geometry/materials/rigging/physics) runs
        # with bounded parallelism and contained run paths.
        enrich_assets_parallel(assets, run_id=run_id)
        for a in assets:
            # Extraction is draft stage: estimates/unknowns are allowed but
            # recorded; approval is a separate human decision.
            run_all_validation_gates(a, stage="draft", run_id=run_id)
        bible = AssetBible(
            run_id=run_id,
            project_id=project_id,
            image_style=image_style,
            phase_status="awaiting_asset_approval",
            assets=assets,
        )
        save_bible(bible)
        return bible


def _compile_asset_prompt(asset: UniversalAsset, image_style: str) -> str:
    from previs.agents.image_styles import resolve_image_style_key
    from previs.agents.workers import IMAGE_STYLE_PROMPTS

    resolved_style = resolve_image_style_key(image_style)
    style_desc = IMAGE_STYLE_PROMPTS.get(
        resolved_style,
        IMAGE_STYLE_PROMPTS.get(image_style, IMAGE_STYLE_PROMPTS["storyboard"]),
    )
    is_prop = asset.identity.category in ("prop_or_object", "prop_non_living", "prop_living")
    tag = "[ASSET_PROP] " if is_prop else ""
    tweak = f", {asset.reviewer_note}" if asset.reviewer_note else ""
    mat_list = ", ".join(m.physical_material for m in asset.materials[:3])
    mat_str = f", materials: {mat_list}" if mat_list else ""

    if asset.identity.domain == "environmental":
        framing = "wide empty architectural establishing photograph, realistic structural scale, zero people"
    elif is_prop:
        framing = "single isolated macro product photograph centered on plain matte grey surface, exact physical scale, zero people, zero hands, zero text"
    else:
        framing = "single full-body studio portrait, neutral standing pose, facing camera, plain mid-grey backdrop, accurate anatomy"

    return f"{tag}[STYLE:{image_style}] {asset.identity.canonical_name}{tweak}{mat_str}, {framing}, {style_desc}"


ANGLE_VIEW_HINTS: dict[str, str] = {
    "front": "front view, straight on, facing camera",
    "back": "back view, rear elevation",
    "left": "left side profile view",
    "right": "right side profile view",
    "top": "top-down view",
    "bottom": "bottom view from below",
    "detail": "close-up detail view",
    "q34_fl": "three-quarter front-left view",
    "q34_fr": "three-quarter front-right view",
    "q34_rl": "three-quarter rear-left view",
    "q34_rr": "three-quarter rear-right view",
    "full_body": "full-body head-to-toe view",
    "interior": "interior view",
    "aerial": "aerial view from above",
    "north": "view from the north side",
    "south": "view from the south side",
    "east": "view from the east side",
    "west": "view from the west side",
    "ground_level": "ground-level view",
    "wall_north": "north wall elevation",
    "wall_south": "south wall elevation",
    "wall_east": "east wall elevation",
    "wall_west": "west wall elevation",
    "ceiling": "ceiling view looking up",
    "floor": "floor plan view looking down",
    "layout": "top-down layout plan",
    "end_a": "view from end A",
    "end_b": "view from end B",
}


def render_master_sheet(run_id: str, asset: UniversalAsset, image_style: str, model_name: str | None = None, adapter_override: str | None = None, raise_on_unavailable: bool = False) -> UniversalAsset:
    """Render versioned per-angle master sheets for one asset.

    Each mandatory angle (see governance_schema) is rendered separately into
    ``assets/{asset_id}/{angle}_rev{n}.png`` with full generation metadata
    (seed/model/prompt/references) on the artefact record. A legacy flat
    ``{asset_id}_rev{n}.png`` sheet (the front angle) is also written for
    older consumers. Placeholder adapters produce explicitly labelled
    placeholder cards; nothing is marked as a real render unless the
    adapter performed one.
    """

    validate_safe_id(run_id, "run_id")
    validate_safe_id(asset.identity.asset_id, "asset_id")
    from previs.agents.governance_schema import get_required_angles

    desc_parts = []
    if getattr(asset, "reviewer_note", None):
        desc_parts.append(str(asset.reviewer_note))
    if getattr(asset, "materials", None):
        desc_parts.append(", ".join(str(m.physical_material) for m in asset.materials))
    base_prompt, negative_prompt = build_master_sheet_prompt(
        asset_name=asset.identity.canonical_name,
        domain=asset.identity.domain,
        category=asset.identity.category,
        description="; ".join(desc_parts),
        image_style=image_style,
    )

    adapter = None
    try:
        adapter = resolve_image_adapter(adapter_override=adapter_override)
    except AdapterUnavailableError as exc:
        if raise_on_unavailable:
            raise
        asset.status = "failed"
        asset.reviewer_note = f"Render failed: {exc}"
        run_all_validation_gates(asset, stage="render", run_id=run_id)
        asset.updated_at = datetime.now(timezone.utc).isoformat()
        return asset

    angles = get_required_angles(asset.identity.asset_id)
    any_placeholder = False
    failures: list[str] = []
    for angle in angles:
        hint = ANGLE_VIEW_HINTS.get(angle, f"{angle} view")
        prompt = f"{base_prompt} Single view only: {hint}, no other angles, no grid, no collage."
        out_dir = resolve_contained_path(run_id, "assets", asset.identity.asset_id)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{angle}_rev{asset.revision}.png"
        try:
            # Uniform adapter protocol: every ImageAdapter accepts the full
            # render_to_png signature — no inspect.signature guessing.
            meta = adapter.render_to_png(
                out_path=out_path,
                scene_id="ASSET",
                shot_id=asset.identity.asset_id,
                frame_id=f"{angle}_rev{asset.revision}",
                prompt=prompt,
                revision=asset.revision,
                model_name=model_name,
                negative_prompt=negative_prompt,
                image_style=image_style,
            )
        except Exception as exc:  # per-angle failure must not abort the sheet silently
            failures.append(f"{angle}: {exc}")
            continue
        is_ph = bool(meta.get("is_placeholder", False))
        any_placeholder = any_placeholder or is_ph
        checksum = meta.get("checksum_sha256") or sha256_file(out_path)
        generation_metadata = {
            **meta,
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "image_style": image_style,
            "asset_id": asset.identity.asset_id,
            "view_name": angle,
            "revision": asset.revision,
            "reference_image_path": None,
        }
        asset.artefacts.append(
            ArtefactRecord(
                artefact_id=f"art_{asset.identity.asset_id}_{angle}_rev{asset.revision}",
                kind="image",
                format="png",
                uri=f"/runs/{run_id}/assets/artifacts/{asset.identity.asset_id}/{out_path.name}",
                checksum_sha256=checksum,
                model_id=str(meta.get("model_id")) if meta.get("model_id") else None,
                adapter_name=str(meta.get("adapter")) if meta.get("adapter") else None,
                is_placeholder=is_ph,
                seed=meta.get("seed"),
                revision=asset.revision,
                view_name=angle,
                generation_metadata=generation_metadata,
            )
        )
        if angle == angles[0]:
            # Legacy flat sheet path for older consumers.
            flat_path = resolve_contained_path(run_id, "assets", f"{asset.identity.asset_id}_rev{asset.revision}.png")
            try:
                flat_path.parent.mkdir(parents=True, exist_ok=True)
                flat_path.write_bytes(out_path.read_bytes())
            except OSError:
                pass

    if failures and len(failures) == len(angles):
        asset.status = "failed"
        asset.reviewer_note = f"Render failed for all angles: {failures}"
    elif failures:
        asset.status = "placeholder" if any_placeholder else "generated"
        asset.reviewer_note = f"Partial master sheet; failed angles: {failures}"
    else:
        asset.status = "placeholder" if any_placeholder else "generated"
    run_all_validation_gates(asset, stage="render", run_id=run_id)
    asset.updated_at = datetime.now(timezone.utc).isoformat()
    return asset


def _asset_prompt_descriptor(asset: UniversalAsset) -> str:
    """Short, prompt-ready description of one asset (appearance/context)."""
    ident = asset.identity
    parts: list[str] = []
    desc = " ".join((ident.description or "").split())[:160]
    if desc:
        parts.append(desc)
    cat = ident.subcategory or ident.category
    if cat and cat != "generic":
        parts.append(cat)
    mats = [
        m.physical_material
        for m in (getattr(asset, "materials", None) or [])[:3]
        if getattr(m, "physical_material", "")
    ]
    if mats:
        parts.append("materials: " + ", ".join(mats))
    return "; ".join(parts)


def describe_asset_for_prompt(asset: UniversalAsset) -> str:
    desc = _asset_prompt_descriptor(asset)
    name = asset.identity.canonical_name
    return f"{name} ({desc})" if desc else name


def build_descriptive_continuity_lock(
    run_id: str,
    asset_ids: list[str],
    heading: str = "",
    bible: AssetBible | None = None,
) -> str:
    """Descriptive (not ID-based) continuity lock for diffusion prompts.

    Appending bare asset IDs (``char:ALADDIN``) gives the image model no
    appearance information, so every frame re-invents the characters and
    the location. This renders the same approved assets as text the model
    can follow — an environment lock (identical place in every frame of
    the scene) plus per-character/prop appearance locks — repeated
    verbatim for each frame so the descriptions cannot drift.
    """
    bible = bible or load_bible(run_id)
    if not bible:
        return ""
    by_id = {a.identity.asset_id: a for a in bible.assets}
    env_parts: list[str] = []
    char_parts: list[str] = []
    for aid in asset_ids or []:
        asset = by_id.get(aid)
        if asset is None:
            continue
        piece = describe_asset_for_prompt(asset)
        if asset.identity.domain == "environmental":
            env_parts.append(piece)
        else:
            char_parts.append(piece)
    out: list[str] = []
    head = " ".join((heading or "").split())
    if env_parts or head:
        env_text = "; ".join(env_parts[:2])
        env_line = (
            f"Environment lock (identical location in every frame of this scene): {head}"
            f"{' — ' + env_text if env_text else ''}."
        )
        out.append(env_line)
    if char_parts:
        out.append(
            "Character/prop continuity lock (identical appearance, costume and props "
            "in every frame): " + "; ".join(char_parts[:4]) + "."
        )
    return " ".join(out)[:1200]


def build_continuity_injection(run_id: str, shot_prompt: str) -> str:
    bible = load_bible(run_id)
    if not bible:
        return shot_prompt
    sl = shot_prompt.lower()
    matched = [
        f"{describe_asset_for_prompt(a)} [rev {a.revision}]"
        for a in bible.assets
        if a.status == "approved"
        and (a.identity.canonical_name.lower() in sl or any(al in sl for al in a.identity.aliases))
    ]
    if not matched:
        return shot_prompt
    return f"Approved immutable assets: {', '.join(matched[:4])}. Shot: {shot_prompt}"
