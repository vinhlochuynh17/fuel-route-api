# Test Plan

## Goals
1. A plan never exceeds the range and has the lowest fuel cost plus stop value.
2. Every error has a stable code.
3. A failing dependency degrades the service instead of breaking it.

## How to run

```bash
uv run pytest --cov
```

Tests need no network: routing is replaced by a fake. CI runs them against PostgreSQL; locally they use in-memory SQLite. Coverage must stay at or above 85%.

## Automated tests

| Area | Cases | File |
|---|---|---|
| Optimizer | Same cost as exhaustive search on 2,000 random routes for each of three stop values | `test_optimizer.py` |
| Optimizer | Buys just enough before a cheaper station; skips a stop that saves little; zero distance; no start station; gap too long | `test_optimizer.py` |
| Geometry | Polyline decoding, resampling, distance, stations near the route | `test_domain.py` |
| Trip planning | First tank price, trip of no distance | `test_domain.py` |
| Geocoding | Name variants, coordinates, major cities, non-US and unknown input | `test_domain.py` |
| API | Stops and totals add up; one routing call then none; concurrent requests merged | `test_api.py` |
| API | Response has exactly the documented fields | `test_api.py` |
| API | Each error code, wider corridor, estimated start price, stop cost, rate limit | `test_api.py` |
| Map page | Drawn with one routing call; same errors as the plan | `test_api.py` |
| Routing client | Unit conversion, one retry, no retry for "no route", circuit breaker, connection limit | `test_routing_and_resilience.py` |
| Resilience | Cache outage, last snapshot kept, snapshot and price age, not ready without data, lifespan start and stop, JSON logs | `test_routing_and_resilience.py` |
| Architecture | Each layer imports only what the rule allows; apps depend in one direction; `common/` imports no app | `test_architecture.py` |
| Ingestion | Non-US and invalid rows, median price, soft delete and revive, empty file keeps data | `test_ingestion.py` |

## Manual checks before a release

| Check | How | Expected |
|---|---|---|
| Short, long and repeated trips | Postman: Chicago to Denver, New York to Los Angeles, repeat | Totals add up; repeat shows `cached: true` |
| Map | Open `map_url` | Route and numbered stops |
| Invalid input | `Toronto, ON`; `Chicago`; `mpg=0` | Matching error codes |
| Readiness | Start with an empty database | `/healthz/ready` returns 503 |
| Graceful shutdown | Stop the container during a request | Request completes, exit code 0 |
| Redis down | Stop Redis, send a request | Plan is still returned |

## Performance

| Measure | Target |
|---|---|
| p95, cached plan | under 300 ms |
| p95, new route | under 2 s, needs a self-hosted routing engine |
| Station search and optimization | under 100 ms |

Measured once by hand, on one local container with 20 concurrent clients and the rate limit raised:

| Cached plan | Requests per second | p95 |
|---|---|---|
| Chicago to Denver | 238 | 122 ms |
| New York to Los Angeles | 160 | 176 ms |

The load generator ran on the same machine. New routes were not load tested.

Not yet automated: load testing.
