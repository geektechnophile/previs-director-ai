"""Durable job queue for long-running run operations (e.g. Phase 1 async).

Jobs are persisted in SQLite (canonical data root) so their records —
status, progress, result, error — survive process restarts. Execution
itself is in-process (a coro_factory is code, not serialisable state):
on startup, non-terminal jobs from a previous process are marked
``interrupted`` with an explicit reason instead of being silently lost,
and the caller can resubmit. Agent *run state* resumes separately via
the canonical run store.

The queue keeps the old in-memory interface (submit/get/list_for_run/
cancel) and additionally reports ``persistent`` when SQLite is in use.
If the database cannot be opened the queue degrades to memory-only and
says so, rather than failing import.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Coroutine, Literal

from pydantic import BaseModel, Field, PrivateAttr

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled", "interrupted"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobRecord(BaseModel):
    job_id: str
    run_id: str
    job_type: str
    status: JobStatus = "queued"
    progress: float = 0.0
    error: str | None = None
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)

    _on_progress: Callable[[float], None] | None = PrivateAttr(default=None)

    def set_progress(self, value: float) -> None:
        self.progress = max(0.0, min(1.0, float(value)))
        self.updated_at = _now()
        if self._on_progress is not None:
            self._on_progress(self.progress)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL,
    progress REAL NOT NULL DEFAULT 0,
    error TEXT,
    result_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_run ON jobs(run_id);
"""


class PersistentJobQueue:
    def __init__(self, db_path: str | Path | None = None, max_workers: int = 2) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._loops: dict[str, asyncio.AbstractEventLoop] = {}
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="previs-jobs")
        self._db_path: Path | None = None
        self.persistent = False
        try:
            if db_path is None:
                from previs.config.runtime_paths import get_runtime_paths

                db_path = get_runtime_paths().db_path
            path = Path(db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path))
            try:
                conn.executescript(_SCHEMA)
                conn.commit()
            finally:
                conn.close()
            self._db_path = path
            self.persistent = True
        except Exception:
            # Memory-only fallback; import/startup must never hard-fail here.
            self._db_path = None
            self.persistent = False

    # -- persistence helpers -------------------------------------------------
    def _persist(self, job: JobRecord) -> None:
        self._jobs[job.job_id] = job
        if self._db_path is None:
            return
        try:
            conn = sqlite3.connect(str(self._db_path))
            try:
                conn.execute(
                    """
                    INSERT INTO jobs (job_id, run_id, job_type, status, progress, error, result_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(job_id) DO UPDATE SET
                        status=excluded.status, progress=excluded.progress, error=excluded.error,
                        result_json=excluded.result_json, updated_at=excluded.updated_at
                    """,
                    (
                        job.job_id,
                        job.run_id,
                        job.job_type,
                        job.status,
                        job.progress,
                        job.error,
                        json.dumps(job.result),
                        job.created_at,
                        job.updated_at,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def _load(self, job_id: str) -> JobRecord | None:
        if job_id in self._jobs:
            return self._jobs[job_id]
        if self._db_path is None:
            return None
        try:
            conn = sqlite3.connect(str(self._db_path))
            try:
                row = conn.execute(
                    "SELECT job_id, run_id, job_type, status, progress, error, result_json, created_at, updated_at FROM jobs WHERE job_id = ?",
                    (job_id,),
                ).fetchone()
            finally:
                conn.close()
        except Exception:
            return None
        if row is None:
            return None
        job = JobRecord(
            job_id=row[0],
            run_id=row[1],
            job_type=row[2],
            status=row[3],
            progress=row[4],
            error=row[5],
            result=json.loads(row[6] or "{}"),
            created_at=row[7],
            updated_at=row[8],
        )
        self._jobs[job_id] = job
        return job

    # -- public interface ----------------------------------------------------
    def submit(
        self,
        run_id: str,
        job_type: str,
        coro_factory: Callable[[JobRecord], Coroutine[Any, Any, dict[str, Any]]],
    ) -> JobRecord:
        job = JobRecord(job_id=f"job_{uuid.uuid4().hex[:10]}", run_id=run_id, job_type=job_type)
        job._on_progress = lambda _p, _j=job: self._persist(_j)
        self._persist(job)

        async def _runner() -> None:
            self._loops[job.job_id] = asyncio.get_running_loop()
            self._tasks[job.job_id] = asyncio.current_task()  # type: ignore[assignment]
            job.status = "running"
            job.updated_at = _now()
            self._persist(job)
            try:
                job.result = await coro_factory(job)
                job.progress = 1.0
                job.status = "completed"
            except asyncio.CancelledError:
                job.status = "cancelled"
                job.error = "cancelled_by_request"
            except Exception as exc:
                job.status = "failed"
                job.error = str(exc)
            finally:
                job.updated_at = _now()
                self._persist(job)
                self._loops.pop(job.job_id, None)
                self._tasks.pop(job.job_id, None)

        def _thread_entry() -> None:
            asyncio.run(_runner())

        self._executor.submit(_thread_entry)
        return job

    def get(self, job_id: str) -> JobRecord | None:
        return self._load(job_id)

    def list_for_run(self, run_id: str) -> list[JobRecord]:
        found: dict[str, JobRecord] = {j.job_id: j for j in self._jobs.values() if j.run_id == run_id}
        if self._db_path is not None:
            try:
                conn = sqlite3.connect(str(self._db_path))
                try:
                    rows = conn.execute(
                        "SELECT job_id FROM jobs WHERE run_id = ?", (run_id,)
                    ).fetchall()
                finally:
                    conn.close()
                for (job_id,) in rows:
                    if job_id not in found:
                        loaded = self._load(job_id)
                        if loaded is not None:
                            found[job_id] = loaded
            except Exception:
                pass
        return sorted(found.values(), key=lambda j: j.created_at)

    def cancel(self, job_id: str) -> bool:
        task = self._tasks.get(job_id)
        loop = self._loops.get(job_id)
        if task is not None and not task.done() and loop is not None:
            loop.call_soon_threadsafe(task.cancel)
            return True
        return False

    def recover_interrupted(self) -> int:
        """Mark non-terminal jobs from a previous process as interrupted.

        Called at startup. Queued jobs are interrupted too: their coro
        factories were code in the dead process and cannot be resumed;
        resubmission is the honest recovery path.
        """

        count = 0
        if self._db_path is not None:
            try:
                conn = sqlite3.connect(str(self._db_path))
                try:
                    cur = conn.execute(
                        "UPDATE jobs SET status='interrupted', error='interrupted_by_process_restart; resubmit to retry', updated_at=? WHERE status IN ('running', 'queued')",
                        (_now(),),
                    )
                    count = cur.rowcount
                    conn.commit()
                finally:
                    conn.close()
            except Exception:
                count = 0
        self._jobs.clear()
        return count


# Backwards-compatible alias (older imports referenced InMemoryJobQueue).
InMemoryJobQueue = PersistentJobQueue

job_queue = PersistentJobQueue()
