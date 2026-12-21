from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from previs.config.settings import settings


@dataclass(frozen=True)
class RuntimePaths:
    """Canonical filesystem locations derived from one configured data root."""

    root: Path
    db_path: Path

    @property
    def pause_dir(self) -> Path:
        return self.root / "_pause_flags"

    @property
    def persistence_dir(self) -> Path:
        return self.root / "persistence"

    def run_dir(self, run_id: str) -> Path:
        # Import here to avoid a cycle with artifact_store.
        from previs.services.artifact_store import validate_safe_id

        validate_safe_id(run_id, "run_id")
        return self.root / run_id

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.pause_dir.mkdir(parents=True, exist_ok=True)


def _absolute(pathlike: str) -> Path:
    path = Path(pathlike).expanduser()
    return path if path.is_absolute() else (Path.cwd() / path)


def get_runtime_paths() -> RuntimePaths:
    """Resolve runtime paths dynamically.

    Dynamic resolution matters for tests and for long-lived processes whose
    environment is configured before the first request. Precedence:

    1. ``PREVIS_DATA_DIR``
    2. ``LOCAL_DATA_DIR`` (existing deployment compatibility)
    3. ``settings.data_dir``

    The SQLite path is ``SQLITE_DB_PATH`` if set, otherwise
    ``<root>/previs_state.db`` so the canonical database always lives with the
    run artefacts.
    """

    root_raw = (
        os.getenv("PREVIS_DATA_DIR")
        or os.getenv("LOCAL_DATA_DIR")
        or settings.local_data_dir
        or settings.local_state_dir
        or settings.data_dir
        or "/tmp/previs_data"
    )
    root = _absolute(root_raw.strip())
    db_env = os.getenv("SQLITE_DB_PATH") or os.getenv("PREVIS_SQLITE_DB_PATH")
    if db_env:
        db_path = _absolute(db_env.strip())
    elif settings.sqlite_db_path:
        # Only honour the field when it was explicitly configured through the
        # environment; the class default is empty in the new contract.
        db_path = _absolute(settings.sqlite_db_path)
    else:
        db_path = root / "previs_state.db"
    return RuntimePaths(root=root, db_path=db_path)


def get_data_dir() -> Path:
    return get_runtime_paths().root


def config_doctor() -> dict[str, object]:
    """Return startup diagnostics without assuming optional services exist."""

    paths = get_runtime_paths()
    issues: list[str] = []
    try:
        paths.ensure()
    except OSError as exc:
        issues.append(f"runtime data dir is not writable: {paths.root}: {exc}")
    if settings.persistence_adapter.lower() not in {"sqlite", "local", "memory"}:
        issues.append(
            "persistence_adapter="
            f"{settings.persistence_adapter!r} is not part of the prototype profile; "
            "the canonical prototype adapter is sqlite"
        )
    if settings.event_bus_backend.lower() not in {"memory", "inmemory", "local_memory", "sqlite", "outbox"}:
        issues.append(
            "event_bus_backend="
            f"{settings.event_bus_backend!r} is not implemented; use memory/sqlite"
        )
    return {
        "ok": not issues,
        "issues": issues,
        "data_dir": str(paths.root),
        "db_path": str(paths.db_path),
        "persistence_adapter": settings.persistence_adapter,
        "event_bus_backend": settings.event_bus_backend,
        "image_backend": settings.image_backend,
        "planner_backend": settings.planner_backend,
    }
