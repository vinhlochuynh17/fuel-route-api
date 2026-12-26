"""The load command: filtering, deduplication, geocoding, soft delete and safety."""

from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import override_settings

from apps.station.management.commands import load_fuel_prices
from apps.station.models import LocationQuality, Station
from apps.station.repository import load_snapshot

pytestmark = pytest.mark.django_db

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


def load(tmp_path: Path, rows: str) -> str:
    source = tmp_path / "prices.csv"
    source.write_text(HEADER + rows, encoding="utf-8")
    output = StringIO()
    call_command("load_fuel_prices", source, stdout=output)
    return output.getvalue()


def test_loads_us_stations_with_median_price(tmp_path: Path) -> None:
    report = load(
        tmp_path,
        "1,A,I-55,Chicago   ,IL,1,3.00\n"
        "1,A again,I-55,Chicago,IL,1,3.40\n"
        "1,A third,I-55,Chicago,IL,1,3.10\n"
        "2,Canadian,H1,Toronto,ON,1,3.00\n"
        "4,Lost,I-1,Qqqqzzz,IL,1,3.00\n",
    )
    [station] = Station.objects.all()
    assert (station.public_id, station.price, station.city) == (1, Decimal("3.1"), "Chicago")
    assert station.location_quality == LocationQuality.CITY_CENTER
    assert station.created_at == station.updated_at > 1_700_000_000_000
    assert "1 non-US, 0 invalid and 1 unlocated" in report
    assert "Qqqqzzz, IL" in report
    assert len(load_snapshot().index) == 1


@pytest.mark.parametrize(
    "row",
    [
        "3,Bad,I-1,Chicago,IL,1,free\n",
        "3,Bad,I-1,Chicago,IL,1,0\n",
        "3,Bad,I-1,Chicago,IL,1,NaN\n",
        "3,Bad,I-1,Chicago,IL,1,Infinity\n",
        f"3,{'x' * 101},I-1,Chicago,IL,1,3.00\n",
        "99999999999,Bad,I-1,Chicago,IL,1,3.00\n",
        "3,Short row\n",
    ],
)
def test_a_bad_row_is_skipped(tmp_path: Path, row: str) -> None:
    report = load(tmp_path, "1,A,x,Chicago,IL,1,3.00\n" + row)
    assert "0 non-US, 1 invalid" in report
    assert Station.objects.count() == 1


def test_reload_soft_deletes_missing_stations_and_revives_them(tmp_path: Path) -> None:
    both = "1,A,x,Chicago,IL,1,3.00\n2,B,x,Denver,CO,1,3.00\n"
    load(tmp_path, both)
    created = Station.objects.get(public_id=2).created_at

    load(tmp_path, "1,A,x,Chicago,IL,1,2.50\n")
    removed = Station.objects.get(public_id=2)
    assert removed.deleted_at is not None
    assert list(load_snapshot().index.stations) == [1]
    assert load_snapshot().index.stations[1].price == Decimal("2.5")

    load(tmp_path, both)
    revived = Station.objects.get(public_id=2)
    assert (revived.deleted_at, revived.created_at) == (None, created)
    assert Station.objects.count() == 2


def test_state_codes_survive_a_bulk_load(tmp_path: Path) -> None:
    # Two rows or more take the database's bulk insert path.
    load(tmp_path, "1,A,x,Chicago,IL,1,3.00\n2,B,x,Seattle,WA,1,3.00\n")
    assert list(Station.objects.order_by("public_id").values_list("state_code", flat=True)) == [
        "IL",
        "WA",
    ]


def test_empty_file_keeps_existing_data(tmp_path: Path) -> None:
    load(tmp_path, "1,A,x,Chicago,IL,1,3.00\n")
    with pytest.raises(CommandError):
        load(tmp_path, "")
    assert Station.objects.filter(deleted_at=None).count() == 1


def test_every_row_of_the_sample_file_loads() -> None:
    output = StringIO()
    call_command(
        "load_fuel_prices", settings.BASE_DIR / "data/sample-fuel-prices.csv", stdout=output
    )
    assert "0 non-US, 0 invalid and 0 unlocated" in output.getvalue()


def test_the_supplied_price_list_wins_over_the_sample(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    with override_settings(BASE_DIR=tmp_path):
        assert load_fuel_prices.default_file().name == "sample-fuel-prices.csv"
        (tmp_path / "data" / "fuel-prices.csv").touch()
        assert load_fuel_prices.default_file().name == "fuel-prices.csv"
