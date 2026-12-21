"""Filesystem artifact storage for per-run outputs.

All run-scoped files (asset bibles, checkpoints, audit logs, geometry, CAD
exports, rendered frames) live under :data:`BASE_DATA_DIR`::

    $PREVIS_DATA_DIR/<run_id>/asset_bible.json
    $PREVIS_DATA_DIR/<run_id>/geometry/<asset_id>_rev<n>.glb
    ...

``BASE_DATA_DIR`` comes from ``PREVIS_DATA_DIR``, falling back to
``LOCAL_DATA_DIR``, then ``.previs_state`` in the working directory.
Every path handed out by :func:`resolve_contained_path` is verified to stay
inside ``BASE_DATA_DIR`` so a hostile run/asset id cannot escape the store.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path

BASE_DATA_DIR: Path = Path(
    os.environ.get("PREVIS_DATA_DIR") or os.environ.get("LOCAL_DATA_DIR") or ".previs_state"
).expanduser()

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def validate_safe_id(value: str, field_name: str = "id") -> str:
    """Reject ids that could escape the artifact store (slashes, ``..``, ...)."""
    if (
        not isinstance(value, str)
        or not value.strip()
        or ".." in value
        or not _SAFE_ID_RE.match(value)
    ):
        raise ValueError(
            f"Invalid {field_name}: {value!r}. "
            "Expected a non-empty id using only letters, digits, '.', '_' and '-'."
        )
    return value


def resolve_contained_path(run_id: str, *parts: str | Path) -> Path:
    """Return ``BASE_DATA_DIR/<run_id>/<parts...>`` guaranteed to stay inside the store."""
    validate_safe_id(run_id, "run_id")
    base = BASE_DATA_DIR.resolve()
    candidate = base.joinpath(run_id, *[str(part) for part in parts]).resolve()
    if not candidate.is_relative_to(base):
        raise ValueError(f"Path escapes BASE_DATA_DIR: {candidate}")
    return candidate


def atomic_write_bytes(path: Path, data: bytes) -> str:
    """Write ``data`` to ``path`` atomically; return its sha256 hex digest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex}")
    try:
        with tmp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return hashlib.sha256(data).hexdigest()


def atomic_write_text(path: Path, text: str) -> str:
    """Write ``text`` (utf-8) to ``path`` atomically; return its sha256 hex digest."""
    return atomic_write_bytes(path, text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


__all__ = [
    "BASE_DATA_DIR",
    "atomic_write_bytes",
    "atomic_write_text",
    "resolve_contained_path",
    "sha256_file",
    "validate_safe_id",
]
