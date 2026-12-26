"""Routing client, cache failures, health probes and the ASGI lifespan."""

import asyncio
import json
import logging
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from django.core.cache import cache as django_cache
from django.test import AsyncClient

from apps.route.core.runtime import Lifespan, runtime
from apps.route.domain.errors import NoRouteError, RoutingUnavailableError
from apps.route.integrations.routing import OsrmRouter, Route
from apps.station.repository import Snapshot
from apps.station.stations import StationIndex
from common import cache
from common.observability import JsonFormatter
from tests.conftest import FINISH, START, FakeRouter

OK = {"code": "Ok", "routes": [{"distance": 160934.4, "geometry": "abc"}]}


def run_route(handler: Any, times: int = 1) -> tuple[list[Any], int]:
    calls = 0

    def counting(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return handler(request)  # type: ignore[no-any-return]

    async def go() -> list[Any]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(counting)) as client:
            router = OsrmRouter(client, "http://osrm")
            results: list[Any] = []
            for _ in range(times):
                try:
                    results.append(await router.route(START, FINISH))
                except (RoutingUnavailableError, NoRouteError) as error:
                    results.append(error)
            return results

    return asyncio.run(go()), calls


def test_converts_meters_to_miles_with_one_call() -> None:
    results, calls = run_route(lambda _: httpx.Response(200, json=OK))
    assert results == [Route(100.0, "abc")]
    assert calls == 1


def test_retries_once_then_fails() -> None:
    results, calls = run_route(lambda _: httpx.Response(503))
    assert isinstance(results[0], RoutingUnavailableError)
    assert calls == 2


def test_no_route_is_not_retried() -> None:
    results, calls = run_route(lambda _: httpx.Response(400, json={"code": "NoRoute"}))
    assert isinstance(results[0], NoRouteError)
    assert calls == 1


def test_circuit_opens_after_repeated_failures() -> None:
    results, calls = run_route(lambda _: httpx.Response(200, content=b"not json"), times=7)
    assert all(isinstance(r, RoutingUnavailableError) for r in results)
    assert calls == 10  # five failing requests, two attempts each, then none


def test_a_busy_connection_pool_does_not_open_the_circuit() -> None:
    def busy(request: httpx.Request) -> httpx.Response:
        raise httpx.PoolTimeout("no free connection", request=request)

    results, calls = run_route(busy, times=7)
    assert all(isinstance(r, RoutingUnavailableError) for r in results)
    assert calls == 7  # one attempt each, and the circuit stays closed


def test_refresh_keeps_the_last_snapshot_when_the_table_is_empty(loaded: FakeRouter) -> None:
    empty = Snapshot(StationIndex([]), 0)
    with patch("apps.route.core.runtime.refresh_snapshot", return_value=empty):
        asyncio.run(runtime.refresh())
    assert len(runtime.index) == 3


def test_refresh_reports_the_age_of_the_snapshot_and_prices(loaded: FakeRouter) -> None:
    fresh = Snapshot(runtime.index, 1_700_000_000_000)
    with patch("apps.route.core.runtime.refresh_snapshot", return_value=fresh):
        asyncio.run(runtime.refresh())
    metrics = get("/metrics").content.decode()
    assert "station_prices_updated_timestamp_seconds 1.7e+09" in metrics
    assert "station_snapshot_loaded_timestamp_seconds" in metrics


def test_cache_outage_does_not_fail_reads_or_writes() -> None:
    broken = AsyncMock(side_effect=ConnectionError)

    async def go() -> Any:
        with patch.object(django_cache, "aget", broken), patch.object(django_cache, "aset", broken):
            await cache.write("k", 1, 1)
            return await cache.read("plan", "k")

    assert asyncio.run(go()) is None


def get(path: str) -> Any:
    async def call() -> Any:
        return await AsyncClient().get(path)

    return asyncio.run(call())


def test_live_and_ready(loaded: FakeRouter) -> None:
    assert get("/healthz/live").status_code == 200
    assert get("/healthz/ready").json() == {"status": "OK", "data": {"stations": 3}}


@pytest.mark.django_db(transaction=True)
def test_not_ready_without_stations() -> None:
    assert get("/healthz/ready").status_code == 503
    assert get("/api/route/get-plan?start=Chicago,IL&finish=Denver,CO").status_code == 503


def test_metrics_are_exposed(loaded: FakeRouter) -> None:
    get("/healthz/live")
    assert b"http_requests_total" in get("/metrics").content


def test_lifespan_starts_and_stops_the_runtime(loaded: FakeRouter) -> None:
    sent: list[str] = []
    messages = iter([{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}])

    async def receive() -> dict[str, str]:
        return next(messages)

    async def send(message: dict[str, str]) -> None:
        sent.append(message["type"])

    asyncio.run(Lifespan(AsyncMock())({"type": "lifespan"}, receive, send))

    assert sent == ["lifespan.startup.complete", "lifespan.shutdown.complete"]
    assert runtime.ready


def test_logs_are_json_with_a_request_id() -> None:
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "hello %s", ("there",), None)
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == "hello there"
    assert entry["request_id"] == "-"
