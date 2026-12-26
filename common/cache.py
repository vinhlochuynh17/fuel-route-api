"""Caching that never breaks a request, plus merging of identical work."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from django.core.cache import cache

from common.observability import CACHE_REQUESTS

logger = logging.getLogger(__name__)


async def read(name: str, key: str) -> Any:
    try:
        value = await cache.aget(key)
    except Exception:
        logger.warning("cache read failed", exc_info=True)
        CACHE_REQUESTS.labels(name, "error").inc()
        return None
    CACHE_REQUESTS.labels(name, "miss" if value is None else "hit").inc()
    return value


async def write(key: str, value: Any, seconds: int) -> None:
    try:
        await cache.aset(key, value, seconds)
    except Exception:
        logger.warning("cache write failed", exc_info=True)


class SingleFlight[T]:
    """Concurrent callers with the same key share one execution."""

    def __init__(self) -> None:
        self._running: dict[str, asyncio.Task[T]] = {}

    async def run(self, key: str, work: Callable[[], Awaitable[T]]) -> T:
        task = self._running.get(key)
        if task is None:

            async def execute() -> T:
                return await work()

            task = asyncio.create_task(execute())
            self._running[key] = task
            task.add_done_callback(lambda _: self._running.pop(key, None))
        # A cancelled caller must not cancel the work the others wait for.
        return await asyncio.shield(task)
