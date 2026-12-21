from __future__ import annotations

from datetime import datetime, timezone
from previs.domain.models.asset import UniversalAsset
from previs.domain.models.evidence import ValidationReport


def run_all_validation_gates(asset: UniversalAsset) -> list[ValidationReport]:
    now = datetime.now(timezone.utc).isoformat()
    reports: list[ValidationReport] = []

    # 1. Evidence gate: every measured/sourced property must cite at least one evidence_ref
    unbacked = [
        p.property_id
        for p in asset.properties
        if p.provenance in ("measured", "sourced") and not p.evidence_refs
    ]
    reports.append(
        ValidationReport(
            gate="evidence",
            metric="unbacked_measured_or_sourced_properties",
            value=float(len(unbacked)),
            threshold=0.0,
            passed=len(unbacked) == 0,
            method="property_evidence_ref_audit",
            defects=[f"Unbacked properties: {unbacked}"] if unbacked else [],
            validated_at=now,
        )
    )

    # 2. Dimensional gate: at least one declared dimension (distinguishes estimated vs measured)
    dim_count = len(asset.geometry.dimensions)
    has_only_estimates = dim_count > 0 and all(
        (isinstance(v, dict) and v.get("provenance") == "estimated")
        for v in asset.geometry.dimensions.values()
    )
    dim_defects = []
    if dim_count == 0:
        dim_defects.append("No dimensional specification recorded")
    elif has_only_estimates:
        dim_defects.append("Dimensions present as unverified estimates only")
    reports.append(
        ValidationReport(
            gate="dimensional",
            metric="declared_dimension_count",
            value=float(dim_count),
            threshold=1.0,
            passed=dim_count >= 1,
            method="dimension_schema_check",
            defects=dim_defects,
            validated_at=now,
        )
    )

    # 3. Multi-view / 2D render gate: must have a non-placeholder image artefact
    has_real_img = any(a.kind == "image" and not a.is_placeholder for a in asset.artefacts)
    reports.append(
        ValidationReport(
            gate="multi_view",
            metric="non_placeholder_image_present",
            value=has_real_img,
            threshold=True,
            passed=has_real_img,
            method="artefact_provenance_check",
            defects=[] if has_real_img else ["No non-placeholder 2D image rendered yet"],
            validated_at=now,
        )
    )

    # 4. Geometry gate: honest 3D mesh check
    has_mesh = bool(asset.geometry.mesh_uri)
    reports.append(
        ValidationReport(
            gate="geometry",
            metric="mesh_artefact_present",
            value=has_mesh,
            threshold=True,
            passed=has_mesh,
            method="mesh_uri_presence_check",
            defects=[] if has_mesh else ["No 3D mesh generated yet; PNG is 2D only"],
            validated_at=now,
        )
    )

    # 5. Physics simulation gate: honest simulation status check
    sim_ok = asset.simulation.status == "completed"
    reports.append(
        ValidationReport(
            gate="physics",
            metric="simulation_status",
            value=asset.simulation.status,
            threshold="completed",
            passed=sim_ok,
            method="simulation_status_check",
            defects=[] if sim_ok else [f"Simulation status is '{asset.simulation.status}'"],
            validated_at=now,
        )
    )

    asset.validation_reports = reports
    return reports
