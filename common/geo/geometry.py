"""Points and geometry on the route line."""

import math
from dataclasses import dataclass
from itertools import pairwise

EARTH_RADIUS_MILES = 3958.8


@dataclass(frozen=True, slots=True)
class Point:
    latitude: float
    longitude: float


def distance_miles(a: Point, b: Point) -> float:
    """Haversine distance."""
    lat_a, lat_b = math.radians(a.latitude), math.radians(b.latitude)
    half_lat = (lat_b - lat_a) / 2
    half_lon = math.radians(b.longitude - a.longitude) / 2
    chord = math.sin(half_lat) ** 2 + math.cos(lat_a) * math.cos(lat_b) * math.sin(half_lon) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(chord))


def grid_cell(point: Point, degrees: float) -> tuple[int, int]:
    """Row and column of a point on a grid with square cells of `degrees`."""
    return math.floor(point.latitude / degrees), math.floor(point.longitude / degrees)


def decode_polyline6(encoded: str) -> list[Point]:
    """Decode an encoded polyline with six decimal places."""
    points: list[Point] = []
    index = latitude = longitude = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = value = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                value |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(value >> 1) if value & 1 else value >> 1)
        latitude += deltas[0]
        longitude += deltas[1]
        points.append(Point(latitude / 1e6, longitude / 1e6))
    return points


def resample(
    points: list[Point], total_miles: float, step: float = 1.0
) -> list[tuple[float, Point]]:
    """Return (route mile, point) about every `step` miles, ends included.

    Miles are scaled so the last one equals the routed distance.
    """
    if not points:
        return []
    cumulative = [0.0]
    for a, b in pairwise(points):
        cumulative.append(cumulative[-1] + distance_miles(a, b))
    scale = total_miles / cumulative[-1] if cumulative[-1] else 0.0

    samples = [(0.0, points[0])]
    for (a, start), (b, end) in pairwise(zip(points, cumulative, strict=True)):
        first_mile, last_mile = start * scale, end * scale
        # Long straight segments need points in between, or stations are missed.
        while samples[-1][0] + step <= last_mile:
            mile = samples[-1][0] + step
            share = (mile - first_mile) / (last_mile - first_mile)
            between = Point(
                a.latitude + share * (b.latitude - a.latitude),
                a.longitude + share * (b.longitude - a.longitude),
            )
            samples.append((mile, between))
    if samples[-1][0] < total_miles:
        samples.append((total_miles, points[-1]))
    return samples
