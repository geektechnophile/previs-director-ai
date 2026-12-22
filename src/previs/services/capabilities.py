from __future__ import annotations

import importlib.util
import json
import operator
import os
import re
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


def _can_import(name: str) -> bool:
    """True only if the module actually imports (native deps present).

    CadQuery's OCP wheel needs system GL libraries; find_spec alone
    would claim STEP support that then fails at import time.
    """
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _ffmpeg_available() -> bool:
    if shutil.which(os.getenv("PREVIS_FFMPEG", "ffmpeg")):
        return True
    return _has_module("imageio_ffmpeg")


def probe_comfyui_object_info(timeout_s: float = 2.0) -> dict[str, Any]:
    """Live ComfyUI introspection: object_info node classes + checkpoint list.

    Uses the same candidate URLs as the image adapter so the report reflects
    what the adapter would actually reach. When no server answers, returns
    reachable=False with the attempted candidates (honest offline state).
    """
    import json
    import urllib.error
    import urllib.request

    from previs.model_adapters.registry import _comfyui_candidates

    try:
        from previs.config.settings import get_settings

        configured = get_settings().comfyui_url
    except Exception:
        configured = os.getenv("PREVIS_COMFYUI_URL", "")

    candidates = _comfyui_candidates(configured)
    for url in candidates:
        try:
            with urllib.request.urlopen(f"{url}/object_info", timeout=timeout_s) as resp:
                data = json.load(resp)
            if not isinstance(data, dict) or not data:
                continue
            checkpoints: list[str] = []
            loader = data.get("CheckpointLoaderSimple") or {}
            try:
                checkpoints = list(((loader.get("input") or {}).get("required") or {}).get("ckpt_name", [[]])[0] or [])
            except Exception:
                checkpoints = []
            return {
                "reachable": True,
                "base_url": url,
                "node_class_count": len(data),
                "checkpoints": checkpoints,
                "has": {
                    "CheckpointLoaderSimple": "CheckpointLoaderSimple" in data,
                    "KSampler": "KSampler" in data,
                    "IPAdapter": any("IPAdapter" in k for k in data),
                },
            }
        except Exception:
            continue
    return {"reachable": False, "candidates": candidates, "node_class_count": 0, "checkpoints": [], "has": {}}


_comfyui_probe_cache: dict[str, Any] = {"at": 0.0, "result": False}


def _comfyui_reachable(ttl_s: float = 15.0) -> bool:
    """Cached ComfyUI reachability for the capability status claim.

    Reuses probe_comfyui_object_info (same candidate URLs the adapter
    tries). The TTL keeps the frequently-polled metrics/report endpoints
    snappy while still reflecting a server that is actually answering —
    env-var configuration alone (compose always sets COMFYUI_URL, even
    with the gpu profile off) must not claim "implemented".
    """

    import time

    now = time.monotonic()
    if now - float(_comfyui_probe_cache.get("at", 0.0)) < ttl_s:
        return bool(_comfyui_probe_cache.get("result"))
    try:
        result = bool(probe_comfyui_object_info(timeout_s=1.0).get("reachable"))
    except Exception:
        result = False
    _comfyui_probe_cache["at"] = now
    _comfyui_probe_cache["result"] = result
    return result


def build_capability_report(probe_live: bool = False) -> dict[str, Any]:
    """Report what is actually available in this process/environment.

    This is the single source used by health endpoints, the Studio badge and
    ``scripts/verify_claims.py``. A capability is only ``implemented`` when the
    default prototype path can execute it without an unconfigured external
    service. External-service integrations are ``adapter_required`` or
    ``partial`` and must say so.

    With ``probe_live=True`` (used by the /capabilities endpoint) the report
    carries a ``live`` block with a real ComfyUI ``object_info`` probe so the
    payload reflects current runtime state, not just configuration.
    """

    has_trimesh = _has_module("trimesh")
    has_cadquery = _can_import("cadquery")
    has_ffmpeg = _ffmpeg_available()
    from previs.config.settings import settings as _settings

    image3d_url = bool(os.getenv("PREVIS_IMAGE3D_URL") or getattr(_settings, "image3d_url", ""))
    comfyui_configured = bool(os.getenv("COMFYUI_URL") or os.getenv("PREVIS_IMAGE_BACKEND"))
    comfyui_reachable = _comfyui_reachable() if comfyui_configured else False
    llm_configured = bool(os.getenv("OLLAMA_URL"))
    vlm_enabled_flag = bool(getattr(_settings, "vlm_enabled", False))
    _search_provider = (getattr(_settings, "evidence_search_provider", "") or "").strip().lower()
    _searxng_url = os.getenv("EVIDENCE_SEARXNG_URL") or getattr(_settings, "evidence_searxng_url", "")
    evidence_bundled = _search_provider == "searxng" and bool(_searxng_url)
    kafka_configured = bool(
        os.getenv("KAFKA_BOOTSTRAP_SERVERS") or getattr(_settings, "kafka_bootstrap_servers", "")
    )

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
            "implemented" if llm_configured else "partial",
            "heuristic+ollama_llm",
            (
                (
                    "LLM extraction runs in the default profile (bundled Ollama); deterministic heuristics merge and validate its output"
                    if llm_configured
                    else "LLM extraction is optional (set OLLAMA_URL); heuristic mode alone is intentionally conservative"
                ),
            ),
            ("tests/test_screenplay_and_assets.py", "tests/test_phase_b_capabilities.py"),
        ),
        Capability(
            "evidence_resolution",
            "Reference evidence ingestion and conflict resolution",
            "implemented" if evidence_bundled else "partial",
            "upload_or_url_fetch+weighted_resolver",
            (
                (
                    "Self-hosted SearXNG search (bundled) finds candidates only; sources are human-reviewed before attach"
                    if evidence_bundled
                    else "Optional search providers (duckduckgo/searxng) find candidates only; sources are human-reviewed before attach"
                ),
                "No other search provider is bundled; sources are human-reviewed before attach",
            ),
            ("tests/test_evidence_conflicts.py", "tests/test_phase_b_capabilities.py"),
        ),
        Capability(
            "camera_planning",
            "Camera angle and continuity planning",
            "implemented",
            "rule_based_shot_planner+set_layout_solver",
            (
                "2D top-down set-layout solver places cameras from location dimensions (or labelled default plans), enforcing one camera side per scene (180-degree rule)",
                "No occlusion raycasting against props; subject is placed at room centre (assumptions recorded per scene layout)",
            ),
            ("tests/test_camera_and_gates.py", "tests/test_phase_c_camera_solver.py"),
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
            "implemented" if comfyui_reachable else "adapter_required",
            "comfyui_http",
            (
                (
                    "ComfyUI server answering (bundled gpu docker-compose profile, or COMFYUI_URL operator instance with compatible workflows/models)"
                    if comfyui_reachable
                    else (
                        "COMFYUI_URL is set but no ComfyUI server answered: start it (`docker compose --profile gpu up`) and add a checkpoint to the comfyui_models volume — until then Phase 2 stops with backend_unavailable (or use the Placeholder backend)"
                        if comfyui_configured
                        else "Requires a reachable ComfyUI service and compatible workflows/models (bundled in the gpu docker-compose profile, or set COMFYUI_URL)"
                    )
                ),
                "Cross-frame continuity uses previous-frame img2img chaining, scene-stable seeds and descriptive appearance locks; identity is not embedding-locked (no IP-Adapter in the default workflow)",
            ),
            ("tests/test_api_contracts.py", "tests/test_comfyui_phase2_e2e.py", "tests/test_phase_d_capabilities.py"),
        ),
        Capability(
            "visual_critic",
            "Frame visual criticism",
            "implemented" if vlm_enabled_flag else "partial",
            "pillow_checks+ollama_vlm",
            (
                (
                    "Semantic VLM criticism runs in the default profile (bundled Ollama VLM); Pillow technical checks always run and both must pass"
                    if vlm_enabled_flag
                    else "Semantic VLM criticism requires an enabled Ollama VLM profile (VLM_ENABLED=true)"
                ),
            ),
            ("tests/test_camera_and_gates.py", "tests/test_phase_b_capabilities.py"),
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
            "implemented" if (image3d_url or _triposr_available()) else "adapter_required",
            "image3d_http / image3d_local_triposr",
            (
                (
                    "Reconstruction runs via the bundled local TripoSR runtime (.[image3d] extra + TripoSR package) or the configured HTTP service; single-view results are approximate and scaled to asset extents"
                    if (image3d_url or _triposr_available())
                    else "Reconstruction requires the local TripoSR runtime (.[image3d] extra + TripoSR package) or an external TripoSR-class HTTP service (PREVIS_IMAGE3D_URL)"
                ),
                "Falls back to labelled proxy_box when reconstruction is unavailable",
            ),
            ("tests/test_image3d_adapter.py", "tests/test_geometry_physics_export.py", "tests/test_phase_d_capabilities.py"),
        ),
        Capability(
            "cad_step",
            "Parametric CAD STEP generation",
            "implemented" if has_cadquery else "partial",
            "cadquery_or_json_spec",
            (
                (
                    "Parametric STEP exported via CadQuery (OCP) in the default profile"
                    if has_cadquery
                    else "Without CadQuery only a JSON parametric spec is produced; install the default dependencies to enable STEP export"
                ),
            ),
            ("tests/test_geometry_physics_export.py", "tests/test_phase_a_capabilities.py"),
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
            "Rigging skeletons with skin weights (biological assets)",
            "implemented",
            "procedural_skeleton_skinning",
            (
                "Skin weights are generated onto available meshes (inverse-distance-to-bone-segments falloff); assets without a mesh artefact stay skeleton-only and are labelled as such",
                "Static/non-biological assets are explicitly not_rigged",
            ),
            ("tests/test_rigging_materials.py", "tests/test_phase_a_capabilities.py"),
        ),
        Capability(
            "static_physics_checks",
            "Static mass/centre-of-mass/stability checks",
            "implemented",
            "trimesh_static_checks",
            (
                "Static checks only (mass/CoM/tip-over/ground contact) by design — no dynamic solver is claimed",
                "Densities resolve from sourced properties or the bundled sourced material table; unmatched materials fall back to clearly labelled category estimates",
            ),
            ("tests/test_geometry_physics_export.py", "tests/test_phase_a_capabilities.py"),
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
            "implemented" if (kafka_configured and _can_import("kafka")) else "adapter_required",
            "kafka_outbox_relay",
            (
                (
                    "Outbox relay publishes to the configured broker (bundled Redpanda in docker-compose); "
                    "SQLite outbox remains the canonical source of truth"
                    if (kafka_configured and _can_import("kafka"))
                    else "SQLite outbox is canonical; relay requires KAFKA_BOOTSTRAP_SERVERS + kafka-python (bundled Redpanda in docker-compose, or set KAFKA_BOOTSTRAP_SERVERS to your broker)"
                ),
            ),
            ("tests/test_full_claim_adapters.py", "tests/test_phase_d_capabilities.py"),
        ),
    ]
    report: dict[str, Any] = {
        "profile": "local-prototype",
        "capabilities": [c.as_dict() for c in capabilities],
        "counts": {
            status: sum(1 for c in capabilities if c.status == status)
            for status in ("implemented", "partial", "adapter_required", "not_implemented")
        },
    }
    if probe_live:
        try:
            report["live"] = {"comfyui_object_info": probe_comfyui_object_info()}
        except Exception as exc:  # probing must never break the endpoint
            report["live"] = {"comfyui_object_info": {"reachable": False, "error": str(exc)}}
    return report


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


METRIC_OPERATORS = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "==": operator.eq,
}


def parse_evaluation_metrics(evaluation_text: str) -> dict[str, Any]:
    """Extract the machine-readable metrics block from docs/evaluation.md.

    The block lives between ``<!-- metrics:start -->`` and
    ``<!-- metrics:end -->`` markers as a fenced JSON object mapping
    metric name -> {threshold, measured, operator, cases, test}.
    Raises ValueError when the block is missing or malformed so the
    claims gate fails loudly instead of silently skipping metrics.
    """

    start = evaluation_text.find("<!-- metrics:start -->")
    end = evaluation_text.find("<!-- metrics:end -->")
    if start < 0 or end < 0 or end <= start:
        raise ValueError("metrics block markers not found in evaluation.md")
    match = re.search(r"```json\s*(\{.*?\})\s*```", evaluation_text[start:end], re.DOTALL)
    if not match:
        raise ValueError("metrics JSON block not found between markers")
    data = json.loads(match.group(1))
    if not isinstance(data, dict) or not data:
        raise ValueError("metrics block must be a non-empty JSON object")
    return data


def check_evaluation_metrics(metrics: dict[str, Any], base: Path) -> list[str]:
    """Validate published thresholds: structure, test refs, and no regression
    (measured must satisfy threshold under the metric's operator)."""

    issues: list[str] = []
    for name in sorted(metrics):
        spec = metrics[name]
        if not isinstance(spec, dict):
            issues.append(f"evaluation metric {name!r} must be an object")
            continue
        missing = [k for k in ("threshold", "measured", "test") if k not in spec]
        if missing:
            issues.append(f"evaluation metric {name!r} missing fields: {missing}")
            continue
        op_name = str(spec.get("operator", ">="))
        op = METRIC_OPERATORS.get(op_name)
        if op is None:
            issues.append(f"evaluation metric {name!r} has unsupported operator {op_name!r}")
            continue
        if not (base / str(spec["test"])).exists():
            issues.append(f"evaluation metric {name!r} test ref missing: {spec['test']}")
        try:
            satisfied = op(float(spec["measured"]), float(spec["threshold"]))
        except (TypeError, ValueError):
            issues.append(f"evaluation metric {name!r} threshold/measured must be numeric")
            continue
        if not satisfied:
            issues.append(
                f"evaluation metric {name!r} regressed: measured {spec['measured']} "
                f"does not satisfy {op_name} threshold {spec['threshold']}"
            )
    return issues


def verify_claims(root: str | Path | None = None) -> dict[str, Any]:
    """Check documentation against the capability registry."""

    base = Path(root) if root is not None else Path.cwd()
    issues: list[str] = []
    report = build_capability_report()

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

    # Published evaluation metrics: thresholds are regression budgets. The
    # measured values are recomputed by tests/test_evaluation_metrics.py;
    # here we enforce that the block exists, references real tests, and
    # that no published measured value sits below its threshold.
    evaluation = base / "docs" / "evaluation.md"
    metrics: dict[str, Any] = {}
    if not evaluation.exists():
        issues.append("docs/evaluation.md is missing")
    else:
        try:
            metrics = parse_evaluation_metrics(evaluation.read_text(encoding="utf-8", errors="ignore"))
        except Exception as exc:
            issues.append(f"docs/evaluation.md metrics block invalid: {exc}")
        else:
            issues.extend(check_evaluation_metrics(metrics, base))

    return {
        "ok": not issues,
        "issues": issues,
        "capabilities": report,
        "metrics": {"count": len(metrics), "names": sorted(metrics)},
    }


def _triposr_available() -> bool:
    """True when the local TripoSR runtime imports cleanly (never raises).

    Phase D2: reconstruction is bundled with the ``.[image3d]`` extra plus
    the TripoSR package; probing is a real import test like CadQuery's, so
    a pip-only install without torch correctly reports unavailable.
    """

    return _can_import("triposr") and _can_import("torch")
