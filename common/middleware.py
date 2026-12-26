"""Request ID, access log and metrics; rate limit on the API."""

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from asgiref.sync import markcoroutinefunction
from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse

from common.errors import RateLimitedError
from common.http import error_response
from common.observability import HTTP_REQUESTS, HTTP_SECONDS, request_id

access_logger = logging.getLogger("common.access")
logger = logging.getLogger(__name__)

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
_WINDOW_SECONDS = 60

GetResponse = Callable[[HttpRequest], Awaitable[HttpResponse]]


class _AsyncMiddleware:
    """Async only, so a request never hops to a thread just to pass through."""

    async_capable = True
    sync_capable = False

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response
        markcoroutinefunction(self)

    async def __call__(self, request: HttpRequest) -> HttpResponse:
        raise NotImplementedError


class RequestMiddleware(_AsyncMiddleware):
    async def __call__(self, request: HttpRequest) -> HttpResponse:
        supplied = request.headers.get("X-Request-ID", "")
        current = supplied if _SAFE_ID.match(supplied) else uuid.uuid4().hex
        token = request_id.set(current)
        began = time.perf_counter()
        try:
            response = await self.get_response(request)
            self._record(request, response.status_code, time.perf_counter() - began)
            response["X-Request-ID"] = current
            return response
        finally:
            request_id.reset(token)

    @staticmethod
    def _record(request: HttpRequest, status: int, seconds: float) -> None:
        # Matched pattern and known methods only, to keep label values bounded.
        route = request.resolver_match.route if request.resolver_match else "unmatched"
        method = str(request.method) if request.method in _METHODS else "OTHER"
        HTTP_REQUESTS.labels(method, route, str(status)).inc()
        HTTP_SECONDS.labels(route).observe(seconds)
        if not route.startswith(("healthz", "metrics")):
            fields = {
                "method": method,
                "route": route,
                "status": status,
                "duration_ms": round(seconds * 1000, 2),
            }
            access_logger.info("request", extra={"fields": fields})


class RateLimitMiddleware(_AsyncMiddleware):
    """Fixed window per client address. Fails open if the cache is down."""

    async def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path.startswith("/api/") and await self._exceeded(request):
            response = error_response(RateLimitedError("Too many requests"))
            response["Retry-After"] = str(_WINDOW_SECONDS)
            return response
        return await self.get_response(request)

    @staticmethod
    async def _exceeded(request: HttpRequest) -> bool:
        window = int(time.time() // _WINDOW_SECONDS)
        key = f"rate:{request.META.get('REMOTE_ADDR', '')}:{window}"
        try:
            await cache.aadd(key, 0, _WINDOW_SECONDS + 30)
            return int(await cache.aincr(key)) > settings.RATE_LIMIT_PER_MINUTE
        except Exception:
            logger.warning("rate limit check failed", exc_info=True)
            return False
