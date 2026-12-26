"""Load the price file: keep US stations, one record per station, add coordinates."""

import csv
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings

from apps.station.repository import replace_stations
from apps.station.stations import StationRecord
from common.geo.places import STATE_CODES, Places

# Column limits of station_tab.
_MAX_ID = 2**31 - 1
_MAX_PRICE = Decimal(1000)
_MAX_NAME, _MAX_ADDRESS, _MAX_CITY = 100, 150, 100


@dataclass(frozen=True, slots=True)
class _Row:
    public_id: int
    station_name: str
    street_address: str
    city: str
    state_code: str
    price: Decimal


@dataclass(slots=True)
class PriceFile:
    stations: list[StationRecord] = field(default_factory=list)
    invalid_rows: int = 0
    non_us_rows: int = 0
    unmatched_rows: int = 0
    unmatched_places: set[str] = field(default_factory=set)


def _parse(raw: dict[str, str]) -> _Row:
    row = _Row(
        public_id=int(raw["OPIS Truckstop ID"]),
        station_name=raw["Truckstop Name"].strip(),
        street_address=raw["Address"].strip(),
        city=raw["City"].strip(),
        state_code=raw["State"].strip(),
        price=Decimal(raw["Retail Price"]),
    )
    fits = (
        0 < row.public_id <= _MAX_ID
        and row.price.is_finite()
        and 0 < row.price < _MAX_PRICE
        and len(row.station_name) <= _MAX_NAME
        and len(row.street_address) <= _MAX_ADDRESS
        and len(row.city) <= _MAX_CITY
    )
    if not fits:
        raise ValueError("value out of range")
    return row


def load_prices(path: Path) -> PriceFile:
    """Replace the stations with those in the file. A file with none changes nothing."""
    places = Places.load(settings.PLACES_FILE)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        result = read_price_file(handle, places)
    if result.stations:
        replace_stations(result.stations)
    return result


def read_price_file(lines: Iterable[str], places: Places) -> PriceFile:
    result = PriceFile()
    grouped: defaultdict[int, list[_Row]] = defaultdict(list)
    for raw in csv.DictReader(lines):
        try:
            row = _parse(raw)
        except AttributeError, KeyError, TypeError, ValueError, InvalidOperation:
            result.invalid_rows += 1
            continue
        if row.state_code in STATE_CODES:
            grouped[row.public_id].append(row)
        else:
            result.non_us_rows += 1

    for public_id, rows in grouped.items():
        first = rows[0]
        point = places.find(first.city, first.state_code)
        if point is None:
            result.unmatched_rows += len(rows)
            result.unmatched_places.add(f"{first.city}, {first.state_code}")
            continue
        # Repeated rows carry different prices and no timestamp: take the median.
        price = statistics.median(row.price for row in rows)
        result.stations.append(
            StationRecord(
                public_id=public_id,
                station_name=first.station_name,
                street_address=first.street_address,
                city=first.city,
                state_code=first.state_code,
                point=point,
                price=price.quantize(Decimal("0.00000001")),
            )
        )
    return result
