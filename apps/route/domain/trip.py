"""Turn a route and a price snapshot into fuel stops and their cost."""

from dataclasses import dataclass
from decimal import Decimal

from apps.route.domain.errors import NoStationError
from apps.route.domain.optimizer import Candidate, NoStationInRangeError, Purchase, plan_purchases
from apps.station.stations import Station, StationIndex
from common.geo.geometry import Point

# Station positions are city centres, so plan with a margin below the real range.
RANGE_MARGIN = 0.96
# Search close to the route first, and wider only if that leaves a gap.
CORRIDOR_MILES = (10, 25)
START_AREA_MILES = 10.0


@dataclass(frozen=True, slots=True)
class Stop:
    station: Station
    route_mile: float
    gallons: Decimal
    cost: Decimal


@dataclass(frozen=True, slots=True)
class FuelPlan:
    stops: list[Stop]
    total_gallons: Decimal
    total_cost: Decimal
    corridor_miles: int
    start_price_estimated: bool


@dataclass(frozen=True, slots=True)
class _Selection:
    purchases: list[Purchase]
    corridor_miles: int
    start_price_estimated: bool


def plan_fuel(
    samples: list[tuple[float, Point]],
    total_miles: float,
    index: StationIndex,
    *,
    range_miles: int,
    mpg: Decimal,
    stop_cost: Decimal,
) -> FuelPlan:
    """Fuel stops for a route given as (route mile, point) samples."""
    selection = _select(
        samples,
        total_miles,
        index,
        usable_range=range_miles * RANGE_MARGIN,
        # The optimizer works in price times miles, so convert dollars with mpg.
        stop_penalty=float(stop_cost * mpg),
    )
    stops = price_stops(selection.purchases, index, mpg)
    return FuelPlan(
        stops=stops,
        total_gallons=sum((stop.gallons for stop in stops), Decimal("0.000")),
        total_cost=sum((stop.cost for stop in stops), Decimal("0.00")),
        corridor_miles=selection.corridor_miles,
        start_price_estimated=selection.start_price_estimated,
    )


def price_stops(purchases: list[Purchase], index: StationIndex, mpg: Decimal) -> list[Stop]:
    """Gallons and money for each purchase, rounded as they are reported."""
    return [
        _price_stop(purchase, index.stations[purchase.candidate.key], mpg) for purchase in purchases
    ]


def _price_stop(purchase: Purchase, station: Station, mpg: Decimal) -> Stop:
    gallons = (Decimal(str(purchase.miles)) / mpg).quantize(Decimal("0.001"))
    cost = (gallons * station.price).quantize(Decimal("0.01"))
    return Stop(station, purchase.candidate.mile, gallons, cost)


def tank_candidates(found: list[tuple[float, Station]]) -> tuple[Candidate, list[Candidate]]:
    """The station that prices the first tank, and the candidates for the optimizer.

    The first tank is bought near the start, or priced at the first station met.
    `found` is sorted by mile and then price, as `StationIndex.along` returns it.
    """
    stations = [Candidate(mile, station.price, station.public_id) for mile, station in found]
    near_start = [c for c in stations if c.mile <= START_AREA_MILES]
    origin = min(near_start, key=lambda c: c.price) if near_start else stations[0]
    # The optimizer sees only route miles, so at each mile only the cheapest station can
    # matter. It comes first, and dropping the rest halves the work.
    later: dict[float, Candidate] = {}
    for candidate in stations:
        if candidate.mile > START_AREA_MILES:
            later.setdefault(candidate.mile, candidate)
    return origin, [Candidate(0.0, origin.price, origin.key), *later.values()]


def _select(
    samples: list[tuple[float, Point]],
    total_miles: float,
    index: StationIndex,
    *,
    usable_range: float,
    stop_penalty: float,
) -> _Selection:
    if total_miles <= 0:
        return _Selection([], CORRIDOR_MILES[0], start_price_estimated=False)

    reached = 0.0
    for corridor in CORRIDOR_MILES:
        found = index.along(samples, corridor)
        if not found:
            continue
        origin, candidates = tank_candidates(found)
        estimated = origin.mile > START_AREA_MILES
        if estimated and origin.mile > usable_range:
            continue
        try:
            purchases = plan_purchases(candidates, total_miles, usable_range, stop_penalty)
        except NoStationInRangeError as error:
            reached = error.mile
            continue
        return _Selection(purchases, corridor, start_price_estimated=estimated)
    raise NoStationError(f"No reachable station after mile {reached:.0f}")
