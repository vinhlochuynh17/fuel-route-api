"""In-memory station index used on the request path."""

import hashlib
import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from common.geo.geometry import MILES_PER_DEGREE_LATITUDE, Point, distance_miles, grid_cell

# At least 11 miles wide up to 50 degrees north, so a 3x3 block covers a 10-mile radius.
_CELL_DEGREES = 0.25


@dataclass(frozen=True, slots=True)
class Station:
    public_id: int
    name: str
    city: str
    state_code: str
    point: Point
    price: Decimal


@dataclass(frozen=True, slots=True)
class StationRecord:
    """Everything a price load stores about a station."""

    public_id: int
    station_name: str
    street_address: str
    city: str
    state_code: str
    point: Point
    price: Decimal


class StationIndex:
    """One price snapshot: stations in a grid, with a version that changes with the prices."""

    def __init__(self, stations: Iterable[Station]) -> None:
        self.stations = {station.public_id: station for station in stations}
        self._grid: defaultdict[tuple[int, int], list[Station]] = defaultdict(list)
        digest = hashlib.sha256()
        for public_id in sorted(self.stations):
            station = self.stations[public_id]
            self._grid[grid_cell(station.point, _CELL_DEGREES)].append(station)
            digest.update(f"{public_id}:{station.price}:{station.point};".encode())
        self.version = digest.hexdigest()[:12]

    def __len__(self) -> int:
        return len(self.stations)

    def along(
        self, samples: Iterable[tuple[float, Point]], radius_miles: float
    ) -> list[tuple[float, Station]]:
        """Stations near the route, each with the route mile of its closest point."""
        closest: dict[int, tuple[float, float]] = {}  # public_id: (distance, route mile)
        reach = max(1, math.ceil(radius_miles / 10))
        offsets = range(-reach, reach + 1)
        # Consecutive samples usually share a cell, so collect each neighbourhood once.
        nearby: dict[tuple[int, int], list[Station]] = {}
        # The north-south gap is never more than the distance: a cheap way to skip most.
        max_degrees = radius_miles / MILES_PER_DEGREE_LATITUDE
        for mile, point in samples:
            cell = grid_cell(point, _CELL_DEGREES)
            if (stations := nearby.get(cell)) is None:
                row, column = cell
                stations = nearby[cell] = [
                    station
                    for d_row in offsets
                    for d_column in offsets
                    for station in self._grid.get((row + d_row, column + d_column), ())
                ]
            latitude = point.latitude
            for station in stations:
                if abs(station.point.latitude - latitude) > max_degrees:
                    continue
                distance = distance_miles(point, station.point)
                if distance <= radius_miles:
                    best = closest.get(station.public_id)
                    if best is None or distance < best[0]:
                        closest[station.public_id] = (distance, mile)
        return sorted(
            ((mile, self.stations[public_id]) for public_id, (_, mile) in closest.items()),
            key=lambda item: (item[0], item[1].price, item[1].public_id),
        )
