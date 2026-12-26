"""US place names: normalisation and lookup."""

import csv
import gzip
import re
from pathlib import Path

from common.geo.geometry import Point, grid_cell

STATES: dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI",
    "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
    "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND",
    "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}  # fmt: skip
STATE_CODES = frozenset(STATES.values())

_ABBREVIATIONS = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}


def normalize_name(name: str) -> str:
    words = re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("'", "")).split()
    return " ".join(_ABBREVIATIONS.get(word, word) for word in words)


class Places:
    """In-memory index of US places."""

    _CELL_DEGREES = 0.5

    def __init__(self, entries: dict[tuple[str, str], Point]) -> None:
        self._entries = entries
        self._cells = {grid_cell(point, self._CELL_DEGREES) for point in entries.values()}

    @classmethod
    def load(cls, path: Path) -> Places:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            return cls(
                {
                    (state, name): Point(float(latitude), float(longitude))
                    for state, name, latitude, longitude in csv.reader(handle)
                }
            )

    def find(self, city: str, state: str) -> Point | None:
        name = normalize_name(city)
        found = self._entries.get((state, name))
        if found is None:
            # "Mc Calla" and "McCalla" are the same place.
            found = self._entries.get((state, name.replace("mc ", "mc")))
        if found is None:
            # GeoNames says "New York City" where people write "New York".
            found = self._entries.get((state, f"{name} city"))
        return found

    def is_near_usa(self, point: Point) -> bool:
        row, column = grid_cell(point, self._CELL_DEGREES)
        return any(
            (row + d_row, column + d_column) in self._cells
            for d_row in (-1, 0, 1)
            for d_column in (-1, 0, 1)
        )
