from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.station.load_prices import load_prices


def default_file() -> Path:
    """The supplied price list, which is not in git; otherwise the made-up sample."""
    data: Path = settings.BASE_DIR / "data"
    supplied = data / "fuel-prices.csv"
    return supplied if supplied.exists() else data / "sample-fuel-prices.csv"


class Command(BaseCommand):
    help = "Load fuel prices from a CSV file"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("path", nargs="?", type=Path, default=default_file())

    def handle(self, *args: Any, **options: Any) -> None:
        result = load_prices(options["path"])
        if not result.stations:
            raise CommandError("No usable rows: keeping the existing stations")

        self.stdout.write(
            f"loaded {len(result.stations)} stations from {options['path'].name}; "
            f"skipped {result.non_us_rows} non-US, "
            f"{result.invalid_rows} invalid and {result.unmatched_rows} unlocated rows"
        )
        if result.unmatched_places:
            self.stdout.write(f"no coordinates for: {'; '.join(sorted(result.unmatched_places))}")
