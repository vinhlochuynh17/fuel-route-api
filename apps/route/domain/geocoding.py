"""Turn user input into a point, without any network call."""

import re

from apps.route.domain.errors import (
    LocationAmbiguousError,
    LocationNotFoundError,
    LocationOutsideUsaError,
)
from common.geo.geometry import Point
from common.geo.places import STATE_CODES, STATES, Places

_COORDINATES = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
_CANADA = frozenset(["AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"])


def resolve(text: str, places: Places) -> Point:
    """Accept `City, ST`, `City, State name` or `lat,lon`."""
    if match := _COORDINATES.match(text):
        point = Point(float(match[1]), float(match[2]))
        if abs(point.latitude) > 90 or not places.is_near_usa(point):
            raise LocationOutsideUsaError(f"'{text}' is outside the USA")
        return point

    parts = [part.strip() for part in text.split(",") if part.strip()]
    if len(parts) > 1 and parts[-1].upper() in {"USA", "US"}:
        parts.pop()
    if len(parts) != 2:
        raise LocationAmbiguousError(f"'{text}' needs the form 'City, ST'")

    city, state_text = parts
    state = STATES.get(state_text.lower(), state_text.upper())
    if state in _CANADA:
        raise LocationOutsideUsaError(f"'{text}' is outside the USA")
    if state not in STATE_CODES:
        raise LocationNotFoundError(f"Unknown state '{state_text}'")
    found = places.find(city, state)
    if found is None:
        raise LocationNotFoundError(f"Unknown place '{city}, {state}'")
    return found
