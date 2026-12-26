"""Choose where to buy fuel, at the lowest total cost.

Pure functions: no Django, no I/O. The tank starts empty and partial fills are allowed.

Dynamic programming over purchase stops. For any fixed set of stops, a cheapest plan either
fills the tank at a stop or buys just enough to reach the next one empty. So the fuel on
arrival is always zero or "full tank minus the last leg", which keeps the states few.
"""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import accumulate

_EPSILON = 1e-9


@dataclass(frozen=True, slots=True)
class Candidate:
    mile: float
    price: Decimal
    key: int


@dataclass(frozen=True, slots=True)
class Purchase:
    candidate: Candidate
    miles: float
    """Fuel bought, expressed as the distance it covers."""


class NoStationInRangeError(Exception):
    def __init__(self, mile: float) -> None:
        super().__init__(f"No station within range after mile {mile:.0f}")
        self.mile = mile


# A way of arriving at a station: (cost, previous station index, fuel on arrival there, miles
# of fuel bought there). Plain tuples, because one long trip creates tens of thousands.
_State = tuple[float, int, float, float]
_START: _State = (0.0, -1, 0.0, 0.0)


def plan_purchases(
    candidates: Sequence[Candidate],
    total_miles: float,
    range_miles: float,
    stop_penalty: float = 0.0,
) -> list[Purchase]:
    """Cheapest plan. `candidates` are sorted by mile and the first one is at mile 0.

    Minimises the sum of price times miles bought, plus `stop_penalty` for every stop.
    """
    if total_miles <= 0:
        return []
    if not candidates or candidates[0].mile > _EPSILON:
        raise NoStationInRangeError(0.0)

    # A tiny extra charge makes equal-cost plans prefer fewer stops.
    penalty = stop_penalty + 1e-6
    arrivals: list[dict[float, _State]] = [{} for _ in candidates]
    # Any station at mile 0 can be the first stop.
    for index, candidate in enumerate(candidates):
        if candidate.mile <= _EPSILON:
            arrivals[index][0.0] = _START
    finish: _State | None = None
    farthest = 0.0
    miles = [candidate.mile for candidate in candidates]

    for index, here in enumerate(candidates):
        if not arrivals[index] or here.mile >= total_miles:
            continue
        farthest = here.mile
        price = float(here.price)

        # Fuel on arrival, ascending, each with the best (cost - value of that fuel) so far.
        known = arrivals[index]
        fuels = sorted(known)
        # On equal value `min` keeps the pair with less fuel, which came first.
        best = list(accumulate(((known[fuel][0] - fuel * price, fuel) for fuel in fuels), min))

        to_end = total_miles - here.mile
        usable = bisect_left(fuels, to_end - _EPSILON)
        if to_end <= range_miles + _EPSILON and usable:
            value, fuel = best[usable - 1]
            cost = value + penalty + to_end * price
            if finish is None or cost < finish[0]:
                finish = (cost, index, fuel, to_end - fuel)

        fill_value, fill_fuel = best[-1]
        fill_cost = fill_value + penalty + range_miles * price
        for ahead in range(index + 1, len(candidates)):
            mile = miles[ahead]
            distance = mile - here.mile
            if distance > range_miles + _EPSILON or mile >= total_miles:
                break
            states = arrivals[ahead]
            # Buy just enough and arrive empty.
            usable = bisect_left(fuels, distance - _EPSILON)
            if usable:
                value, fuel = best[usable - 1]
                cost = value + penalty + distance * price
                current = states.get(0.0)
                if current is None or cost < current[0]:
                    states[0.0] = (cost, index, fuel, distance - fuel)
            # Fill the tank.
            if fill_fuel < range_miles:
                left = range_miles - distance if distance < range_miles else 0.0
                current = states.get(left)
                if current is None or fill_cost < current[0]:
                    states[left] = (fill_cost, index, fill_fuel, range_miles - fill_fuel)

    if finish is None:
        raise NoStationInRangeError(farthest)

    purchases: list[Purchase] = []
    state = finish
    while state[1] >= 0:
        _, index, fuel, bought = state
        purchases.append(Purchase(candidates[index], bought))
        state = arrivals[index][fuel]
    return purchases[::-1]
