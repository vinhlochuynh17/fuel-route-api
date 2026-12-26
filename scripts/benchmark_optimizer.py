"""Compare the optimizer with simpler algorithms on saved routes. Needs no network or database.

Usage: python scripts/benchmark_optimizer.py [--profile]
"""

import gzip
import json
import os
import statistics
import sys
import time
from collections.abc import Callable
from decimal import Decimal
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_ALLOW_INSECURE_KEY", "true")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from pyinstrument import Profiler  # noqa: E402

from apps.route.domain.optimizer import Candidate, Purchase, plan_purchases  # noqa: E402
from apps.route.domain.trip import (  # noqa: E402
    CORRIDOR_MILES,
    RANGE_MARGIN,
    price_stops,
    tank_candidates,
)
from apps.station.load_prices import read_price_file  # noqa: E402
from apps.station.stations import Station, StationIndex  # noqa: E402
from common.geo.geometry import Point, decode_polyline6, resample  # noqa: E402
from common.geo.places import Places  # noqa: E402

ROUTES = ROOT / "scripts" / "benchmark_routes.json.gz"
PRICES = ROOT / "data" / "fuel-prices.csv"
RANGE = 500 * RANGE_MARGIN
MPG = Decimal(10)
STOP_COST = Decimal(5)
RUNS = 9
_EPSILON = 1e-9

Algorithm = Callable[[list[Candidate], float], list[Purchase]]


def dynamic_programming(stop_cost: Decimal) -> Algorithm:
    penalty = float(stop_cost * MPG)
    return lambda candidates, total: plan_purchases(candidates, total, RANGE, penalty)


def greedy(candidates: list[Candidate], total: float) -> list[Purchase]:
    """Buy just enough to reach a cheaper station; otherwise fill up and go to the cheapest."""
    purchases: list[Purchase] = []
    at, fuel = 0, 0.0
    while True:
        here = candidates[at]
        reach = _reachable(candidates, at, total)
        target = next((i for i in reach if candidates[i].price < here.price), None)
        if target is not None:
            need = candidates[target].mile - here.mile
        elif total - here.mile <= RANGE + _EPSILON:
            need = total - here.mile
        else:
            need, target = RANGE, _cheapest(candidates, reach)
        if need - fuel > _EPSILON:
            purchases.append(Purchase(here, need - fuel))
            fuel = need
        if target is None:
            return purchases
        fuel -= candidates[target].mile - here.mile
        at = target


def cheapest_in_range(candidates: list[Candidate], total: float) -> list[Purchase]:
    """Fill up and drive to the cheapest station in range, without looking further."""
    purchases: list[Purchase] = []
    at, fuel = 0, 0.0
    while True:
        here = candidates[at]
        need = min(RANGE, total - here.mile)
        if need - fuel > _EPSILON:
            purchases.append(Purchase(here, need - fuel))
            fuel = need
        if total - here.mile <= RANGE + _EPSILON:
            return purchases
        target = _cheapest(candidates, _reachable(candidates, at, total))
        fuel -= candidates[target].mile - here.mile
        at = target


def _reachable(candidates: list[Candidate], at: int, total: float) -> list[int]:
    here = candidates[at].mile
    return [
        i
        for i in range(at + 1, len(candidates))
        if candidates[i].mile - here <= RANGE + _EPSILON and candidates[i].mile < total
    ]


def _cheapest(candidates: list[Candidate], indexes: list[int]) -> int:
    return min(indexes, key=lambda i: (candidates[i].price, -candidates[i].mile))


ALGORITHMS: dict[str, Algorithm] = {
    "Dynamic programming, $5 per stop": dynamic_programming(STOP_COST),
    "Dynamic programming, $0 per stop": dynamic_programming(Decimal(0)),
    "Greedy with look-ahead": greedy,
    "Cheapest station in range": cheapest_in_range,
}


def timed[T](work: Callable[[], T]) -> tuple[T, float]:
    """The result and the median time in milliseconds."""
    times = []
    for _ in range(RUNS):
        began = time.perf_counter()
        result = work()
        times.append((time.perf_counter() - began) * 1000)
    return result, statistics.median(times)


def plan_samples(polyline: str, total: float) -> list[tuple[float, Point]]:
    return resample(decode_polyline6(polyline), total)


def load_index() -> StationIndex:
    with PRICES.open(encoding="utf-8-sig", newline="") as handle:
        records = read_price_file(handle, Places.load(settings.PLACES_FILE)).stations
    return StationIndex(
        Station(r.public_id, r.station_name, r.city, r.state_code, r.point, r.price)
        for r in records
    )


def main(profile: bool) -> None:
    index = load_index()
    with gzip.open(ROUTES, "rt", encoding="utf-8") as handle:
        routes = json.load(handle)
    profiler = Profiler(interval=0.0001)

    for name, route in routes.items():
        total = route["miles"]
        samples, decode_ms = timed(partial(plan_samples, route["polyline"], total))
        found, search_ms = timed(partial(index.along, samples, CORRIDOR_MILES[0]))
        _, candidates = tank_candidates(found)
        print(f"\n{name}: {total:,.0f} miles, {len(candidates)} candidate stations")
        print(f"  decode and resample {decode_ms:.0f} ms, station search {search_ms:.0f} ms")
        print(f"  {'Algorithm':34}{'Fuel':>10}{'Stops':>7}{'With stops':>12}{'Time':>10}")
        for label, algorithm in ALGORITHMS.items():
            purchases, ms = timed(partial(algorithm, candidates, total))
            cost = sum((s.cost for s in price_stops(purchases, index, MPG)), Decimal(0))
            with_stops = cost + STOP_COST * len(purchases)
            print(f"  {label:34}{cost:>10}{len(purchases):>7}{with_stops:>12}{ms:>7.2f} ms")
        if profile:
            profiler.start()
            samples = plan_samples(route["polyline"], total)
            _, candidates = tank_candidates(index.along(samples, CORRIDOR_MILES[0]))
            dynamic_programming(STOP_COST)(candidates, total)
            profiler.stop()

    if profile:
        print(profiler.output_text(color=False, show_all=False))


if __name__ == "__main__":
    main("--profile" in sys.argv[1:])
