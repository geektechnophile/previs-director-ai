"""Persistence adapter resolution.

Agents only ever talk to the small namespace/record interface defined by
:class:`PersistenceAdapter` (``get_record`` / ``upsert_record`` /
``list_records`` / ``delete_record``); the concrete store is resolved here.

Two local backends ship in-tree so the agent loop runs without external
services:

* ``memory`` (default) -- process-local dict store.
* ``json_file`` -- one JSON file per record under
  ``$PREVIS_PERSISTENCE_DIR`` (defaults to ``<BASE_DATA_DIR>/_persistence``).

A host application with a real database (e.g. Supabase/Postgres) can inject
its own adapter via :func:`set_persistence_adapter`. Resolution is cached
per backend name; call :func:`reset_persistence_adapter` after changing
``PREVIS_PERSISTENCE_BACKEND`` (tests do this in fixtures).
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class PersistenceAdapter(Protocol):
    async def get_record(self, namespace: str, record_id: str) -> dict[str, Any] | None: ...

    async def upsert_record(
        self, namespace: str, record_id: str, data: dict[str, Any]
    ) -> dict[str, Any]: ...

    async def list_records(self, namespace: str) -> list[dict[str, Any]]: ...

    async def delete_record(self, namespace: str, record_id: str) -> bool: ...


class InMemoryPersistenceAdapter:
    """Process-local store. Records are deep-copied in and out."""

    def __init__(self) -> None:
        self._namespaces: dict[str, dict[str, dict[str, Any]]] = {}
        self._lock = asyncio.Lock()

    async def get_record(self, namespace: str, record_id: str) -> dict[str, Any] | None:
        record = self._namespaces.get(namespace, {}).get(record_id)
        return copy.deepcopy(record) if record is not None else None

    async def upsert_record(
        self, namespace: str, record_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        async with self._lock:
            stored = copy.deepcopy(data)
            self._namespaces.setdefault(namespace, {})[record_id] = stored
            return copy.deepcopy(stored)

    async def list_records(self, namespace: str) -> list[dict[str, Any]]:
        return [copy.deepcopy(r) for r in self._namespaces.get(namespace, {}).values()]

    async def delete_record(self, namespace: str, record_id: str) -> bool:
        async with self._lock:
            return self._namespaces.get(namespace, {}).pop(record_id, None) is not None


def _safe_segment(value: str) -> str:
    """Filesystem-safe directory/file stem for a namespace or record id."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-") or "record"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return f"{cleaned}-{digest}"


class JsonFilePersistenceAdapter:
    """One ``<namespace>/<record_id>.json`` file per record under a root dir."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _record_path(self, namespace: str, record_id: str) -> Path:
        candidate = (
            self.root / _safe_segment(namespace) / f"{_safe_segment(record_id)}.json"
        ).resolve()
        if not candidate.is_relative_to(self.root.resolve()):
            raise ValueError(f"Record path escapes persistence root: {candidate}")
        return candidate

    async def get_record(self, namespace: str, record_id: str) -> dict[str, Any] | None:
        path = self._record_path(namespace, record_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("Unreadable persistence record at %s", path)
            return None
        return data if isinstance(data, dict) else None

    async def upsert_record(
        self, namespace: str, record_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        from previs.services.artifact_store import atomic_write_text

        path = self._record_path(namespace, record_id)
        atomic_write_text(path, json.dumps(data))
        return copy.deepcopy(data)

    async def list_records(self, namespace: str) -> list[dict[str, Any]]:
        directory = (self.root / _safe_segment(namespace)).resolve()
        if not directory.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                logger.warning("Skipping unreadable persistence record at %s", path)
                continue
            if isinstance(data, dict):
                records.append(data)
        return records

    async def delete_record(self, namespace: str, record_id: str) -> bool:
        path = self._record_path(namespace, record_id)
        if not path.exists():
            return False
        path.unlink()
        return True


_adapters: dict[str, PersistenceAdapter] = {}
_override: PersistenceAdapter | None = None


def _backend_name() -> str:
    raw = os.getenv("PREVIS_PERSISTENCE_BACKEND", "memory").strip().lower()
    if raw in {"json_file", "file", "json"}:
        return "json_file"
    return "memory"


def resolve_persistence_adapter() -> PersistenceAdapter:
    """Return the process-wide adapter for the configured backend."""
    global _override
    if _override is not None:
        return _override
    name = _backend_name()
    if name not in _adapters:
        if name == "json_file":
            from previs.services import artifact_store

            root = os.getenv("PREVIS_PERSISTENCE_DIR") or str(
                artifact_store.BASE_DATA_DIR / "_persistence"
            )
            _adapters[name] = JsonFilePersistenceAdapter(Path(root))
        else:
            _adapters[name] = InMemoryPersistenceAdapter()
    return _adapters[name]


def set_persistence_adapter(adapter: PersistenceAdapter | None) -> None:
    """Inject a custom adapter (host app / tests); ``None`` clears the override."""
    global _override
    _override = adapter


def reset_persistence_adapter() -> None:
    """Drop cached adapters and any override (primarily for tests)."""
    global _override
    _adapters.clear()
    _override = None


__all__ = [
    "InMemoryPersistenceAdapter",
    "JsonFilePersistenceAdapter",
    "PersistenceAdapter",
    "reset_persistence_adapter",
    "resolve_persistence_adapter",
    "set_persistence_adapter",
]
