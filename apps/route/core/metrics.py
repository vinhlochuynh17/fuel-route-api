"""Prometheus metrics of trip planning and price data."""

import time
from collections.abc import Iterator
from contextlib import contextmanager

from prometheus_client import Counter, Gauge, Histogram

STEP_SECONDS = Histogram("plan_step_duration_seconds", "Latency per planning step", ["step"])
ROUTING_REQUESTS = Counter("routing_requests_total", "Routing engine calls", ["outcome"])
STATIONS_LOADED = Gauge("stations_loaded", "Stations in the in-memory index")
SNAPSHOT_LOADED_AT = Gauge(
    "station_snapshot_loaded_timestamp_seconds", "When the station snapshot was last refreshed"
)
PRICES_UPDATED_AT = Gauge(
    "station_prices_updated_timestamp_seconds", "When the newest price was loaded"
)


@contextmanager
def timed(step: str, timings: dict[str, float]) -> Iterator[None]:
    """Record one planning step, in the response and in the metrics."""
    began = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - began
        timings[step] = round(elapsed * 1000, 2)
        STEP_SECONDS.labels(step).observe(elapsed)
