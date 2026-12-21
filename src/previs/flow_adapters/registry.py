from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from previs.config.runtime_paths import get_runtime_paths
from previs.config.settings import settings


class PersistenceConflictError(RuntimeError):
    """Raised when an expected record version does not match the stored version."""


class SQLitePersistenceAdapter:
    """Canonical prototype persistence adapter.

    A single SQLite database (WAL mode) stores namespaced run records plus a
    durable outbox. Records are JSON objects. Unlike the previous JSON-file
    adapter, writes are transactional, corrupt payloads fail loudly, and the
    outbox insert can be committed in the same transaction as a record
    upsert.
    """

    def __init__(self, adapter_name: str = "sqlite", base_dir: str | Path | None = None, db_path: str | Path | None = None) -> None:
        self.adapter_name = adapter_name
        if db_path is not None:
            self.db_path = Path(db_path)
            self.base_dir = self.db_path.parent
        elif base_dir is not None:
            self.base_dir = Path(base_dir)
            self.db_path = self.base_dir / "previs_state.db"
        else:
            paths = get_runtime_paths()
            self.base_dir = paths.root
            self.db_path = paths.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS records (
                    namespace TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(namespace, record_id)
                );
                CREATE TABLE IF NOT EXISTS outbox_events (
                    event_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    last_error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    job_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress REAL NOT NULL DEFAULT 0,
                    error TEXT,
                    result TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    # ---- synchronous helpers run off the event loop ---------------------
    def _get_sync(self, namespace: str, record_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT payload FROM records WHERE namespace=? AND record_id=?",
                (namespace, str(record_id)),
            ).fetchone()
        if row is None:
            return None
        data = json.loads(row["payload"])
        if not isinstance(data, dict):
            raise ValueError(f"Corrupt record {namespace}/{record_id}: expected JSON object")
        return data

    def _upsert_sync(
        self,
        namespace: str,
        record_id: str,
        data: dict[str, Any],
        *,
        expected_version: int | None = None,
        outbox: tuple[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        clean = {k: v for k, v in dict(data).items() if k != "_version"}
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT version FROM records WHERE namespace=? AND record_id=?",
                (namespace, str(record_id)),
            ).fetchone()
            if row is None:
                if expected_version not in (None, 0):
                    raise PersistenceConflictError(
                        f"Version conflict for {namespace}/{record_id}: record missing"
                    )
                conn.execute(
                    "INSERT INTO records(namespace,record_id,payload,version,updated_at) VALUES (?, ?, ?, 1, ?)",
                    (namespace, str(record_id), json.dumps(clean), now),
                )
            else:
                current = int(row["version"])
                if expected_version is not None and current != expected_version:
                    raise PersistenceConflictError(
                        f"Version conflict for {namespace}/{record_id}: expected={expected_version}, actual={current}"
                    )
                conn.execute(
                    "UPDATE records SET payload=?, version=?, updated_at=? WHERE namespace=? AND record_id=?",
                    (json.dumps(clean), current + 1, now, namespace, str(record_id)),
                )
            if outbox is not None:
                topic, payload = outbox
                conn.execute(
                    "INSERT INTO outbox_events(event_id,topic,payload,status,attempts,max_attempts,created_at,updated_at) "
                    "VALUES (?, ?, ?, 'pending', 0, 3, ?, ?)",
                    (uuid.uuid4().hex, topic, json.dumps(payload), now, now),
                )
        return dict(clean)

    def _list_sync(self, namespace: str, limit: int) -> list[dict[str, Any]]:
        safe_limit = max(1, int(limit))
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT payload FROM records WHERE namespace=? ORDER BY record_id ASC LIMIT ?",
                (namespace, safe_limit),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            data = json.loads(row["payload"])
            if not isinstance(data, dict):
                raise ValueError(f"Corrupt record in namespace {namespace}: expected JSON object")
            out.append(data)
        return out

    def _delete_sync(self, namespace: str, record_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM records WHERE namespace=? AND record_id=?",
                (namespace, str(record_id)),
            )
            return cur.rowcount > 0

    def _version_sync(self, namespace: str, record_id: str) -> int | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT version FROM records WHERE namespace=? AND record_id=?",
                (namespace, str(record_id)),
            ).fetchone()
        return int(row["version"]) if row else None

    def _pending_outbox_sync(self, topic: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT * FROM outbox_events WHERE status='pending'"
        params: list[Any] = []
        if topic:
            query += " AND topic=?"
            params.append(topic)
        query += " ORDER BY created_at ASC LIMIT ?"
        params.append(max(1, int(limit)))
        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]

    # ---- async namespace API used across the codebase -------------------
    async def get_record(self, namespace: str, record_id: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._get_sync, namespace, record_id)

    async def get_record_with_version(
        self, namespace: str, record_id: str
    ) -> tuple[dict[str, Any] | None, int | None]:
        record = await self.get_record(namespace, record_id)
        if record is None:
            return None, None
        version = await asyncio.to_thread(self._version_sync, namespace, record_id)
        return record, version

    async def upsert_record(
        self, namespace: str, record_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        return await asyncio.to_thread(self._upsert_sync, namespace, record_id, data)

    async def upsert_record_cas(
        self,
        namespace: str,
        record_id: str,
        data: dict[str, Any],
        expected_version: int | None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._upsert_sync, namespace, record_id, data, expected_version=expected_version
        )

    async def upsert_record_with_outbox(
        self,
        namespace: str,
        record_id: str,
        data: dict[str, Any],
        topic: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._upsert_sync, namespace, record_id, data, outbox=(topic, payload)
        )

    async def publish_outbox(self, topic: str, payload: dict[str, Any]) -> str:
        now = time.time()
        event_id = uuid.uuid4().hex

        def work() -> str:
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO outbox_events(event_id,topic,payload,status,attempts,max_attempts,created_at,updated_at) "
                    "VALUES (?, ?, ?, 'pending', 0, 3, ?, ?)",
                    (event_id, topic, json.dumps(payload), now, now),
                )
            return event_id

        return await asyncio.to_thread(work)

    async def fetch_pending_outbox(
        self, topic: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._pending_outbox_sync, topic, limit)

    async def list_records(self, namespace: str, limit: int = 500) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_sync, namespace, limit)

    def _list_with_ids_sync(self, namespace: str, limit: int) -> list[tuple[str, dict[str, Any]]]:
        safe_limit = max(1, int(limit))
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT record_id, payload FROM records WHERE namespace=? ORDER BY record_id ASC LIMIT ?",
                (namespace, safe_limit),
            ).fetchall()
        out: list[tuple[str, dict[str, Any]]] = []
        for row in rows:
            data = json.loads(row["payload"])
            if not isinstance(data, dict):
                raise ValueError(f"Corrupt record in namespace {namespace}: expected JSON object")
            out.append((str(row["record_id"]), data))
        return out

    async def list_records_with_ids(
        self, namespace: str, limit: int = 500
    ) -> list[tuple[str, dict[str, Any]]]:
        return await asyncio.to_thread(self._list_with_ids_sync, namespace, limit)

    async def delete_record(self, namespace: str, record_id: str) -> bool:
        return await asyncio.to_thread(self._delete_sync, namespace, record_id)

    # Synchronous job helpers used by DurableJobQueue.
    def put_job_sync(self, job: dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO jobs(job_id,run_id,job_type,status,progress,error,result,created_at,updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                  status=excluded.status, progress=excluded.progress, error=excluded.error,
                  result=excluded.result, updated_at=excluded.updated_at
                """,
                (
                    job["job_id"],
                    job["run_id"],
                    job["job_type"],
                    job["status"],
                    float(job.get("progress") or 0.0),
                    job.get("error"),
                    json.dumps(job.get("result") or {}),
                    job["created_at"],
                    job["updated_at"],
                ),
            )

    def get_job_sync(self, job_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["result"] = json.loads(data.get("result") or "{}")
        return data

    def list_jobs_sync(self, run_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE run_id=? ORDER BY created_at ASC", (run_id,)
            ).fetchall()
        out = []
        for row in rows:
            data = dict(row)
            data["result"] = json.loads(data.get("result") or "{}")
            out.append(data)
        return out


# Compatibility name for code/tests that imported the old JSON adapter class.
PersistenceAdapter = SQLitePersistenceAdapter


class FlowAdapter:
    """Flow adapter descriptor for static and agentic orchestration."""

    def __init__(self, adapter_name: str = "default", mode: str = "static") -> None:
        self.adapter_name = adapter_name
        self.mode = mode


AnyPersistenceAdapter = SQLitePersistenceAdapter

_ADAPTER_CACHE: dict[str, AnyPersistenceAdapter] = {}
_FLOW_CACHE: dict[str, FlowAdapter] = {}


def resolve_persistence_adapter() -> AnyPersistenceAdapter:
    """Resolve the canonical prototype adapter (SQLite).

    Legacy values such as ``postgres`` are treated as unsupported requests in
    logs/config diagnostics, but the prototype profile deliberately falls
    back to SQLite rather than pretending a dual file/DB store exists.
    ``config_doctor()`` reports the mismatch. Tests and deployments should set
    ``PERSISTENCE_ADAPTER=sqlite``.
    """

    paths = get_runtime_paths()
    cache_key = f"sqlite:{paths.db_path}"
    if cache_key not in _ADAPTER_CACHE:
        _ADAPTER_CACHE[cache_key] = SQLitePersistenceAdapter(
            adapter_name="sqlite", db_path=paths.db_path
        )
    return _ADAPTER_CACHE[cache_key]


def resolve_flow_adapter(flow_type: str = "static") -> FlowAdapter:
    clean_type = (flow_type or "static").strip().lower()
    if clean_type == "agent":
        adapter_name = (
            os.getenv("AGENT_FLOW_ADAPTER") or settings.agent_flow_adapter or "default"
        ).strip()
    else:
        adapter_name = (
            os.getenv("STATIC_FLOW_ADAPTER") or settings.static_flow_adapter or "default"
        ).strip()
    cache_key = f"{clean_type}:{adapter_name}"
    if cache_key not in _FLOW_CACHE:
        _FLOW_CACHE[cache_key] = FlowAdapter(adapter_name=adapter_name, mode=clean_type)
    return _FLOW_CACHE[cache_key]
