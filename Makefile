export DJANGO_DEBUG ?= 1

.PHONY: setup run lint test up down logs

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

test:
	uv run pytest --cov

up:
	docker compose up --build -d --wait api

down:
	docker compose down

logs:
	docker compose logs -f api
