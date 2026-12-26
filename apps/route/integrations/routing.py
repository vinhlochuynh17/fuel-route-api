"""Client for the routing engine."""

import logging
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from apps.route.core.metrics import ROUTING_REQUESTS
from apps.route.domain.errors import NoRouteError, RoutingUnavailableError
from common.geo.geometry import Point

METERS_PER_MILE = 1609.344

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Route:
    distance_miles: float
    polyline: str


class Router(Protocol):
    async def route(self, start: Point, finish: Point) -> Route: ...


class OsrmRouter:
    """One request per route, one retry, and a simple circuit breaker."""

    _ATTEMPTS = 2
    _FAILURES_TO_OPEN = 5
    _OPEN_SECONDS = 30.0

    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._failures = 0
        self._open_until = 0.0

    async def route(self, start: Point, finish: Point) -> Route:
        if time.monotonic() < self._open_until:
            ROUTING_REQUESTS.labels("circuit_open").inc()
            raise RoutingUnavailableError("Routing is temporarily unavailable")

        url = (
            f"{self._base_url}/route/v1/driving/"
            f"{start.longitude:.6f},{start.latitude:.6f};"
            f"{finish.longitude:.6f},{finish.latitude:.6f}"
        )
        reason = ""
        for _ in range(self._ATTEMPTS):
            try:
                response = await self._client.get(
                    url, params={"overview": "full", "geometries": "polyline6"}
                )
                if response.status_code >= 500 or response.status_code == 429:
                    reason = f"HTTP {response.status_code}"
                    continue
                body = response.json()
                if body.get("code") in {"NoRoute", "NoSegment"}:
                    self._failures = 0
                    ROUTING_REQUESTS.labels("no_route").inc()
                    raise NoRouteError("No drivable route between these locations")
                response.raise_for_status()
                best = body["routes"][0]
                route = Route(best["distance"] / METERS_PER_MILE, best["geometry"])
            except httpx.PoolTimeout:
                # Our own connection limit, not a fault of the engine.
                ROUTING_REQUESTS.labels("busy").inc()
                raise RoutingUnavailableError("Routing is busy, try again") from None
            except (
                httpx.HTTPError, AttributeError, TypeError, ValueError, KeyError, IndexError
            ) as error:  # fmt: skip
                # The type only: the message can contain the trip's coordinates.
                reason = type(error).__name__
                continue
            self._failures = 0
            ROUTING_REQUESTS.labels("ok").inc()
            return route

        self._failures += 1
        if self._failures >= self._FAILURES_TO_OPEN:
            self._open_until = time.monotonic() + self._OPEN_SECONDS
        ROUTING_REQUESTS.labels("error").inc()
        logger.warning("routing failed: %s", reason)
        raise RoutingUnavailableError("No route could be obtained")
