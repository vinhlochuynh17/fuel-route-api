"""Settings, read from the environment."""

import os
import secrets
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parents[1]


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes"}


def database_from_url(url: str) -> dict[str, Any]:
    parts = urlsplit(url)
    if parts.scheme == "sqlite":
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": parts.path or ":memory:"}
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": parts.path.lstrip("/"),
        "USER": unquote(parts.username or ""),
        "PASSWORD": unquote(parts.password or ""),
        "HOST": parts.hostname or "",
        "PORT": parts.port or 5432,
        "CONN_MAX_AGE": 300,
        "CONN_HEALTH_CHECKS": True,
    }


DEBUG = env_bool("DJANGO_DEBUG")
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not (DEBUG or env_bool("DJANGO_ALLOW_INSECURE_KEY")):
        raise RuntimeError("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is off")
    # Nothing signed outlives the process, so a new key on each start is enough.
    SECRET_KEY = secrets.token_urlsafe(50)

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
INSTALLED_APPS = ["rest_framework", "apps.station", "apps.route"]
# No CSRF middleware: every endpoint is a read-only GET, with no cookies or logins.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "common.middleware.RequestMiddleware",
    "common.middleware.RateLimitMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]  # NOSONAR
ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.csp"]},
    }
]
USE_TZ = True
TIME_ZONE = "UTC"
# The smallest integer type that covers the growth.
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
# The map page loads OpenStreetMap tiles, which require a referrer.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
# Written for the map page, the only HTML. Its scripts and styles carry a nonce.
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "script-src": [CSP.NONCE],
    "style-src": [CSP.NONCE],
    # Leaflet's marker images and the map tiles.
    "img-src": ["data:", "https://unpkg.com", "https://tile.openstreetmap.org"],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
}

# What `check --deploy` reports and this service leaves to others, on purpose.
SILENCED_SYSTEM_CHECKS = [
    "security.W003",  # No CSRF middleware: see MIDDLEWARE.
    "security.W004",  # HSTS belongs to the ingress, which terminates TLS.
    "security.W008",  # So does the redirect to HTTPS: probes reach the app over plain HTTP.
]

DATABASES = {
    "default": database_from_url(
        os.environ.get("DATABASE_URL", f"sqlite://{BASE_DIR / 'db.sqlite3'}")
    )
}

REDIS_URL = os.environ.get("REDIS_URL", "")
CACHES: dict[str, dict[str, Any]] = {
    "default": (
        {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {"socket_timeout": 0.5, "socket_connect_timeout": 0.5},
        }
        if REDIS_URL
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    )
}

OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org")
OSRM_TIMEOUT_SECONDS = float(os.environ.get("OSRM_TIMEOUT_SECONDS", "5"))
# Concurrent calls to the routing engine, per process.
OSRM_MAX_CONNECTIONS = int(os.environ.get("OSRM_MAX_CONNECTIONS", "8"))
PLACES_FILE = BASE_DIR / "data" / "us_places.csv.gz"
ROUTE_CACHE_SECONDS = 24 * 60 * 60
PLAN_CACHE_SECONDS = 5 * 60
SNAPSHOT_REFRESH_SECONDS = 5 * 60
# What one fuel stop is worth, in USD: stops that save less are skipped. 0 means cheapest fuel.
STOP_COST = Decimal(os.environ.get("STOP_COST", "5"))
if not (STOP_COST.is_finite() and STOP_COST >= 0):
    raise ImproperlyConfigured("STOP_COST must be a number of at least 0")
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "120"))

# Each app says whether it can serve. See common/health.py.
READINESS_CHECKS = ["apps.route.core.runtime.readiness"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "common.observability.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    "loggers": {
        "httpx": {"level": "WARNING"},
        # Route the server's own messages through the JSON handler too.
        "uvicorn": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "uvicorn.error": {"level": "INFO"},
        # Requests are logged by our middleware, without query strings.
        "uvicorn.access": {"handlers": [], "propagate": False},
    },
}
