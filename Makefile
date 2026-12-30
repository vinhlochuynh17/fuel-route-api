export DJANGO_DEBUG ?= 1

.PHONY: setup run lint test scan bench profile load up down logs

setup:
	uv sync
	uv run python manage.py migrate
	uv run python manage.py load_fuel_prices
	uv run pre-commit install

run:
	uv run uvicorn config.asgi:application --reload --lifespan on

lint:
	uv run ruff format --check .
	uv run ruff check .
	uv run mypy
	DJANGO_DEBUG=0 DJANGO_ALLOW_INSECURE_KEY=1 uv run python manage.py check --deploy --fail-level WARNING

test:
	uv run pytest --cov

# Passive ZAP scan of the running stack.
scan: up
	docker compose run --rm zap

up:
	docker compose up --build -d --wait api

down:
	docker compose down

logs:
	docker compose logs -f api

bench:
	uv run python scripts/benchmark_optimizer.py

profile:
	uv run python scripts/benchmark_optimizer.py --profile

# Needs a running server with a raised rate limit: see docs/PERFORMANCE.md.
load:
	uv run --group perf locust -f load/locustfile.py --headless -u 20 -r 20 -t 60s --only-summary
