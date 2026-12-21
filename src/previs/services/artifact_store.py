from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

from previs.config.runtime_paths import get_runtime_paths

_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")


def get_base_data_dir() -> Path:
    """Return the currently configured data root (resolved dynamically)."""

    return get_runtime_paths().root


# Backwards-compatible constant for older imports. New code should call
# get_base_data_dir() so tests that change LOCAL_DATA_DIR/PREVIS_DATA_DIR take
# effect without reimporting modules.
BASE_DATA_DIR = get_base_data_dir()


def validate_safe_id(value: str, label: str = "id") -> str:
    if not value or not _SAFE_ID_RE.match(value):
        raise ValueError(f"Invalid {label}: {value!r}")
    return value


def resolve_contained_path(*parts: str) -> Path:
    base = get_base_data_dir()
    for part in parts:
        validate_safe_id(part, "path segment")
    target = base.joinpath(*parts).resolve()
    if base not in target.parents and target != base:
        raise ValueError(f"Path traversal blocked: {target}")
    return target


def run_artifact_dir(run_id: str, *parts: str) -> Path:
    return resolve_contained_path(run_id, *parts)


def atomic_write_bytes(target: Path, data: bytes) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp_")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return hashlib.sha256(data).hexdigest()


def atomic_write_text(target: Path, text: str) -> str:
    return atomic_write_bytes(target, text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
