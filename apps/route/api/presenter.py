"""The `data` of a plan response, as documented in the system design."""

from decimal import Decimal
from typing import Any

from apps.route.domain.trip import Stop
from apps.route.services.plan_trip import PlanResult

_PRICE_PLACES = Decimal("0.001")


def plan_data(result: PlanResult) -> dict[str, Any]:
    """Money and prices are strings; miles, gallons and coordinates are numbers."""
    trip, fuel = result.trip, result.trip.fuel
    return {
        "distance_miles": round(trip.distance_miles, 1),
        "total_gallons": float(fuel.total_gallons),
        "total_cost": str(fuel.total_cost),
        "stops": [_stop(stop) for stop in fuel.stops],
        "route": {
            "type": "LineString",
            # GeoJSON order is longitude first.
            "coordinates": [[lon, lat] for lat, lon in trip.path],
        },
        "price_version": trip.price_version,
        "corridor_miles": fuel.corridor_miles,
        "start_price_estimated": fuel.start_price_estimated,
        "meta": {
            "external_calls": result.external_calls,
            "cached": result.cached,
            "timings_ms": result.timings_ms,
        },
    }


def _stop(stop: Stop) -> dict[str, Any]:
    station = stop.station
    return {
        "station_id": station.public_id,
        "station_name": station.name,
        "city": station.city,
        "state_code": station.state_code,
        "latitude": station.point.latitude,
        "longitude": station.point.longitude,
        "route_mile": round(stop.route_mile, 1),
        "price_per_gallon": str(station.price.quantize(_PRICE_PLACES)),
        "gallons": float(stop.gallons),
        "cost": str(stop.cost),
    }
