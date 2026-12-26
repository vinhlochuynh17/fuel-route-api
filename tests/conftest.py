"""Shared fixtures. No test touches the network."""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from django.core.cache import cache

from apps.route.core.runtime import runtime
from apps.route.integrations.routing import Route
from apps.station.stations import Station, StationIndex
from common.geo.geometry import Point
from common.geo.places import Places

START = Point(35.0, -100.0)
FINISH = Point(35.0, -88.0)
# About 679 miles due east, along one latitude.
ROUTE_MILES = 679.0


def encode_polyline6(points: list[Point]) -> str:
    output: list[str] = []
    previous = (0, 0)
    for point in points:
        current = (round(point.latitude * 1e6), round(point.longitude * 1e6))
        for now, before in zip(current, previous, strict=True):
            value = (now - before) << 1
            if value < 0:
                value = ~value
            while value >= 0x20:
                output.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            output.append(chr(value + 63))
        previous = current
    return "".join(output)


class FakeRouter:
    def __init__(self) -> None:
        self.calls = 0
        self.error: Exception | None = None

    async def route(self, start: Point, finish: Point) -> Route:
        self.calls += 1
        if self.error:
            raise self.error
        return Route(ROUTE_MILES, encode_polyline6([start, finish]))


def station(public_id: int, longitude: float, price: str, latitude: float = 35.0) -> Station:
    return Station(
        public_id,
        f"Station {public_id}",
        "City",
        "OK",
        Point(latitude, longitude),
        Decimal(price),
    )


@pytest.fixture
def places() -> Places:
    return Places({("TX", "startville"): START, ("TN", "finishburg"): FINISH})


@pytest.fixture
def router() -> FakeRouter:
    return FakeRouter()


@pytest.fixture
def stations() -> list[Station]:
    return [station(1, -100.0, "3.50"), station(2, -95.0, "3.00"), station(3, -91.0, "3.20")]


@pytest.fixture
def loaded(places: Places, router: FakeRouter, stations: list[Station]) -> Iterator[FakeRouter]:
    """A ready runtime backed by fakes."""
    runtime.places, runtime.router, runtime.index = places, router, StationIndex(stations)
    cache.clear()
    yield router
    runtime.places, runtime.router, runtime.index = None, None, StationIndex([])
    cache.clear()
