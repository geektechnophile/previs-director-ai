from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, Literal
from pydantic import BaseModel, Field

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class JobRecord(BaseModel):
    job_id: str
    run_id: str
    job_type: str
    status: JobStatus = "queued"
    progress: float = 0.0
    error: str | None = None
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class InMemoryJobQueue:
    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def submit(
        self,
        run_id: str,
        job_type: str,
        coro_factory: Callable[[JobRecord], Coroutine[Any, Any, dict[str, Any]]],
    ) -> JobRecord:
        job = JobRecord(job_id=f"job_{uuid.uuid4().hex[:10]}", run_id=run_id, job_type=job_type)
        self._jobs[job.job_id] = job

        async def _runner() -> None:
            job.status = "running"
            job.updated_at = datetime.now(timezone.utc).isoformat()
            try:
                job.result = await coro_factory(job)
                job.progress = 1.0
                job.status = "completed"
            except asyncio.CancelledError:
                job.status = "cancelled"
            except Exception as exc:
                job.status = "failed"
                job.error = str(exc)
            finally:
                job.updated_at = datetime.now(timezone.utc).isoformat()

        self._tasks[job.job_id] = asyncio.create_task(_runner())
        return job

    def get(self, job_id: str) -> JobRecord | None:
        return self._jobs.get(job_id)

    def list_for_run(self, run_id: str) -> list[JobRecord]:
        return [j for j in self._jobs.values() if j.run_id == run_id]

    def cancel(self, job_id: str) -> bool:
        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
            return True
        return False


job_queue = InMemoryJobQueue()
