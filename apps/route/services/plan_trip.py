"""Plan one trip: geocode, route, optimize, with a cache around the slow parts."""

import asyncio
import hashlib
from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings

from apps.route.core.metrics import timed
from apps.route.domain.geocoding import resolve
from apps.route.domain.trip import FuelPlan, plan_fuel
from apps.route.integrations.routing import Route, Router
from apps.station.stations import StationIndex
from common import cache
from common.geo.geometry import Point, decode_polyline6, resample
from common.geo.places import Places

_routes: cache.SingleFlight[SampledRoute] = cache.SingleFlight()


@dataclass(frozen=True, slots=True)
class PlanQuery:
    start: str
    finish: str
    range_miles: int
    mpg: Decimal


@dataclass(frozen=True, slots=True)
class SampledRoute:
    """A route as it is cached: already decoded, so no request has to decode it again."""

    distance_miles: float
    samples: list[tuple[float, float, float]]
    """(route mile, latitude, longitude) about every mile. Plain tuples load quickly."""


@dataclass(frozen=True, slots=True)
class TripPlan:
    distance_miles: float
    path: list[tuple[float, float]]
    """(latitude, longitude) to about a metre. Plain tuples, so a cached plan loads quickly."""
    fuel: FuelPlan
    price_version: str


@dataclass(frozen=True, slots=True)
class PlanResult:
    trip: TripPlan
    external_calls: int
    cached: bool
    timings_ms: dict[str, float]


async def plan_trip(
    query: PlanQuery, *, places: Places, index: StationIndex, router: Router
) -> PlanResult:
    timings: dict[str, float] = {}

    with timed("geocode", timings):
        start = resolve(query.start, places)
        finish = resolve(query.finish, places)

    route_key = _key("samples", start, finish, settings.OSRM_URL)
    trip_key = _key(
        "trip", route_key, query.range_miles, query.mpg, settings.STOP_COST, index.version
    )
    if (cached := await cache.read("plan", trip_key)) is not None:
        return PlanResult(cached, external_calls=0, cached=True, timings_ms=timings)

    with timed("route", timings):
        route, external_calls = await _route(route_key, start, finish, router)

    with timed("optimize", timings):
        # CPU work runs off the event loop so other requests keep moving.
        trip = await asyncio.to_thread(_optimize, route, query, index)

    await cache.write(trip_key, trip, settings.PLAN_CACHE_SECONDS)
    return PlanResult(trip, external_calls, cached=False, timings_ms=timings)


async def _route(key: str, start: Point, finish: Point, router: Router) -> tuple[SampledRoute, int]:
    """The route, and how many routing calls this request made for it."""
    if (stored := await cache.read("route", key)) is not None:
        return stored, 0

    calls = 0

    async def fetch() -> SampledRoute:
        nonlocal calls
        calls = 1
        route = await router.route(start, finish)
        sampled = await asyncio.to_thread(_sample, route)
        await cache.write(key, sampled, settings.ROUTE_CACHE_SECONDS)
        return sampled

    sampled = await _routes.run(key, fetch)
    return sampled, calls


def _sample(route: Route) -> SampledRoute:
    points = resample(decode_polyline6(route.polyline), route.distance_miles)
    samples = [(mile, point.latitude, point.longitude) for mile, point in points]
    return SampledRoute(route.distance_miles, samples)


def _optimize(route: SampledRoute, query: PlanQuery, index: StationIndex) -> TripPlan:
    samples = [(mile, Point(latitude, longitude)) for mile, latitude, longitude in route.samples]
    fuel = plan_fuel(
        samples,
        route.distance_miles,
        index,
        range_miles=query.range_miles,
        mpg=query.mpg,
        stop_cost=settings.STOP_COST,
    )
    path = [(round(latitude, 5), round(longitude, 5)) for _, latitude, longitude in route.samples]
    return TripPlan(route.distance_miles, path, fuel, index.version)


def _key(prefix: str, *parts: object) -> str:
    return f"{prefix}:{hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()}"
