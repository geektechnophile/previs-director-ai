from __future__ import annotations

import importlib.util
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

CapabilityStatus = Literal[
    "implemented",
    "partial",
    "adapter_required",
    "not_implemented",
]


@dataclass(frozen=True)
class Capability:
    capability_id: str
    label: str
    status: CapabilityStatus
    adapter: str
    limitations: tuple[str, ...] = ()
    test_refs: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.capability_id,
            "label": self.label,
            "status": self.status,
            "adapter": self.adapter,
            "limitations": list(self.limitations),
            "test_refs": list(self.test_refs),
        }


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _ffmpeg_available() -> bool:
    if shutil.which(os.getenv("PREVIS_FFMPEG", "ffmpeg")):
        return True
    return _has_module("imageio_ffmpeg")


def build_capability_report() -> dict[str, Any]:
    """Report what is actually available in this process/environment.

    This is the single source used by health endpoints, the Studio badge and
    ``scripts/verify_claims.py``. A capability is only ``implemented`` when the
    default prototype path can execute it without an unconfigured external
    service. External-service integrations are ``adapter_required`` or
    ``partial`` and must say so.
    """

    has_trimesh = _has_module("trimesh")
    has_cadquery = _has_module("cadquery")
    has_ffmpeg = _ffmpeg_available()
    from previs.config.settings import settings as _settings

    image3d_url = bool(os.getenv("PREVIS_IMAGE3D_URL") or getattr(_settings, "image3d_url", ""))
    comfyui_configured = bool(os.getenv("COMFYUI_URL") or os.getenv("PREVIS_IMAGE_BACKEND"))

    capabilities: list[Capability] = [
        Capability(
            "screenplay_parsing",
            "Structured Fountain screenplay parsing",
            "implemented",
            "canonical_parser+screenplay_parser_worker",
            ("Deterministic grouping rules; unusual proprietary formats may need review",),
            ("tests/test_screenplay_and_assets.py",),
        ),
        Capability(
            "asset_extraction",
            "Asset extraction and entity resolution",
            "partial",
            "heuristic+optional_ollama_llm",
            ("LLM extraction is optional; heuristic mode is intentionally conservative",),
            ("tests/test_screenplay_and_assets.py",),
        ),
        Capability(
            "evidence_resolution",
            "Reference evidence ingestion and conflict resolution",
            "partial",
            "upload_or_url_fetch+weighted_resolver",
            (
                "Optional DuckDuckGo search provider (EVIDENCE_SEARCH_PROVIDER=duckduckgo) finds candidates only",
                "No other search provider is bundled; sources are human-reviewed before attach",
            ),
            ("tests/test_evidence_conflicts.py",),
        ),
        Capability(
            "camera_planning",
            "Camera angle and continuity planning",
            "partial",
            "rule_based_shot_planner",
            ("No physical set-layout solver; axis/framing rules operate on structured shot intent",),
            ("tests/test_camera_and_gates.py",),
        ),
        Capability(
            "image_generation_placeholder",
            "Explicit placeholder storyboard/master frames",
            "implemented",
            "local_placeholder",
            ("Demo/profile output only; placeholders cannot be approved as real renders",),
            ("tests/test_end_to_end_prototype.py",),
        ),
        Capability(
            "image_generation_comfyui",
            "ComfyUI image generation",
            "adapter_required" if not comfyui_configured else "partial",
            "comfyui_http",
            ("Requires a reachable ComfyUI service and compatible workflows/models",),
            ("tests/test_api_contracts.py",),
        ),
        Capability(
            "visual_critic",
            "Frame visual criticism",
            "partial",
            "pillow_checks+optional_ollama_vlm",
            ("Semantic VLM criticism requires an enabled Ollama VLM profile",),
            ("tests/test_camera_and_gates.py",),
        ),
        Capability(
            "proxy_geometry",
            "Proxy bounding-volume geometry",
            "implemented" if has_trimesh else "partial",
            "trimesh_box",
            ("A box proxy is not object reconstruction",),
            ("tests/test_geometry_physics_export.py",),
        ),
        Capability(
            "image_to_3d",
            "Reconstructed image-to-3D geometry",
            "partial" if image3d_url else "adapter_required",
            "image3d_http",
            (
                "No reconstruction model is bundled; configure PREVIS_IMAGE3D_URL",
                "Falls back to labelled proxy_box when the service is unavailable",
            ),
            ("tests/test_image3d_adapter.py", "tests/test_geometry_physics_export.py"),
        ),
        Capability(
            "cad_step",
            "Parametric CAD STEP generation",
            "partial" if has_cadquery else "partial",
            "cadquery_or_json_spec",
            ("Without CadQuery only a JSON parametric spec is produced",),
            ("tests/test_geometry_physics_export.py",),
        ),
        Capability(
            "pbr_materials",
            "Material/PBR definitions and procedural maps",
            "implemented",
            "procedural_pbr_maps",
            ("Maps are procedural (synthesised from declared parameters), not scanned textures",),
            ("tests/test_rigging_materials.py", "tests/test_camera_and_gates.py"),
        ),
        Capability(
            "rigging",
            "Rigging skeletons (biological assets)",
            "partial",
            "procedural_skeleton",
            (
                "Skeleton-only rigs; skin weights are not generated (proxy meshes are unskinned)",
                "Static/non-biological assets are explicitly not_rigged",
            ),
            ("tests/test_rigging_materials.py",),
        ),
        Capability(
            "static_physics_checks",
            "Static mass/centre-of-mass/stability checks",
            "partial",
            "trimesh_static_checks",
            (
                "Static checks only (mass/CoM/tip-over/ground contact), not a dynamic solver",
                "Density is a category estimate unless a sourced density property is attached",
            ),
            ("tests/test_geometry_physics_export.py",),
        ),
        Capability(
            "animatic_mp4",
            "Playable MP4 animatic export",
            "implemented" if has_ffmpeg else "partial",
            "ffmpeg_or_imageio_ffmpeg",
            (
                "Requires ffmpeg or the optional imageio-ffmpeg extra",
                "Optional scratch-audio track is silent placeholder audio, not dialogue",
            ),
            ("tests/test_geometry_physics_export.py",),
        ),
        Capability(
            "export_bundle",
            "Checksummed export bundle",
            "implemented",
            "zip_manifest_exporter",
            ("Contains only artefacts present for the selected profile",),
            ("tests/test_geometry_physics_export.py",),
        ),
        Capability(
            "sqlite_persistence",
            "SQLite run persistence, jobs and outbox",
            "implemented",
            "sqlite",
            ("Prototype profile; Postgres is not the default canonical store",),
            ("tests/test_persistence_and_planner.py",),
        ),
        Capability(
            "kafka_event_streaming",
            "Kafka event streaming via outbox relay",
            "adapter_required",
            "kafka_outbox_relay",
            (
                "SQLite outbox is canonical; relay requires KAFKA_BOOTSTRAP_SERVERS + kafka-python (or injected producer)",
            ),
            ("tests/test_full_claim_adapters.py",),
        ),
    ]
    return {
        "profile": "local-prototype",
        "capabilities": [c.as_dict() for c in capabilities],
        "counts": {
            status: sum(1 for c in capabilities if c.status == status)
            for status in ("implemented", "partial", "adapter_required", "not_implemented")
        },
    }


# Claims that must never be advertised unless the corresponding capability is
# implemented in the default profile. The verifier checks both README text and
# the capability matrix.
PHANTOM_CLAIM_PHRASES = (
    "LangGraph",
    "pgvector",
    "768-dim",
    "director_orchestrator.py",
    "continuity_registry.py",
    "script_breakdown.py",
    "spatial_kinematics.py",
    "frame_compiler.py",
    "visual_renderer.py",
    "qc_audit.py",
    "lock_interceptor.py",
    "src/previs/exporters/",
    "22,050 Hz",
    "CMX3600",
    "complete autonomous multi-agent",
)


def verify_claims(root: str | Path | None = None) -> dict[str, Any]:
    """Check documentation against the capability registry."""

    base = Path(root) if root is not None else Path.cwd()
    issues: list[str] = []
    report = build_capability_report()
    by_id = {c["id"]: c for c in report["capabilities"]}

    readme = base / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8", errors="ignore")
        for phrase in PHANTOM_CLAIM_PHRASES:
            if phrase.lower() in text.lower():
                issues.append(f"README advertises unverified/phantom claim phrase: {phrase}")
    else:
        issues.append("README.md is missing")

    matrix = base / "docs" / "capability-matrix.md"
    if not matrix.exists():
        issues.append("docs/capability-matrix.md is missing")
    else:
        matrix_text = matrix.read_text(encoding="utf-8", errors="ignore")
        for cap in report["capabilities"]:
            if cap["id"] not in matrix_text:
                issues.append(f"capability matrix does not mention {cap['id']}")
            if cap["status"] == "implemented":
                for ref in cap.get("test_refs") or []:
                    if not (base / ref).exists():
                        issues.append(f"{cap['id']} is implemented but test ref is missing: {ref}")
            if cap["status"] == "not_implemented" and f"{cap['id']} | implemented" in matrix_text.lower():
                issues.append(f"{cap['id']} is marked implemented in matrix but registry says not_implemented")

    # Every implemented capability in the matrix must at least have a test ref.
    for cap in report["capabilities"]:
        if cap["status"] == "implemented" and not cap.get("test_refs"):
            issues.append(f"{cap['id']} implemented without test_refs")

    return {"ok": not issues, "issues": issues, "capabilities": report}
