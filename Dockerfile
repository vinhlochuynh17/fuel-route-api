# syntax=docker/dockerfile:1

ARG PYTHON_VERSION=3.14
ARG UV_VERSION=0.10

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

FROM python:${PYTHON_VERSION}-alpine AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/opt/venv/bin:$PATH"
WORKDIR /app

# --- dependencies -------------------------------------------------------------
FROM base AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

# --- development and CI: adds dev tools ----------------------------------------
FROM builder AS dev
RUN uv sync --locked
COPY . .
CMD ["pytest", "--cov"]

# --- production ----------------------------------------------------------------
FROM base AS prod
# Take OS security fixes released after the base image was built.
RUN apk upgrade --no-cache \
    && addgroup -S -g 10001 app && adduser -S -D -H -u 10001 -G app app \
    && pip uninstall -y pip > /dev/null 2>&1
COPY --from=builder /opt/venv /opt/venv
COPY manage.py ./
COPY apps ./apps
COPY common ./common
COPY config ./config
COPY data ./data
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/healthz/ready', headers={'Host': 'localhost'}), timeout=2)"]
# Exec form so SIGTERM reaches uvicorn, which finishes in-flight requests before exiting.
CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", \
     "--lifespan", "on", "--timeout-graceful-shutdown", "20", "--no-access-log", \
     "--no-server-header"]
