from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import pytest
from django.conf import settings

from apps.route.domain.errors import (
    LocationAmbiguousError,
    LocationNotFoundError,
    LocationOutsideUsaError,
)
from apps.route.domain.geocoding import resolve
from apps.route.domain.trip import plan_fuel, tank_candidates
from apps.station.stations import StationIndex
from common.geo.geometry import Point, decode_polyline6, distance_miles, resample
from common.geo.places import Places, normalize_name
from tests.conftest import FINISH, START, encode_polyline6, station


@pytest.fixture(scope="module")
def real_places() -> Places:
    return Places.load(Path(settings.PLACES_FILE))


def test_polyline_round_trip() -> None:
    points = [Point(35.0, -100.0), Point(35.123456, -99.5)]
    assert decode_polyline6(encode_polyline6(points)) == points


def test_a_cut_off_polyline_is_rejected() -> None:
    encoded = encode_polyline6([Point(35.0, -100.0)])
    with pytest.raises(ValueError):
        decode_polyline6(encoded[:-1])


def test_resample_fills_long_segments_and_scales_to_routed_distance() -> None:
    samples = resample([START, FINISH], 700.0)
    miles = [mile for mile, _ in samples]
    assert miles[0] == 0 and miles[-1] == pytest.approx(700)
    assert max(b - a for a, b in pairwise(miles)) <= 1.0001


def test_distance_between_new_york_and_los_angeles() -> None:
    assert distance_miles(Point(40.71, -74.01), Point(34.05, -118.24)) == pytest.approx(2446, abs=5)


def test_station_index_returns_only_stations_near_the_route() -> None:
    index = StationIndex([station(1, -95.0, "3"), station(2, -95.0, "3", latitude=36.0)])
    found = index.along(resample([START, FINISH], 679.0), 10.0)
    assert [s.public_id for _, s in found] == [1]
    assert found[0][0] == pytest.approx(283, abs=3)


def test_price_change_changes_the_version() -> None:
    assert StationIndex([station(1, -95.0, "3")]).version != (
        StationIndex([station(1, -95.0, "3.1")]).version
    )


def test_first_tank_uses_the_cheapest_station_near_the_start() -> None:
    index = StationIndex([station(1, -100.0, "3.5"), station(2, -99.9, "3.1")])
    plan = plan_fuel(
        resample([START, FINISH], 679.0),
        400.0,
        index,
        range_miles=500,
        mpg=Decimal(10),
        stop_cost=Decimal(5),
    )
    assert [stop.station.public_id for stop in plan.stops] == [2]
    assert (plan.total_gallons, plan.total_cost) == (Decimal("40.000"), Decimal("124.00"))
    assert plan.start_price_estimated is False


def test_a_trip_of_no_distance_costs_nothing() -> None:
    plan = plan_fuel(
        [(0.0, START)],
        0.0,
        StationIndex([]),
        range_miles=500,
        mpg=Decimal(10),
        stop_cost=Decimal(5),
    )
    assert (plan.stops, plan.total_cost) == ([], Decimal("0.00"))


@pytest.mark.parametrize("raw", ["St. Louis", "saint louis", "ST LOUIS"])
def test_names_are_normalised(raw: str) -> None:
    assert normalize_name(raw) == "saint louis"


@pytest.mark.parametrize(
    "text",
    ["Chicago, IL", "Chicago, Illinois", "chicago , il, USA", "41.85,-87.65", "St. Louis, MO"],
)
def test_resolves_us_locations(real_places: Places, text: str) -> None:
    assert real_places.is_near_usa(resolve(text, real_places))


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("Chicago", LocationAmbiguousError),
        ("Toronto, ON", LocationOutsideUsaError),
        ("48.85,2.35", LocationOutsideUsaError),
        ("Chicago, ZZ", LocationNotFoundError),
        ("Qqqqzzz, IL", LocationNotFoundError),
    ],
)
def test_rejects_bad_locations(real_places: Places, text: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        resolve(text, real_places)


@pytest.mark.parametrize(
    "text",
    [
        "New York, NY",
        "Los Angeles, CA",
        "Chicago, IL",
        "Houston, TX",
        "Phoenix, AZ",
        "Philadelphia, PA",
        "San Antonio, TX",
        "San Diego, CA",
        "Dallas, TX",
        "Jacksonville, FL",
        "Austin, TX",
        "Fort Worth, TX",
        "San Jose, CA",
        "Columbus, OH",
        "Charlotte, NC",
        "Indianapolis, IN",
        "San Francisco, CA",
        "Seattle, WA",
        "Denver, CO",
        "Washington, DC",
        "Boston, MA",
        "El Paso, TX",
        "Nashville, TN",
        "Detroit, MI",
        "Oklahoma City, OK",
        "Portland, OR",
        "Las Vegas, NV",
        "Memphis, TN",
        "Louisville, KY",
        "Baltimore, MD",
        "Milwaukee, WI",
        "Albuquerque, NM",
        "Kansas City, MO",
        "Atlanta, GA",
        "Miami, FL",
        "Omaha, NE",
        "Minneapolis, MN",
        "New Orleans, LA",
        "Salt Lake City, UT",
        "Boise, ID",
        "Fargo, ND",
        "Billings, MT",
        "Sioux Falls, SD",
        "Anchorage, AK",
        "Burlington, VT",
        "Portland, ME",
    ],
)
def test_major_cities_are_found(real_places: Places, text: str) -> None:
    resolve(text, real_places)


def test_only_the_cheapest_station_at_a_route_mile_is_a_candidate() -> None:
    cheap, dear, later = (
        station(1, -99.0, "3.00"),
        station(2, -99.0, "3.50"),
        station(3, -98.0, "4"),
    )
    origin, candidates = tank_candidates([(50.0, cheap), (50.0, dear), (60.0, later)])
    assert origin.key == 1
    assert [(c.mile, c.key) for c in candidates] == [(0.0, 1), (50.0, 1), (60.0, 3)]
