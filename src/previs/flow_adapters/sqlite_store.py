from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from previs.config.settings import settings


class ConflictError(RuntimeError):
    """Raised on optimistic concurrency (CAS) version mismatch."""


class SQLiteStateStore:
    """Durable transactional key-value store with CAS versioning and leases."""

    def __init__(self, db_path: str | None = None) -> None:
        if db_path is None and not settings.sqlite_db_path:
            from previs.config.runtime_paths import get_runtime_paths

            db_path = str(get_runtime_paths().db_path)
        self.db_path = Path(db_path or settings.sqlite_db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS records (
                    key TEXT PRIMARY KEY,
                    schema_version INTEGER NOT NULL DEFAULT 1,
                    version INTEGER NOT NULL DEFAULT 1,
                    payload TEXT NOT NULL,
                    lease_owner TEXT,
                    lease_until REAL,
                    updated_at REAL NOT NULL
                )
                """
            )

    def get(self, key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT payload, version FROM records WHERE key = ?", (key,)).fetchone()
            if not row:
                return None
            data = json.loads(row["payload"])
            if not isinstance(data, dict):
                raise ValueError(f"Corrupt record for key={key}: expected JSON object")
            data["_version"] = row["version"]
            return data

    def put_cas(self, key: str, payload: dict[str, Any], expected_version: int | None = None) -> int:
        now = time.time()
        clean = {k: v for k, v in payload.items() if k != "_version"}
        raw = json.dumps(clean)
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT version FROM records WHERE key = ?", (key,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO records (key, schema_version, version, payload, updated_at) VALUES (?, 1, 1, ?, ?)",
                    (key, raw, now),
                )
                return 1
            cur_ver = int(row["version"])
            if expected_version is not None and cur_ver != expected_version:
                raise ConflictError(f"CAS mismatch for {key}: expected={expected_version}, actual={cur_ver}")
            new_ver = cur_ver + 1
            conn.execute(
                "UPDATE records SET version = ?, payload = ?, updated_at = ? WHERE key = ?",
                (new_ver, raw, now, key),
            )
            return new_ver

    def acquire_lease(self, key: str, owner: str, ttl_s: float = 60.0) -> bool:
        now = time.time()
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT lease_owner, lease_until FROM records WHERE key = ?", (key,)).fetchone()
            if not row:
                return False
            if row["lease_owner"] and row["lease_owner"] != owner and (row["lease_until"] or 0) > now:
                return False
            conn.execute(
                "UPDATE records SET lease_owner = ?, lease_until = ? WHERE key = ?",
                (owner, now + ttl_s, key),
            )
            return True

    def release_lease(self, key: str, owner: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE records SET lease_owner = NULL, lease_until = NULL WHERE key = ? AND lease_owner = ?",
                (key, owner),
            )
