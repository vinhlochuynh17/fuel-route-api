"""All database access."""

import time
from dataclasses import dataclass

from django.db import close_old_connections, transaction

from apps.station.models import LocationQuality
from apps.station.models import Station as StationRow
from apps.station.stations import Station, StationIndex, StationRecord
from common.geo.geometry import Point


@dataclass(frozen=True, slots=True)
class Snapshot:
    index: StationIndex
    prices_updated_at: int
    """Unix milliseconds of the newest price load, 0 if there are no stations."""


def load_snapshot() -> Snapshot:
    stations: list[Station] = []
    newest = 0
    for row in StationRow.objects.filter(deleted_at=None).iterator():
        newest = max(newest, row.updated_at)
        stations.append(
            Station(
                public_id=row.public_id,
                name=row.station_name,
                city=row.city,
                state_code=row.state_code,
                point=Point(row.latitude, row.longitude),
                price=row.price,
            )
        )
    return Snapshot(StationIndex(stations), newest)


def refresh_snapshot() -> Snapshot:
    # Outside a request, Django does not recycle stale connections by itself.
    close_old_connections()
    return load_snapshot()


@transaction.atomic
def replace_stations(records: list[StationRecord]) -> None:
    """Upsert the records and soft delete every station that is not among them."""
    now = time.time_ns() // 1_000_000
    StationRow.objects.bulk_create(
        [
            StationRow(
                public_id=record.public_id,
                station_name=record.station_name,
                street_address=record.street_address,
                city=record.city,
                state_code=record.state_code,
                latitude=record.point.latitude,
                longitude=record.point.longitude,
                location_quality=LocationQuality.CITY_CENTER,
                price=record.price,
                created_at=now,
                updated_at=now,
                deleted_at=None,
            )
            for record in records
        ],
        batch_size=1000,
        update_conflicts=True,
        unique_fields=["public_id"],
        update_fields=[
            "station_name", "street_address", "city", "state_code", "latitude", "longitude",
            "location_quality", "price", "updated_at", "deleted_at",
        ],
    )  # fmt: skip
    StationRow.objects.filter(deleted_at=None).exclude(updated_at=now).update(
        deleted_at=now, updated_at=now
    )
