"""Points and geometry on the route line."""

import math
from dataclasses import dataclass
from itertools import accumulate, pairwise
from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_MILES = 3958.8
MILES_PER_DEGREE_LATITUDE = math.radians(EARTH_RADIUS_MILES)


@dataclass(frozen=True, slots=True)
class Point:
    latitude: float
    longitude: float


def distance_miles(a: Point, b: Point) -> float:
    """Haversine distance."""
    lat_a, lat_b = radians(a.latitude), radians(b.latitude)
    half_lat = (lat_b - lat_a) / 2
    half_lon = radians(b.longitude - a.longitude) / 2
    chord = sin(half_lat) ** 2 + cos(lat_a) * cos(lat_b) * sin(half_lon) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(chord))


def grid_cell(point: Point, degrees: float) -> tuple[int, int]:
    """Row and column of a point on a grid with square cells of `degrees`."""
    return math.floor(point.latitude / degrees), math.floor(point.longitude / degrees)


def decode_polyline6(encoded: str) -> list[Point]:
    """Decode an encoded polyline with six decimal places."""
    # One pass over the bytes: a long route has tens of thousands of points.
    deltas: list[int] = []
    value = shift = 0
    for byte in encoded.encode("ascii"):
        chunk = byte - 63
        value |= (chunk & 0x1F) << shift
        if chunk < 0x20:
            deltas.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
        else:
            shift += 5
    if shift:
        raise ValueError("truncated polyline")
    # Latitude and longitude alternate, each relative to the previous point.
    pairs = zip(accumulate(deltas[::2]), accumulate(deltas[1::2]), strict=True)
    return [Point(latitude / 1e6, longitude / 1e6) for latitude, longitude in pairs]


def resample(
    points: list[Point], total_miles: float, step: float = 1.0
) -> list[tuple[float, Point]]:
    """Return (route mile, point) about every `step` miles, ends included.

    Miles are scaled so the last one equals the routed distance.
    """
    if not points:
        return []
    legs = (distance_miles(a, b) for a, b in pairwise(points))
    cumulative = list(accumulate(legs, initial=0.0))
    scale = total_miles / cumulative[-1] if cumulative[-1] else 0.0

    samples = [(0.0, points[0])]
    mile = step
    for (a, start), (b, end) in pairwise(zip(points, cumulative, strict=True)):
        last_mile = end * scale
        # Long straight segments need points in between, or stations are missed.
        while mile <= last_mile:
            first_mile = start * scale
            share = (mile - first_mile) / (last_mile - first_mile)
            between = Point(
                a.latitude + share * (b.latitude - a.latitude),
                a.longitude + share * (b.longitude - a.longitude),
            )
            samples.append((mile, between))
            mile += step
    if samples[-1][0] < total_miles:
        samples.append((total_miles, points[-1]))
    return samples
