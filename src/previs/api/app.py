from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from previs.agents.events import get_agent_telemetry_collector
from previs.api.agent_routes import batch_router as agent_batch_router
from previs.api.agent_routes import router as agent_router
from previs.api.asset_routes import router as asset_routes_router
from previs.api.studio_live_logs import router as studio_router
from previs.api.studio_stages import router as studio_stages_router
from previs.api.studio_static import studio_dist_dir
from previs.config.runtime_paths import config_doctor
from previs.services.capabilities import build_capability_report


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    doctor = config_doctor()
    if not doctor["ok"]:
        import logging

        logging.getLogger("previs").warning("config doctor issues: %s", doctor["issues"])
    try:
        from previs.services.job_queue import job_queue

        _recovered = job_queue.recover_interrupted()
        if _recovered:
            import logging

            logging.getLogger("previs").info("marked %s interrupted job(s) from previous process", _recovered)
    except Exception:
        pass
    collector = get_agent_telemetry_collector()
    await collector.ensure_attached()
    yield


app = FastAPI(title="Previs Director AI", version="0.3.0", lifespan=lifespan)
app.include_router(agent_router)
app.include_router(agent_batch_router)
app.include_router(asset_routes_router)
app.include_router(studio_router)
app.include_router(studio_stages_router)

# React Studio assets (built frontend); /studio itself is served by the
# studio routers above, falling back to the legacy page when unbuilt.
_studio_dist = studio_dist_dir()
if _studio_dist is not None:
    app.mount("/studio-assets", StaticFiles(directory=str(_studio_dist)), name="studio-assets")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health")
def health() -> dict[str, Any]:
    from previs.services.adapter_probes import probe_adapters

    doctor = config_doctor()
    return {
        "status": "ok" if doctor["ok"] else "degraded",
        "config_doctor": doctor,
        "capability_counts": build_capability_report()["counts"],
        "adapters": probe_adapters(),
    }


@app.get("/capabilities")
async def capabilities() -> dict[str, Any]:
    return build_capability_report(probe_live=True)
