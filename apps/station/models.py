from django.db import models

from common.fields import CharCodeField


class LocationQuality(models.IntegerChoices):
    UNKNOWN = 0
    CITY_CENTER = 1
    EXACT = 2


class Station(models.Model):
    """A fuel station with its current price. Times are Unix milliseconds."""

    # OPIS Truckstop ID. The API exposes this, never the primary key.
    public_id = models.IntegerField(unique=True)
    station_name = models.CharField(max_length=100)
    street_address = models.CharField(max_length=150)
    city = models.CharField(max_length=100)
    state_code = CharCodeField(max_length=2)
    latitude = models.FloatField()
    longitude = models.FloatField()
    location_quality = models.SmallIntegerField(
        choices=LocationQuality, db_default=LocationQuality.UNKNOWN
    )
    price = models.DecimalField(max_digits=12, decimal_places=8)
    created_at = models.BigIntegerField()
    updated_at = models.BigIntegerField()
    deleted_at = models.BigIntegerField(null=True)

    class Meta:
        db_table = "station_tab"
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gt=0), name="ck_station_price")
        ]

    def __str__(self) -> str:
        return f"{self.station_name} ({self.city}, {self.state_code})"
