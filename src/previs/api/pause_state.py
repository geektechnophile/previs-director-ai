from __future__ import annotations

import asyncio
import time
from pathlib import Path

from previs.config.runtime_paths import get_runtime_paths
from previs.services.artifact_store import validate_safe_id


def _flag_path(run_id: str) -> Path:
    validate_safe_id(run_id, "run_id")
    paths = get_runtime_paths()
    paths.pause_dir.mkdir(parents=True, exist_ok=True)
    return paths.pause_dir / f"{run_id}.paused"


def set_paused(run_id: str, paused: bool) -> None:
    flag = _flag_path(run_id)
    if paused:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text("1", encoding="utf-8")
    elif flag.exists():
        flag.unlink()


def is_paused(run_id: str) -> bool:
    validate_safe_id(run_id, "run_id")
    return _flag_path(run_id).exists()


def wait_if_paused(run_id: str, poll_sec: float = 0.5) -> None:
    """Synchronous wait used by legacy sync generation loops."""

    while is_paused(run_id):
        time.sleep(poll_sec)


async def wait_if_paused_async(run_id: str, poll_sec: float = 0.25) -> None:
    """Async wait used by the controller loop; yields to the event loop."""

    while is_paused(run_id):
        await asyncio.sleep(poll_sec)


def _cancel_path(run_id: str) -> Path:
    validate_safe_id(run_id, "run_id")
    paths = get_runtime_paths()
    paths.pause_dir.mkdir(parents=True, exist_ok=True)
    return paths.pause_dir / f"{run_id}.cancel"


def request_cancel(run_id: str) -> None:
    path = _cancel_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("1", encoding="utf-8")


def is_cancel_requested(run_id: str) -> bool:
    try:
        return _cancel_path(run_id).exists()
    except Exception:
        return False


def clear_control_flags(run_id: str) -> None:
    """Clear pause/cancel flags (called at loop start so a stale flag from a
    previous invocation cannot kill or freeze a fresh run)."""
    for path in (_cancel_path(run_id), _flag_path(run_id)):
        try:
            if path.exists():
                path.unlink()
        except Exception:
            pass
