from previs.domain.models.asset import (
    AssetBible,
    AssetIdentity,
    UniversalAsset,
)
from previs.domain.models.evidence import TrackedProperty


def _asset(status: str = "draft") -> UniversalAsset:
    return UniversalAsset(
        identity=AssetIdentity(
            asset_id="ENT_001",
            canonical_name="Mara",
            domain="biological",
            category="entity",
        ),
        status=status,  # type: ignore[arg-type]
    )


def test_universal_asset_defaults():
    asset = _asset()
    assert asset.status == "draft"
    assert asset.revision == 1
    assert asset.geometry.dimensions == {}
    assert asset.simulation.status == "not_simulated"
    assert asset.materials == [] and asset.artefacts == []


def test_unknown_domain_and_provenance_are_normalised():
    asset = UniversalAsset(
        identity=AssetIdentity(
            asset_id="X_001",
            canonical_name="Thing",
            domain="transdimensional",
            category="misc",  # type: ignore[arg-type]
        ),
        properties=[
            TrackedProperty(
                property_id="p1",
                name="weight",
                value=3,
                provenance="guessed",  # type: ignore[arg-type]
            )
        ],
    )
    assert asset.identity.domain == "other"
    assert asset.properties[0].provenance == "unknown"


def test_asset_bible_all_approved():
    bible = AssetBible(
        run_id="run_1",
        project_id="proj_1",
        assets=[_asset("approved"), _asset("approved")],
    )
    assert bible.all_approved()
    bible.assets[0].status = "draft"
    assert not bible.all_approved()
    assert not AssetBible(run_id="r", project_id="p", assets=[]).all_approved()


def test_json_roundtrip_preserves_unknown_extra_fields():
    asset = _asset()
    payload = asset.model_dump_json()
    restored = UniversalAsset.model_validate_json(payload)
    assert restored.identity.canonical_name == "Mara"

    with_extra = UniversalAsset.model_validate(
        {**asset.model_dump(mode="json"), "future_field_from_newer_schema": 42}
    )
    assert with_extra.future_field_from_newer_schema == 42  # type: ignore[attr-defined]
