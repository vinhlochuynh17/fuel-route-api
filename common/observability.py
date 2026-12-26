"""Structured logs, request IDs and the Prometheus metrics every app has."""

import json
import logging
from contextvars import ContextVar

from prometheus_client import Counter, Histogram

request_id: ContextVar[str] = ContextVar("request_id", default="-")

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_SECONDS = Histogram("http_request_duration_seconds", "Request latency", ["route"])
CACHE_REQUESTS = Counter("cache_requests_total", "Cache lookups", ["cache", "result"])


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id.get(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)
