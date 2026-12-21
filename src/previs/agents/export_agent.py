from __future__ import annotations

from datetime import UTC, datetime

from previs.domain.models.asset import UniversalAsset
from previs.services.artifact_store import (
    atomic_write_text,
    resolve_contained_path,
    validate_safe_id,
)


class ExportAgent:
    """Writes validated, checksummed export manifests for approved assets."""

    def export_manifest(self, run_id: str, asset: UniversalAsset) -> dict[str, object]:
        validate_safe_id(run_id, "run_id")
        validate_safe_id(asset.identity.asset_id, "asset_id")
        out_path = resolve_contained_path(
            run_id, "exports", f"{asset.identity.asset_id}_rev{asset.revision}_manifest.json"
        )
        checksum = atomic_write_text(out_path, asset.model_dump_json(indent=2))
        return {
            "exported": True,
            "uri": str(out_path),
            "checksum_sha256": checksum,
            "timestamp": datetime.now(UTC).isoformat(),
        }
