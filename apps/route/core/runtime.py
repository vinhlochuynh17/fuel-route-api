"""Long-lived objects (place index, price snapshot, routing client) and their ASGI lifespan."""

import asyncio
import logging
import time
from typing import Any

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.handlers.asgi import ASGIHandler

from apps.route.core.metrics import PRICES_UPDATED_AT, SNAPSHOT_LOADED_AT, STATIONS_LOADED
from apps.route.integrations.routing import OsrmRouter, Router
from apps.station.repository import refresh_snapshot
from apps.station.stations import StationIndex
from common.errors import NotReadyError
from common.geo.places import Places

logger = logging.getLogger(__name__)

_EMPTY_RETRY_SECONDS = 5


class Runtime:
    def __init__(self) -> None:
        self.places: Places | None = None
        self.index = StationIndex([])
        self.router: Router | None = None
        self._client: httpx.AsyncClient | None = None
        self._refresh_task: asyncio.Task[None] | None = None

    @property
    def ready(self) -> bool:
        return self.places is not None and len(self.index) > 0

    async def ensure_loaded(self) -> None:
        """Cheap when already loaded; the lifespan normally does this before traffic."""
        if self.places is None:
            self.places = await asyncio.to_thread(Places.load, settings.PLACES_FILE)
        if self.router is None:
            self._client = httpx.AsyncClient(
                timeout=settings.OSRM_TIMEOUT_SECONDS,
                # Bounds the load on the routing engine, with or without the cache.
                limits=httpx.Limits(max_connections=settings.OSRM_MAX_CONNECTIONS),
                headers={"User-Agent": "fuel-route-api/0.1"},
            )
            self.router = OsrmRouter(self._client, settings.OSRM_URL)
        if not len(self.index):
            await self.refresh()

    async def dependencies(self) -> tuple[Places, StationIndex, Router]:
        """What a plan needs. The index is one snapshot for the whole request."""
        await self.ensure_loaded()
        if self.places is None or self.router is None or not len(self.index):
            raise NotReadyError("Station data is not loaded yet")
        return self.places, self.index, self.router

    async def refresh(self) -> None:
        """Reload prices. On failure the last snapshot stays in use."""
        try:
            snapshot = await sync_to_async(refresh_snapshot)()
        except Exception:
            logger.exception("station refresh failed")
            return
        if not len(snapshot.index) and len(self.index):
            logger.warning("no stations in the database: keeping the last snapshot")
            return
        self.index = snapshot.index
        STATIONS_LOADED.set(len(self.index))
        SNAPSHOT_LOADED_AT.set(time.time())
        PRICES_UPDATED_AT.set(snapshot.prices_updated_at / 1000)

    async def start(self) -> None:
        await self.ensure_loaded()
        self._refresh_task = asyncio.create_task(self._refresh_forever())
        logger.info("started with %d stations", len(self.index))

    async def stop(self) -> None:
        if self._refresh_task:
            self._refresh_task.cancel()
            self._refresh_task = None
        if self._client:
            await self._client.aclose()
            self.router = self._client = None
        logger.info("stopped")

    async def _refresh_forever(self) -> None:
        while True:
            # Retry quickly while there is nothing to serve.
            delay = settings.SNAPSHOT_REFRESH_SECONDS if len(self.index) else _EMPTY_RETRY_SECONDS
            await asyncio.sleep(delay)
            await self.refresh()


runtime = Runtime()


async def readiness() -> dict[str, int] | None:
    """Station data is in memory. Redis and the database may be down and we still serve."""
    await runtime.ensure_loaded()
    return {"stations": len(runtime.index)} if runtime.ready else None


class Lifespan:
    """Load data before serving, and close connections on shutdown."""

    def __init__(self, application: ASGIHandler) -> None:
        self._application = application

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "lifespan":
            await self._application(scope, receive, send)
            return
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await runtime.start()
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await runtime.stop()
                await send({"type": "lifespan.shutdown.complete"})
                return
