"""The optimizer is checked against an exhaustive search on small random routes."""

import random
from decimal import Decimal

import pytest

from apps.route.domain.optimizer import Candidate, NoStationInRangeError, plan_purchases


def exhaustive_cost(
    candidates: list[Candidate], total: int, tank: int, penalty: int = 0
) -> Decimal | None:
    """Dynamic programming over (mile, fuel), trying every amount at every station."""
    prices: dict[int, Decimal] = {}
    for candidate in candidates:
        mile = int(candidate.mile)
        prices[mile] = min(candidate.price, prices.get(mile, candidate.price))
    best: dict[int, Decimal] = {0: Decimal(0)}
    for mile in range(total):
        if mile in prices:
            after = dict(best)  # driving past costs nothing
            for fuel, cost in best.items():
                for amount in range(1, tank - fuel + 1):
                    total_cost = cost + penalty + amount * prices[mile]
                    if fuel + amount not in after or total_cost < after[fuel + amount]:
                        after[fuel + amount] = total_cost
            best = after
        best = {fuel - 1: cost for fuel, cost in best.items() if fuel > 0}
        if not best:
            return None
    return min(best.values())


def planned_cost(
    candidates: list[Candidate], total: int, tank: int, penalty: int = 0
) -> Decimal | None:
    try:
        purchases = plan_purchases(candidates, total, tank, penalty)
    except NoStationInRangeError:
        return None
    assert sum(p.miles for p in purchases) == pytest.approx(total)
    assert all(0 < p.miles <= tank for p in purchases)
    fuel = sum((p.candidate.price * round(p.miles) for p in purchases), Decimal(0))
    return fuel + penalty * len(purchases)


@pytest.mark.parametrize("penalty", [0, 3, 20])
def test_matches_exhaustive_search(penalty: int) -> None:
    rng = random.Random(1)
    solved = unsolved = 0
    for _ in range(2000):
        total, tank = rng.randint(1, 40), rng.randint(1, 15)
        miles = [0] + [rng.randrange(total) for _ in range(rng.randint(0, 12))]
        candidates = [
            Candidate(mile, Decimal(rng.randint(1, 9)), key)
            for key, mile in enumerate(sorted(miles))
        ]
        expected = exhaustive_cost(candidates, total, tank, penalty)
        actual = planned_cost(candidates, total, tank, penalty)
        assert actual == expected, (candidates, total, tank)
        solved += expected is not None
        unsolved += expected is None
    assert solved > 500 and unsolved > 500


def test_buys_only_enough_to_reach_a_cheaper_station() -> None:
    candidates = [Candidate(0, Decimal(4), 1), Candidate(100, Decimal(3), 2)]
    purchases = plan_purchases(candidates, 300, 500)
    assert [(p.candidate.key, p.miles) for p in purchases] == [(1, 100), (2, 200)]


def test_stop_cost_skips_a_stop_that_saves_little() -> None:
    candidates = [Candidate(0, Decimal(4), 1), Candidate(10, Decimal("3.9"), 2)]
    assert [p.candidate.key for p in plan_purchases(candidates, 300, 500)] == [1, 2]
    # The saving is 0.1 x 290 = 29, less than the stop.
    assert [p.candidate.key for p in plan_purchases(candidates, 300, 500, 50)] == [1]


def test_zero_distance_needs_no_fuel() -> None:
    assert plan_purchases([], 0, 500) == []


def test_requires_a_station_at_the_start() -> None:
    with pytest.raises(NoStationInRangeError):
        plan_purchases([Candidate(5, Decimal(3), 1)], 100, 500)


def test_gap_longer_than_range_is_reported() -> None:
    with pytest.raises(NoStationInRangeError) as raised:
        plan_purchases([Candidate(0, Decimal(3), 1), Candidate(100, Decimal(3), 2)], 900, 500)
    assert raised.value.mile == 100
