# Fuel Route API

[![CI](https://github.com/vinhlochuynh17/fuel-route-api/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vinhlochuynh17/fuel-route-api/actions/workflows/ci.yml)
[![Quality gate](https://sonarcloud.io/api/project_badges/measure?project=vinhlochuynh17_fuel-route-api&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=vinhlochuynh17_fuel-route-api)
[![Coverage](https://sonarcloud.io/api/project_badges/measure?project=vinhlochuynh17_fuel-route-api&metric=coverage)](https://sonarcloud.io/summary/new_code?id=vinhlochuynh17_fuel-route-api)
![Python 3.14](https://img.shields.io/badge/python-3.14-3776AB?logo=python&logoColor=white)
![Django 6.1](https://img.shields.io/badge/django-6.1-092E20?logo=django&logoColor=white)
![mypy strict](https://img.shields.io/badge/mypy-strict-blue)
![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230)
![Packages: uv](https://img.shields.io/badge/packages-uv-DE5FE9)

Give it a start and a finish in the USA. It returns the route, a map, cost-effective fuel stops and the total money spent on fuel, for a vehicle with a 500-mile range at 10 mpg.

![New York to Los Angeles: the route with 8 numbered fuel stops](docs/images/map.png)

## Read first

| Document | What it covers |
|---|---|
| [System design](docs/SYSTEM_DESIGN.md) | Requirements, capacity, API, database, algorithm, scaling, trade-offs |
| [Performance](docs/PERFORMANCE.md) | Optimizer benchmark, time per step, load test |
| [Test plan](docs/TEST_PLAN.md) | What is tested, manual checks, performance targets |
| [Conventions](docs/CONVENTIONS.md) | API, error codes, database, code, commits, operations |
| [Agent guide](AGENTS.md) | Commands and change map for AI coding agents |

## Run it

```bash
cp .env.example .env   # set real values
docker compose up --build -d --wait api
```

Or without Docker (SQLite and an in-process cache): `make setup`, then `make run`.

### Fuel prices

Prices come from a file, not a live API: this version is built around a supplied price list, and loading it ahead of time means a plan request makes no price lookup. Other price sources are [designed](docs/SYSTEM_DESIGN.md) but not built.

Put the list at `data/fuel-prices.csv` before starting. It is not part of this repository; without it, made-up sample prices are loaded. It is a UTF-8 CSV with a header row:

| Column | Value |
|---|---|
| `OPIS Truckstop ID` | Positive integer. Rows sharing an ID are one station, priced at their median |
| `Truckstop Name` | Up to 100 characters |
| `Address` | Up to 150 characters |
| `City` | City name, used to locate the station |
| `State` | Two-letter code |
| `Retail Price` | USD per gallon, above 0 |

Other columns are ignored. Rows outside the USA, with invalid values or with an unknown city are skipped and counted. Load another file with `uv run python manage.py load_fuel_prices path/to/file.csv`.

## API

| Endpoint | Returns |
|---|---|
| [`/api/route/get-plan?start=Chicago,IL&finish=Denver,CO`](http://localhost:8000/api/route/get-plan?start=Chicago,IL&finish=Denver,CO) | Route, fuel stops and total cost |
| [`/api/route/get-map?start=Chicago,IL&finish=Denver,CO`](http://localhost:8000/api/route/get-map?start=Chicago,IL&finish=Denver,CO) | The same plan drawn on a map |
| `/healthz/live`, `/healthz/ready`, `/metrics` | Probes and Prometheus metrics |

`start` and `finish` are `City, ST`, `City, State name` or `lat,lon`. `range_miles` and `mpg` are optional. Fields are in the [design](docs/SYSTEM_DESIGN.md#42-get-route-plan), error codes in the [conventions](docs/CONVENTIONS.md#error-codes).

Example response for Chicago to Denver on the sample prices, shortened to one stop and two route points:

```json
{
  "status": "OK",
  "data": {
    "distance_miles": 1004.8,
    "total_gallons": 100.478,
    "total_cost": "297.71",
    "stops": [
      {"station_id": 900620, "station_name": "Sample Stop 620", "city": "Township Of Montmorency", "state_code": "IL",
       "latitude": 41.7146, "longitude": -89.6899, "route_mile": 0.0,
       "price_per_gallon": "2.994", "gallons": 31.3, "cost": "93.71"}
    ],
    "route": {"type": "LineString", "coordinates": [[-87.64998, 41.85], [-87.6657, 41.85234]]},
    "price_version": "355b0759e4d9",
    "corridor_miles": 10,
    "start_price_estimated": true,
    "meta": {"external_calls": 1, "cached": false, "timings_ms": {"geocode": 0.05, "route": 2111.47, "optimize": 57.38}},
    "map_url": "/api/route/get-map?start=Chicago,IL&finish=Denver,CO"
  }
}
```

A [Postman collection](docs/postman_collection.json) has the demo routes and error cases.

## Assumptions

- The tank starts empty, so `total_cost` covers all fuel for the trip.
- Stations are placed at their city centre, so plans use 96% of the range as a margin.
- A stop is weighed as worth $5 (`STOP_COST`), which avoids tiny fill-ups. `0` gives the cheapest fuel.
- The public OSRM server allows about one new route per second. Cached routes make no call.

## Layout

| Path | Contents |
|---|---|
| `apps/route/` | Trip planning: API, optimizer, routing client |
| `apps/station/` | Stations and prices: table, price loading, in-memory index |
| `common/` | Shared by any app: probes, middleware, logs, cache, errors, geography |
| `config/` | Settings, URLs, ASGI entry point |
| `docs/` | Design, test plan, conventions |

## Development

```bash
make lint
make test   # CI fails below 85% coverage
make scan   # ZAP scan of the running stack, needs Docker
make bench  # optimizer against simpler algorithms, offline
uv run pre-commit install
```

## Data credits

- Place coordinates: [GeoNames](https://www.geonames.org/), CC BY 4.0. Rebuild with `scripts/build_places.py`.
- Map and routing data: © OpenStreetMap contributors.
