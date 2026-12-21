from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from previs.config.settings import settings


class DurableOutboxBus:
    """SQLite-backed durable outbox supporting ack, retry/backoff, dead-letter, and replay."""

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
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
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
                )
                """
            )

    def publish(self, topic: str, payload: dict[str, Any], max_attempts: int = 3) -> str:
        eid = uuid.uuid4().hex
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO outbox_events (event_id, topic, payload, status, attempts, max_attempts, created_at, updated_at) "
                "VALUES (?, ?, ?, 'pending', 0, ?, ?, ?)",
                (eid, topic, json.dumps(payload), max_attempts, now, now),
            )
        return eid

    def fetch_pending(self, topic: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        q = "SELECT * FROM outbox_events WHERE status = 'pending'"
        params: list[Any] = []
        if topic:
            q += " AND topic = ?"
            params.append(topic)
        q += " ORDER BY created_at ASC LIMIT ?"
        params.append(limit)
        with self._conn() as conn:
            rows = conn.execute(q, params).fetchall()
            return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]

    def ack(self, event_id: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE outbox_events SET status = 'acked', updated_at = ? WHERE event_id = ?",
                (time.time(), event_id),
            )

    def fail(self, event_id: str, error: str) -> str:
        now = time.time()
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT attempts, max_attempts FROM outbox_events WHERE event_id = ?", (event_id,)).fetchone()
            if not row:
                return "missing"
            attempts = int(row["attempts"]) + 1
            new_status = "dead_letter" if attempts >= int(row["max_attempts"]) else "pending"
            conn.execute(
                "UPDATE outbox_events SET attempts = ?, status = ?, last_error = ?, updated_at = ? WHERE event_id = ?",
                (attempts, new_status, error, now, event_id),
            )
            return new_status
