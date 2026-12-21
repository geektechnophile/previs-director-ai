import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any
from previs.config.settings import settings
from previs.flow_adapters.postgres_minio_adapter import PostgresPersistenceAdapter


def _safe_segment(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip()) or "default"


class PersistenceAdapter:
    """Namespace-aware persistence adapter with JSON file storage and memory cache."""

    def __init__(self, adapter_name: str = "local", base_dir: str | None = None) -> None:
        self.adapter_name = adapter_name
        raw_dir = (base_dir or getattr(settings, "local_data_dir", None) or ".data/previs").strip()
        self.base_dir = Path(raw_dir)
        self._memory: dict[str, dict[str, dict[str, Any]]] = {}
        self._lock = asyncio.Lock()

    def _ns_file(self, namespace: str) -> Path:
        return self.base_dir / "persistence" / f"{_safe_segment(namespace)}.json"

    def _load_ns_sync(self, namespace: str) -> dict[str, dict[str, Any]]:
        if namespace in self._memory:
            return self._memory[namespace]
        path = self._ns_file(namespace)
        data: dict[str, dict[str, Any]] = {}
        if path.exists():
            try:
                parsed = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    data = {
                        str(k): v
                        for k, v in parsed.items()
                        if isinstance(v, dict)
                    }
            except Exception:
                data = {}
        self._memory[namespace] = data
        return data

    def _save_ns_sync(self, namespace: str, data: dict[str, dict[str, Any]]) -> None:
        try:
            path = self._ns_file(namespace)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass

    async def get_record(self, namespace: str, record_id: str) -> dict[str, Any] | None:
        async with self._lock:
            ns_map = self._load_ns_sync(namespace)
            rec = ns_map.get(str(record_id))
            return dict(rec) if isinstance(rec, dict) else None

    async def upsert_record(
        self,
        namespace: str,
        record_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        async with self._lock:
            ns_map = self._load_ns_sync(namespace)
            key = str(record_id)
            record_copy = dict(data)
            ns_map[key] = record_copy
            self._save_ns_sync(namespace, ns_map)
            return dict(record_copy)

    async def list_records(self, namespace: str, limit: int = 500) -> list[dict[str, Any]]:
        async with self._lock:
            ns_map = self._load_ns_sync(namespace)
            rows = [dict(v) for v in ns_map.values() if isinstance(v, dict)]
            return rows[: max(1, limit)]

    async def delete_record(self, namespace: str, record_id: str) -> bool:
        async with self._lock:
            ns_map = self._load_ns_sync(namespace)
            key = str(record_id)
            existed = key in ns_map
            if existed:
                del ns_map[key]
                self._save_ns_sync(namespace, ns_map)
            return existed


class FlowAdapter:
    """Flow adapter descriptor for static and agentic orchestration."""

    def __init__(self, adapter_name: str = "default", mode: str = "static") -> None:
        self.adapter_name = adapter_name
        self.mode = mode


AnyPersistenceAdapter = PersistenceAdapter | PostgresPersistenceAdapter

_ADAPTER_CACHE: dict[str, AnyPersistenceAdapter] = {}
_FLOW_CACHE: dict[str, FlowAdapter] = {}


def resolve_persistence_adapter() -> AnyPersistenceAdapter:
    adapter_name = (
        os.getenv("PERSISTENCE_ADAPTER")
        or getattr(settings, "persistence_adapter", None)
        or getattr(settings, "infra_provider", None)
        or "local"
    ).strip().lower()
    base_dir = (
        os.getenv("LOCAL_DATA_DIR")
        or getattr(settings, "local_data_dir", None)
        or ".data/previs"
    ).strip()
    cache_key = f"{adapter_name}:{base_dir}"
    if cache_key not in _ADAPTER_CACHE:
        if adapter_name in {"postgres", "postgresql", "pgvector"}:
            _ADAPTER_CACHE[cache_key] = PostgresPersistenceAdapter(
                adapter_name=adapter_name,
                base_dir=base_dir,
            )
        else:
            _ADAPTER_CACHE[cache_key] = PersistenceAdapter(
                adapter_name=adapter_name,
                base_dir=base_dir,
            )
    return _ADAPTER_CACHE[cache_key]


def resolve_flow_adapter(flow_type: str = "static") -> FlowAdapter:
    clean_type = (flow_type or "static").strip().lower()
    if clean_type == "agent":
        adapter_name = (
            os.getenv("AGENT_FLOW_ADAPTER")
            or getattr(settings, "agent_flow_adapter", None)
            or "default"
        ).strip()
    else:
        adapter_name = (
            os.getenv("STATIC_FLOW_ADAPTER")
            or getattr(settings, "static_flow_adapter", None)
            or "default"
        ).strip()
    cache_key = f"{clean_type}:{adapter_name}"
    if cache_key not in _FLOW_CACHE:
        _FLOW_CACHE[cache_key] = FlowAdapter(adapter_name=adapter_name, mode=clean_type)
    return _FLOW_CACHE[cache_key]