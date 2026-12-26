from decimal import Decimal
from typing import Any

from rest_framework import serializers


class PlanQuerySerializer(serializers.Serializer[Any]):
    start = serializers.CharField(max_length=100)
    finish = serializers.CharField(max_length=100)
    range_miles = serializers.IntegerField(min_value=100, max_value=1000, default=500)
    mpg = serializers.DecimalField(
        max_digits=4,
        decimal_places=2,
        min_value=Decimal(1),
        max_value=Decimal(50),
        default=Decimal(10),
    )
