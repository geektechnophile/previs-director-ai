from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from previs.domain.models.asset import UniversalAsset
from previs.domain.models.evidence import ValidationReport

GateStage = Literal["draft", "render", "approval", "frame", "export"]

_STRICT_DIM_PROVENANCE = {"measured", "source_verified", "sourced"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _waiver_for(asset: UniversalAsset, gate: str, waivers: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    for waiver in waivers or []:
        if not isinstance(waiver, dict):
            continue
        if waiver.get("gate") == gate and waiver.get("asset_id") in (None, asset.identity.asset_id):
            return waiver
    # Bible-level waivers are consulted by callers that pass them explicitly;
    # asset-local domain_spec waivers are also honoured.
    local = asset.domain_spec.get("waivers") if isinstance(asset.domain_spec, dict) else None
    if isinstance(local, list):
        for waiver in local:
            if isinstance(waiver, dict) and waiver.get("gate") == gate:
                return waiver
    return None


def _report(
    asset: UniversalAsset,
    gate: str,
    stage: GateStage,
    *,
    metric: str,
    value: Any,
    threshold: Any,
    passed: bool,
    method: str,
    defects: list[str] | None = None,
    recommendations: list[str] | None = None,
    waivers: list[dict[str, Any]] | None = None,
) -> ValidationReport:
    waiver = None if passed else _waiver_for(asset, gate, waivers)
    return ValidationReport(
        gate=gate,  # type: ignore[arg-type]
        metric=metric,
        value=value,
        threshold=threshold,
        passed=passed,
        method=method,
        defects=defects or [],
        recommendations=recommendations or [],
        stage=stage,
        waived=waiver is not None,
        waiver_reason=str(waiver.get("reason")) if waiver else None,
        validated_at=_now(),
    )


def _dimension_entries(asset: UniversalAsset) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for key, value in (asset.geometry.dimensions or {}).items():
        if isinstance(value, dict):
            out[str(key)] = value
        elif isinstance(value, (int, float)):
            out[str(key)] = {"value": float(value), "provenance": "estimated"}
    return out


def _artefact_file(asset: UniversalAsset, artefact: Any, run_id: str | None) -> Path | None:
    metadata = getattr(artefact, "generation_metadata", {}) or {}
    for candidate in (metadata.get("out_path"), metadata.get("path"), artefact.uri):
        if not candidate:
            continue
        text = str(candidate)
        p = Path(text)
        if p.is_file():
            return p
        if run_id:
            from previs.services.artifact_store import resolve_contained_path

            for subdir in ("assets", "frames", ""):
                try:
                    parts = [run_id] + ([subdir] if subdir else []) + [p.name]
                    resolved = resolve_contained_path(*parts)
                    if resolved.is_file():
                        return resolved
                except Exception:
                    continue
    return None


def _latest_real_image(asset: UniversalAsset, run_id: str | None) -> tuple[Any | None, Path | None]:
    images = [a for a in asset.artefacts if a.kind == "image" and not a.is_placeholder]
    if not images:
        return None, None
    latest = images[-1]
    return latest, _artefact_file(asset, latest, run_id)


class GateEngine:
    """One stage-aware governance engine.

    Draft extraction is allowed to contain estimates and unknowns. Approval
    is stricter: estimates, placeholders, missing meshes and unexecuted physics
    checks do not pass unless explicitly waived with a reason.
    """

    def evaluate(
        self,
        asset: UniversalAsset,
        stage: GateStage = "approval",
        *,
        run_id: str | None = None,
        waivers: list[dict[str, Any]] | None = None,
        replace: bool = True,
    ) -> list[ValidationReport]:
        reports: list[ValidationReport] = []
        evidence_ids = {e.source_id for e in asset.evidence}
        unbacked = [
            p.property_id
            for p in asset.properties
            if p.provenance in ("measured", "sourced") and (
                not p.evidence_refs or any(ref not in evidence_ids for ref in p.evidence_refs)
            )
        ]
        reports.append(
            _report(
                asset,
                "evidence",
                stage,
                metric="backed_measured_or_sourced_properties",
                value=len(unbacked) == 0 and bool(asset.evidence),
                threshold=True,
                passed=not unbacked and bool(asset.evidence),
                method="gate_engine:evidence_ref_audit",
                defects=(
                    [f"Unbacked or dangling evidence refs: {unbacked}"]
                    if unbacked
                    else ([] if asset.evidence else ["No evidence sources attached"])
                ),
                waivers=waivers,
            )
        )

        dims = _dimension_entries(asset)
        strict_dims = [k for k, v in dims.items() if v.get("provenance") in _STRICT_DIM_PROVENANCE]
        if stage == "draft":
            dim_passed = bool(dims) or bool(asset.identity.unknown_parameters)
            dim_defects: list[str] = []
            if not dims:
                dim_defects.append("No dimensions recorded yet; explicit unknowns are recorded for draft review")
            elif not strict_dims:
                dim_defects.append("Dimensions are estimates only at draft stage")
            reports.append(
                _report(
                    asset,
                    "dimensional",
                    stage,
                    metric="draft_dimension_or_explicit_unknown",
                    value=len(dims),
                    threshold=1,
                    passed=dim_passed,
                    method="gate_engine:draft_dimension_schema",
                    defects=dim_defects,
                    recommendations=["Replace estimates with sourced/measured dimensions before approval"]
                    if dim_defects
                    else [],
                    waivers=waivers,
                )
            )
        else:
            reports.append(
                _report(
                    asset,
                    "dimensional",
                    stage,
                    metric="sourced_or_measured_dimension_count",
                    value=len(strict_dims),
                    threshold=1,
                    passed=len(strict_dims) >= 1,
                    method="gate_engine:strict_dimension_provenance",
                    defects=[]
                    if strict_dims
                    else ["No measured/source-verified dimension; estimates alone cannot approve an asset"],
                    waivers=waivers,
                )
            )

        if stage in {"render", "approval", "export"}:
            image, image_file = _latest_real_image(asset, run_id)
            multi_passed = image is not None and image_file is not None and bool(image.checksum_sha256)
            reports.append(
                _report(
                    asset,
                    "multi_view",
                    stage,
                    metric="non_placeholder_image_file_present",
                    value=multi_passed,
                    threshold=True,
                    passed=multi_passed,
                    method="gate_engine:rendered_image_artefact_check",
                    defects=[]
                    if multi_passed
                    else ["No verified non-placeholder rendered image artefact on disk"],
                    waivers=waivers,
                )
            )

        if stage in {"approval", "export"}:
            mesh_uri = asset.geometry.mesh_uri
            mesh_file = Path(mesh_uri) if mesh_uri else None
            mesh_exists = bool(mesh_file and mesh_file.is_file())
            topo = asset.geometry.topology_report.get("last_geometry_run") if isinstance(asset.geometry.topology_report, dict) else None
            topo_ok = bool(isinstance(topo, dict) and topo.get("executed") and topo.get("topology"))
            geo_passed = mesh_exists and topo_ok
            geo_defects: list[str] = []
            if not mesh_exists:
                geo_defects.append("No mesh artefact file exists on disk")
            elif not topo_ok:
                geo_defects.append("Mesh exists but no successful topology report is recorded")
            if asset.geometry.mode == "proxy_box":
                geo_defects.append("Geometry is a labelled proxy box, not a reconstruction")
            reports.append(
                _report(
                    asset,
                    "geometry",
                    stage,
                    metric="loadable_mesh_with_topology_report",
                    value=geo_passed,
                    threshold=True,
                    passed=geo_passed,
                    method="gate_engine:mesh_file_and_topology_check",
                    defects=geo_defects,
                    recommendations=["Run geometry generation and topology validation before approval"]
                    if not geo_passed
                    else [],
                    waivers=waivers,
                )
            )

            usable_materials = [
                m
                for m in asset.materials
                if str(m.physical_material).strip().lower() not in {"", "unknown", "unspecified_matte", "unspecified"}
            ]
            mat_defects: list[str] = []
            if not usable_materials:
                mat_defects.append("No specific physical material definition attached")
            elif not any(m.maps for m in usable_materials):
                mat_defects.append("Material spec has no generated PBR maps")
            reports.append(
                _report(
                    asset,
                    "material",
                    stage,
                    metric="specific_material_count",
                    value=len(usable_materials),
                    threshold=1,
                    passed=bool(usable_materials),
                    method="gate_engine:material_definition_check",
                    defects=mat_defects,
                    recommendations=["Attach a sourced/simulated material definition; map generation is optional for spec approval"]
                    if not usable_materials
                    else [],
                    waivers=waivers,
                )
            )

            domain_eval: dict[str, Any] = {}
            specialist_results = asset.domain_spec.get("specialist_results") if isinstance(asset.domain_spec, dict) else None
            if isinstance(specialist_results, dict):
                domain_eval = specialist_results.get("domain_evaluator") or {}
            domain_defects = list(domain_eval.get("defects") or []) if isinstance(domain_eval, dict) else []
            blocking_domain_defects = [
                d
                for d in domain_defects
                if "not verified" not in str(d).lower() and "not_defined" not in str(d).lower()
            ]
            if asset.domain_spec.get("specialist_results") is None and asset.domain_spec.get("active_branches") is None:
                blocking_domain_defects.append("No domain specialist evaluation recorded")
            reports.append(
                _report(
                    asset,
                    "domain",
                    stage,
                    metric="blocking_domain_defects",
                    value=len(blocking_domain_defects),
                    threshold=0,
                    passed=not blocking_domain_defects,
                    method="gate_engine:domain_specialist_check",
                    defects=blocking_domain_defects,
                    recommendations=domain_defects if domain_defects and not blocking_domain_defects else [],
                    waivers=waivers,
                )
            )

            sim = asset.simulation
            params = sim.parameters or {}
            phys_passed = (
                sim.status == "completed"
                and sim.mass_kg is not None
                and sim.density_kg_m3 is not None
                and bool(sim.solver)
                and "static_stability_ratio" in params
                and params.get("stable_standing") is True
            )
            phys_defects: list[str] = []
            if sim.status != "completed":
                phys_defects.append(f"Static physics checks not completed (status={sim.status})")
            elif params.get("stable_standing") is not True:
                phys_defects.append("Static stability check did not pass")
            if sim.density_kg_m3 is not None and params.get("density_source") == "category_estimate":
                phys_defects.append("Density is a category estimate, not a sourced material density")
                # An estimated density is a documented limitation at approval
                # only when a waiver exists; otherwise the stricter approval
                # policy below treats it as a defect on the report but does
                # not change passed unless stability also failed.
                if phys_passed and not _waiver_for(asset, "physics", waivers):
                    phys_passed = False
            reports.append(
                _report(
                    asset,
                    "physics",
                    stage,
                    metric="static_physics_checks_passed",
                    value=phys_passed if stage == "approval" else sim.status,
                    threshold=True,
                    passed=phys_passed,
                    method="gate_engine:static_physics_result_check",
                    defects=phys_defects,
                    recommendations=["Run geometry + static physics checks with a sourced density"],
                    waivers=waivers,
                )
            )

        if stage == "export":
            image, image_file = _latest_real_image(asset, run_id)
            mesh_file = Path(asset.geometry.mesh_uri) if asset.geometry.mesh_uri else None
            export_passed = bool(image and image_file and image.checksum_sha256)
            if mesh_file:
                export_passed = export_passed and mesh_file.is_file()
            reports.append(
                _report(
                    asset,
                    "export",
                    stage,
                    metric="exportable_artefact_checksums",
                    value=export_passed,
                    threshold=True,
                    passed=export_passed,
                    method="gate_engine:export_artefact_check",
                    defects=[] if export_passed else ["Required export artefacts or checksums are missing"],
                    waivers=waivers,
                )
            )

        if replace:
            kept = [r for r in asset.validation_reports if getattr(r, "stage", "approval") != stage]
            asset.validation_reports = kept + reports
        else:
            asset.validation_reports = list(asset.validation_reports) + reports
        return reports


gate_engine = GateEngine()


def run_all_validation_gates(
    asset: UniversalAsset,
    stage: GateStage = "approval",
    *,
    run_id: str | None = None,
    waivers: list[dict[str, Any]] | None = None,
) -> list[ValidationReport]:
    """Compatibility wrapper around :class:`GateEngine`."""

    return gate_engine.evaluate(asset, stage=stage, run_id=run_id, waivers=waivers)


def evaluate_asset_gates(
    asset: UniversalAsset,
    stage: GateStage = "approval",
    *,
    run_id: str | None = None,
    waivers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    reports = gate_engine.evaluate(asset, stage=stage, run_id=run_id, waivers=waivers)
    return {
        "asset_id": asset.identity.asset_id,
        "stage": stage,
        "passed": all(r.passed or r.waived for r in reports),
        "reports": [r.model_dump(mode="json") for r in reports],
    }
