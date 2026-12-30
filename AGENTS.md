# Guide for AI coding agents

Read [docs/CONVENTIONS.md](docs/CONVENTIONS.md) before changing code, and [the system design](docs/SYSTEM_DESIGN.md) for why it is built this way.

## Commands

| Task | Command |
|---|---|
| Set up | `make setup` |
| Run | `make run` |
| Lint and types | `make lint` |
| Tests | `make test` |
| API security scan | `make scan` |
| Optimizer benchmark | `make bench` |

## Where to change things

| Change | File |
|---|---|
| Choosing fuel stops | `apps/route/domain/optimizer.py`, checked against exhaustive search in `tests/test_optimizer.py` |
| Corridor, first tank, safety margin | `apps/route/domain/trip.py` |
| Request fields | `apps/route/api/serializers.py`, then `PlanQuery` in `apps/route/services/plan_trip.py` |
| Response fields | `apps/route/api/presenter.py`, then section 4.2 of the design |
| Error codes | The app's `domain/errors.py`, its status in `api/errors.py`, then `docs/CONVENTIONS.md` |
| Routing provider | Implement `Router` in `apps/route/integrations/routing.py` |
| Price file format | `apps/station/load_prices.py` |
| Database | `apps/station/models.py` and `apps/station/repository.py` |
| Health, metrics URLs, middleware, cache | `common/` |
| Readiness of an app | Add its check to `READINESS_CHECKS` in `config/settings.py` |
| A new app | `apps/<name>/`, `INSTALLED_APPS`, `config/urls.py`, and its rule in `tests/test_architecture.py` |

## Before finishing

1. `make lint` and `make test` pass.
2. A new query parameter is part of the plan cache key.
3. Documents describe what is built, and mark what is only designed.
