"""The API with a fake router: success, errors, caching and limits."""

import asyncio
from decimal import Decimal
from typing import Any

import pytest
from django.test import AsyncClient, Client, override_settings

from apps.route.api.errors import HTTP_STATUS
from apps.route.core.runtime import runtime
from apps.route.domain.errors import NoRouteError, RoutingUnavailableError
from apps.station.stations import StationIndex
from common.errors import AppError
from tests.conftest import ROUTE_MILES, FakeRouter, station

QUERY = {"start": "Startville, TX", "finish": "Finishburg, TN"}
PLAN = "/api/route/get-plan"


def get(path: str, params: dict[str, Any] | None = None, **headers: str) -> Any:
    async def call() -> Any:
        return await AsyncClient().get(path, params or {}, headers=headers)

    return asyncio.run(call())


def test_plan_has_stops_route_and_cost(loaded: FakeRouter) -> None:
    response = get(PLAN, QUERY)
    assert response.status_code == 200
    data = response.json()["data"]

    # Start at 3.50 only to reach the 3.00 station, which is within range.
    assert [s["station_id"] for s in data["stops"]][:2] == [1, 2]
    assert data["total_gallons"] == pytest.approx(ROUTE_MILES / 10, abs=0.01)
    assert all(isinstance(s["gallons"], float) for s in data["stops"])
    assert all(isinstance(s["cost"], str) for s in data["stops"])
    assert Decimal(data["total_cost"]) == sum(Decimal(s["cost"]) for s in data["stops"])
    assert data["route"]["type"] == "LineString"
    assert data["map_url"] == "/api/route/get-map?start=Startville,+TX&finish=Finishburg,+TN"
    assert data["meta"]["external_calls"] == 1
    assert response.headers["X-Request-ID"]


def test_response_has_exactly_the_documented_fields(loaded: FakeRouter) -> None:
    """The system design, section 4.2, is the contract."""
    data = get(PLAN, {**QUERY, "unknown": "ignored"}).json()["data"]
    assert set(data) == {
        "distance_miles",
        "total_gallons",
        "total_cost",
        "stops",
        "route",
        "map_url",
        "price_version",
        "corridor_miles",
        "start_price_estimated",
        "meta",
    }
    assert set(data["stops"][0]) == {
        "station_id",
        "station_name",
        "city",
        "state_code",
        "latitude",
        "longitude",
        "route_mile",
        "price_per_gallon",
        "gallons",
        "cost",
    }
    assert set(data["meta"]) == {"external_calls", "cached", "timings_ms"}
    assert "unknown" not in data["map_url"]


def test_one_routing_call_then_none(loaded: FakeRouter) -> None:
    get(PLAN, QUERY)
    cached = get(PLAN, QUERY).json()["data"]
    other_vehicle = get(PLAN, {**QUERY, "mpg": "8"}).json()["data"]

    assert cached["meta"] == {**cached["meta"], "cached": True, "external_calls": 0}
    assert other_vehicle["meta"]["external_calls"] == 0  # the route is reused
    assert loaded.calls == 1


def test_identical_concurrent_requests_share_one_routing_call(loaded: FakeRouter) -> None:
    original = loaded.route

    async def slow(*args: Any) -> Any:
        await asyncio.sleep(0.05)
        return await original(*args)

    setattr(loaded, "route", slow)  # noqa: B010

    async def burst() -> list[Any]:
        client = AsyncClient()
        return await asyncio.gather(*(client.get(PLAN, QUERY) for _ in range(5)))

    assert {r.status_code for r in asyncio.run(burst())} == {200}
    assert loaded.calls == 1


@pytest.mark.parametrize(
    ("params", "status", "code"),
    [
        ({"start": "Startville, TX"}, 400, "INVALID_REQUEST"),
        ({**QUERY, "mpg": "0"}, 400, "INVALID_REQUEST"),
        ({**QUERY, "range_miles": "5000"}, 400, "INVALID_REQUEST"),
        ({**QUERY, "start": "Nowhere, TX"}, 400, "LOCATION_NOT_FOUND"),
        ({**QUERY, "start": "Startville"}, 400, "LOCATION_AMBIGUOUS"),
        ({**QUERY, "start": "Toronto, ON"}, 400, "LOCATION_OUTSIDE_USA"),
        ({**QUERY, "range_miles": "100"}, 422, "NO_STATION_IN_RANGE"),
    ],
)
def test_error_envelope(loaded: FakeRouter, params: dict[str, str], status: int, code: str) -> None:
    response = get(PLAN, params)
    assert (response.status_code, response.json()["status"]) == (status, code)


@pytest.mark.parametrize(
    ("error", "status"), [(RoutingUnavailableError("down"), 502), (NoRouteError("none"), 422)]
)
def test_routing_failures(loaded: FakeRouter, error: Exception, status: int) -> None:
    loaded.error = error
    assert get(PLAN, QUERY).status_code == status


def test_every_error_has_an_http_status() -> None:
    assert {AppError, *AppError.__subclasses__()} == set(HTTP_STATUS)


def test_unexpected_error_hides_details(loaded: FakeRouter) -> None:
    loaded.error = RuntimeError("secret detail")
    response = get(PLAN, QUERY)
    assert response.status_code == 500
    assert "secret" not in response.content.decode()


def test_corridor_widens_when_the_narrow_one_has_a_gap(loaded: FakeRouter) -> None:
    # 35.2 degrees is about 14 miles north of the route.
    runtime.index = StationIndex([station(1, -100.0, "3"), station(2, -94.0, "3", latitude=35.2)])
    data = get(PLAN, QUERY).json()["data"]
    assert data["corridor_miles"] == 25.0


def test_price_is_estimated_when_no_station_is_near_the_start(loaded: FakeRouter) -> None:
    runtime.index = StationIndex([station(1, -99.0, "3"), station(2, -93.0, "3")])
    assert get(PLAN, QUERY).json()["data"]["start_price_estimated"] is True


MAP = "/api/route/get-map"


def test_map_page_draws_the_plan_with_one_routing_call(loaded: FakeRouter) -> None:
    response = get(MAP, QUERY)
    assert response.status_code == 200
    assert b"leaflet" in response.content
    assert b'"station_name": "Station 2"' in response.content
    assert loaded.calls == 1


def test_map_page_allows_only_its_own_scripts_and_styles(loaded: FakeRouter) -> None:
    response = get(MAP, QUERY)
    policy = response.headers["Content-Security-Policy"]
    nonce = policy.split("script-src 'nonce-")[1].split("'")[0]
    assert "unsafe" not in policy
    # The two Leaflet files, the page's style and its script.
    assert response.content.count(f'nonce="{nonce}"'.encode()) == 4


@pytest.mark.parametrize(
    "params", [{}, {**QUERY, "start": "Nowhere, TX"}, {**QUERY, "range_miles": "100"}]
)
def test_map_page_errors_match_the_plan(loaded: FakeRouter, params: dict[str, str]) -> None:
    plan, page = get(PLAN, params), get(MAP, params)
    assert page.status_code == plan.status_code != 200
    assert page.json() == plan.json()


def test_post_is_not_allowed(loaded: FakeRouter) -> None:
    async def call() -> Any:
        return await AsyncClient().post(PLAN)

    assert asyncio.run(call()).status_code == 405


@override_settings(RATE_LIMIT_PER_MINUTE=2)
def test_rate_limit(loaded: FakeRouter) -> None:
    statuses = [get(PLAN, QUERY).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]


def test_stop_cost_comes_from_settings_not_the_request(loaded: FakeRouter) -> None:
    runtime.index = StationIndex([station(1, -100.0, "4"), station(2, -99.0, "3.95")])
    params = {**QUERY, "range_miles": "1000", "stop_cost": "0"}

    with override_settings(STOP_COST=Decimal(0)):
        cheapest = get(PLAN, params).json()["data"]
    fewest = get(PLAN, params).json()["data"]

    assert len(cheapest["stops"]) == 2
    assert len(fewest["stops"]) == 1
    # A new setting must not be answered from a plan cached under the old one.
    assert fewest["meta"]["cached"] is False


@pytest.mark.parametrize("path", ["/healthz/live", "/healthz/ready", "/metrics"])
def test_probes_and_metrics_only_answer_get(client: Client, path: str) -> None:
    assert client.post(path).status_code == 405


def test_a_cached_route_serves_another_plan_without_a_routing_call(loaded: FakeRouter) -> None:
    first = get(PLAN, QUERY).json()["data"]
    second = get(PLAN, {**QUERY, "mpg": "8"}).json()["data"]

    assert loaded.calls == 1
    assert (second["meta"]["external_calls"], second["meta"]["cached"]) == (0, False)
    assert second["route"] == first["route"]
