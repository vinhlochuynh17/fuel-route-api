"""HTTP statuses of the trip planning errors."""

from apps.route.domain import errors
from common.errors import AppError
from common.http import COMMON_STATUS, handle_errors

HTTP_STATUS: dict[type[AppError], int] = {
    **COMMON_STATUS,
    errors.LocationNotFoundError: 400,
    errors.LocationAmbiguousError: 400,
    errors.LocationOutsideUsaError: 400,
    errors.NoStationError: 422,
    errors.NoRouteError: 422,
    errors.RoutingUnavailableError: 502,
}

api_errors = handle_errors(HTTP_STATUS)
