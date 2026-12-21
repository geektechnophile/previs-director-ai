import pytest

from previs.services.artifact_store import (
    atomic_write_bytes,
    atomic_write_text,
    resolve_contained_path,
    sha256_file,
    validate_safe_id,
)


def test_validate_safe_id_accepts_plain_ids():
    assert validate_safe_id("run_001", "run_id") == "run_001"
    assert validate_safe_id("ENT_003", "asset_id") == "ENT_003"
    assert validate_safe_id("my-run.v2", "run_id") == "my-run.v2"


@pytest.mark.parametrize("bad", ["", "  ", "../escape", "a/b", "a\\b", "..", ".hidden", "a b"])
def test_validate_safe_id_rejects_unsafe_ids(bad):
    with pytest.raises(ValueError):
        validate_safe_id(bad, "run_id")


def test_resolve_contained_path_stays_inside_store(tmp_path):
    path = resolve_contained_path("run_1", "geometry", "asset.glb")
    assert path.name == "asset.glb"
    assert str(path).startswith(str(tmp_path))


def test_resolve_contained_path_rejects_escape():
    with pytest.raises(ValueError):
        resolve_contained_path("run_1", "..", "..", "etc", "passwd")


def test_atomic_writes_return_sha256(tmp_path):
    text_path = tmp_path / "nested" / "note.txt"
    checksum = atomic_write_text(text_path, "hello previs")
    assert text_path.read_text(encoding="utf-8") == "hello previs"
    assert checksum == sha256_file(text_path)

    binary_path = tmp_path / "blob.bin"
    raw = b"\x00\x01\x02\x03"
    assert atomic_write_bytes(binary_path, raw) == sha256_file(binary_path)
    assert binary_path.read_bytes() == raw
    # No temp-file residue after successful writes
    assert list(binary_path.parent.glob(".*tmp*")) == []
