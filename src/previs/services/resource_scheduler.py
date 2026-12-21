from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator


class GPUResourceScheduler:
    """Serializes heavy local GPU jobs on 8 GB VRAM cards to avoid OOM thrashing."""

    def __init__(self, max_concurrent_gpu: int = 1) -> None:
        self._sem = asyncio.Semaphore(max_concurrent_gpu)

    @asynccontextmanager
    async def acquire_gpu(self) -> AsyncIterator[None]:
        async with self._sem:
            yield


resource_scheduler = GPUResourceScheduler(max_concurrent_gpu=1)
