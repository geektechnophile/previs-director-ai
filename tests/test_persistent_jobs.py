"""Persistent job queue tests (roadmap item 7): job records survive a
process restart (new queue instance over the same DB), non-terminal jobs
are honestly marked interrupted, and cancellation works."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from previs.api.app import app
from previs.services.job_queue import PersistentJobQueue


def _wait_for(queue: PersistentJobQueue, job_id: str, status: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = queue.get(job_id)
        if job is not None and job.status == status:
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not reach {status}; last={queue.get(job_id)}")


def test_job_completes_and_survives_reopen(tmp_path: Path):
    db = tmp_path / "jobs.db"
    queue = PersistentJobQueue(db_path=db)
    assert queue.persistent is True

    async def _work(job):
        job.set_progress(0.5)
        return {"answer": 42}

    record = queue.submit(run_id="run_jobs", job_type="test_work", coro_factory=_work)
    done = _wait_for(queue, record.job_id, "completed")
    assert done.result == {"answer": 42}
    assert done.progress == 1.0

    # Simulate process restart: brand-new queue over the same database.
    reopened = PersistentJobQueue(db_path=db)
    loaded = reopened.get(record.job_id)
    assert loaded is not None
    assert loaded.status == "completed"
    assert loaded.result == {"answer": 42}
    assert [j.job_id for j in reopened.list_for_run("run_jobs")] == [record.job_id]


def test_recover_marks_running_jobs_interrupted(tmp_path: Path):
    db = tmp_path / "jobs.db"
    queue = PersistentJobQueue(db_path=db)

    async def _never(job):
        await asyncio.sleep(60)
        return {}

    record = queue.submit(run_id="run_jobs2", job_type="test_slow", coro_factory=_work if False else _never)
    _wait_for(queue, record.job_id, "running")

    reopened = PersistentJobQueue(db_path=db)
    assert reopened.recover_interrupted() == 1
    loaded = reopened.get(record.job_id)
    assert loaded is not None and loaded.status == "interrupted"
    assert "restart" in (loaded.error or "")
    queue.cancel(record.job_id)  # cleanup the sleeper in the first queue


def test_cancel_running_job(tmp_path: Path):
    queue = PersistentJobQueue(db_path=tmp_path / "jobs.db")

    async def _slow(job):
        await asyncio.sleep(60)
        return {}

    record = queue.submit(run_id="run_jobs3", job_type="test_slow", coro_factory=_slow)
    _wait_for(queue, record.job_id, "running")
    assert queue.cancel(record.job_id) is True
    cancelled = _wait_for(queue, record.job_id, "cancelled")
    assert cancelled.error == "cancelled_by_request"


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_jobs_endpoints_and_async_phase1(client, monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    res = client.post(
        "/runs/jobs_api_run/assets/extract-and-generate",
        json={
            "project_id": "proj_test",
            "screenplay_text": "EXT. STATION - NIGHT\nMara waits beside her satchel.\n",
            "image_backend": "placeholder",
            "generate_sheets": False,
            "async_job": True,
        },
    )
    assert res.status_code == 200, res.text
    job = res.json()["job"]
    # The shared singleton queue may be memory-only in exotic sandboxes;
    # the HTTP contract (jobs listed for the run) must hold either way.
    listed = client.get("/runs/jobs_api_run/agent/jobs")
    assert listed.status_code == 200
    ids = [j["job_id"] for j in listed.json()["jobs"]]
    assert job["job_id"] in ids
    single = client.get(f"/runs/jobs_api_run/agent/jobs/{job['job_id']}")
    assert single.status_code == 200
    missing = client.get("/runs/jobs_api_run/agent/jobs/job_nope")
    assert missing.status_code == 404
