"""Serving glue for the React Studio frontend (frontend/).

The React app is built with Vite (`npm run build` in frontend/) and served
by FastAPI: its hashed assets are mounted at /studio-assets/ and the SPA
entry page is returned for /studio and /studio/stages. When no build is
present (e.g. a fresh clone that has not run the frontend build), callers
fall back to the legacy inline-HTML pages, so the backend never depends on
Node at runtime.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.responses import FileResponse


def studio_dist_dir() -> Path | None:
    """Locate the built React Studio, packaged or in the repo checkout."""

    here = Path(__file__).resolve().parent
    candidates = (
        here / "studio_dist",  # packaged into the Docker image / wheel
        here.parents[2] / "frontend" / "dist",  # local `npm run build`
    )
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def studio_index_response() -> FileResponse | None:
    """SPA entry page response, or None when no frontend build exists."""

    dist = studio_dist_dir()
    if dist is None:
        return None
    return FileResponse(dist / "index.html", media_type="text/html")
