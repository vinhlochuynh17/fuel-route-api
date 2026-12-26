"""Trip planning errors."""

from common.errors import AppError


class LocationNotFoundError(AppError):
    code = "LOCATION_NOT_FOUND"


class LocationAmbiguousError(AppError):
    code = "LOCATION_AMBIGUOUS"


class LocationOutsideUsaError(AppError):
    code = "LOCATION_OUTSIDE_USA"


class NoStationError(AppError):
    code = "NO_STATION_IN_RANGE"


class NoRouteError(AppError):
    code = "NO_ROUTE_FOUND"


class RoutingUnavailableError(AppError):
    code = "ROUTING_UNAVAILABLE"
