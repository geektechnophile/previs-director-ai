from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from previs.domain.models.asset import UniversalAsset
from previs.domain.models.evidence import EvidenceSource, TrackedProperty


class ReferenceResearchAgent:
    """Attaches verifiable reference sources, tracks property support, and flags source conflicts."""

    def attach_source(
        self,
        asset: UniversalAsset,
        uri: str,
        source_type: str = "datasheet",
        authority: str = "external_reference",
        license: str = "unknown",
        notes: str = "",
        supported_properties: dict[str, Any] | None = None,
    ) -> EvidenceSource:
        src_id = f"src_{asset.identity.asset_id}_{len(asset.evidence)+1:02d}"
        src = EvidenceSource(
            source_id=src_id,
            source_type=source_type,  # type: ignore[arg-type]
            uri=uri,
            captured_at=datetime.now(timezone.utc).isoformat(),
            authority=authority,
            license=license,
            notes=notes,
            supports_property_ids=list((supported_properties or {}).keys()),
        )
        asset.evidence.append(src)

        for prop_name, value in (supported_properties or {}).items():
            existing = [p for p in asset.properties if p.name == prop_name]
            if existing and any(p.value != value for p in existing):
                asset.identity.unknown_parameters.append(
                    f"Conflict on '{prop_name}': existing={[p.value for p in existing]} vs {src_id}={value}"
                )
            asset.properties.append(
                TrackedProperty(
                    property_id=f"prop_{asset.identity.asset_id}_{prop_name}_{len(asset.properties)+1}",
                    name=prop_name,
                    value=value,
                    provenance="sourced",
                    confidence=0.85,
                    method="reference_source_ingest",
                    evidence_refs=[src_id],
                )
            )
        return src

    def flag_missing_references(self, asset: UniversalAsset) -> list[str]:
        gaps: list[str] = []
        non_script_refs = [e for e in asset.evidence if e.source_type != "screenplay"]
        if not non_script_refs:
            msg = "No external physical photo/scan/blueprint ingested; dimensions and materials remain unverified estimates."
            if msg not in asset.identity.unknown_parameters:
                asset.identity.unknown_parameters.append(msg)
            gaps.append(msg)
        return gaps

    def flag_unknowns(self, asset: UniversalAsset) -> list[str]:
        return self.flag_missing_references(asset)
