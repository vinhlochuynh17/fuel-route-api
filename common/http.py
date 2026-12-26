"""The response envelope, and business errors as HTTP responses."""

import logging
from collections.abc import Callable, Coroutine, Mapping
from functools import wraps
from typing import Any

from django.http import HttpRequest, HttpResponse, JsonResponse

from common.errors import AppError, InvalidRequestError, NotReadyError, RateLimitedError

logger = logging.getLogger(__name__)

# Statuses of the shared errors. Each app adds its own.
COMMON_STATUS: dict[type[AppError], int] = {
    InvalidRequestError: 400,
    RateLimitedError: 429,
    AppError: 500,
    NotReadyError: 503,
}

View = Callable[[HttpRequest], Coroutine[Any, Any, HttpResponse]]


def ok_response(data: Any) -> JsonResponse:
    return JsonResponse({"status": "OK", "data": data})


def error_response(
    error: AppError, statuses: Mapping[type[AppError], int] = COMMON_STATUS
) -> JsonResponse:
    return JsonResponse(
        {"status": error.code, "error_message": error.message},
        status=statuses.get(type(error), 500),
    )


def handle_errors(statuses: Mapping[type[AppError], int]) -> Callable[[View], View]:
    """Answer every failure of a view with the error envelope, without leaking internals."""

    def decorate(view: View) -> View:
        @wraps(view)
        async def wrapped(request: HttpRequest) -> HttpResponse:
            try:
                return await view(request)
            except AppError as error:
                return error_response(error, statuses)
            except Exception:
                logger.exception("request failed")
                return error_response(AppError("Unexpected error"))

        return wrapped

    return decorate
