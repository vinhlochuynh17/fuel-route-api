"""Probes and metrics.

Each app lists an async check in `READINESS_CHECKS`. A check returns details when the app can
serve, and None when it cannot.
"""

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils.module_loading import import_string
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from common.errors import NotReadyError
from common.http import error_response, ok_response


async def live(request: HttpRequest) -> JsonResponse:
    """The process responds. Never checks dependencies, to avoid restart loops."""
    return JsonResponse({"status": "OK"})


async def ready(request: HttpRequest) -> JsonResponse:
    details: dict[str, object] = {}
    for path in settings.READINESS_CHECKS:
        result = await import_string(path)()
        if result is None:
            return error_response(NotReadyError("Not ready to serve"))
        details.update(result)
    return ok_response(details)


async def metrics(request: HttpRequest) -> HttpResponse:
    return HttpResponse(generate_latest(), content_type=CONTENT_TYPE_LATEST)
