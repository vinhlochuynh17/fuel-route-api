# Conventions

Rules that apply across the [system design](SYSTEM_DESIGN.md) and the code.

## API

| Item | Rule |
|---|---|
| Paths | `/api/<namespace>/<action>-<resource>`, kebab-case; `GET` reads, `POST` changes |
| Success | `{"status": "OK", "data": {...}}` |
| Error | `{"status": "ERROR_CODE", "error_message": "..."}` |
| IDs and integers | Numbers |
| Money and price | Decimal strings, USD: 2 decimals for amounts, 3 for price per gallon |
| Measurements (miles, gallons, coordinates) | Numbers |
| Times | Unix milliseconds |

### Error codes

| Code | HTTP | Meaning |
|---|---|---|
| `INVALID_REQUEST` | 400 | A field is missing or out of range |
| `LOCATION_NOT_FOUND` | 400 | The place is unknown |
| `LOCATION_AMBIGUOUS` | 400 | The city needs a state |
| `LOCATION_OUTSIDE_USA` | 400 | The location is outside the USA |
| `NO_STATION_IN_RANGE` | 422 | Part of the route has no reachable station |
| `NO_ROUTE_FOUND` | 422 | The places are not connected by road |
| `RATE_LIMITED` | 429 | Too many requests |
| `INTERNAL_ERROR` | 500 | Unexpected failure |
| `ROUTING_UNAVAILABLE` | 502 | No route could be obtained |
| `SERVICE_NOT_READY` | 503 | Station data is not loaded |

## Database

- Table names end in `_tab`.
- Identity primary keys, in the smallest integer type that covers the growth.
- Text columns have a length limit (`VARCHAR(n)`).
- Times are Unix milliseconds in `BIGINT`.
- Master data is soft deleted with `deleted_at`.
- References are enforced by the application, not by foreign keys.
- An index exists only for a frequent query or a uniqueness rule.

The prototype's `station_tab` follows these rules. It is a subset of the [design](SYSTEM_DESIGN.md#51-station_tab): it has no PostGIS `location` column and none of the city or location indexes, because nothing queries by place, and a position is required.

## Code

- Apps live in `apps/<name>/`, one per area of the business. `route` may use `station`; `station` knows nothing about `route`.
- `common/` holds what any app needs and imports no app.
- Layers in `route`: `api` calls `services`; `services` use `domain` and `integrations`; `core` wires things at startup. A small app such as `station` stays flat.
- Pure code (`route/domain/`, `station/stations.py`, `common/geo/`, `common/errors.py`) has no Django, database or network, and imports only other pure code.
- `tests/test_architecture.py` enforces these rules.
- Services return plain objects; `api/presenter.py` turns them into JSON.
- All database access is in `apps/station/repository.py`.
- Views stay thin: validate, call a service, present the result.
- Strict typing with mypy; format and lint with ruff.
- Errors are subclasses of `AppError`, each with a code: shared ones in `common/errors.py`, an app's own in its `domain/errors.py`. The app's `api/errors.py` gives each its HTTP status.
- Money uses `Decimal`.
- Tests never call the network.
- Never log query strings or trip coordinates.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/), for example `feat: add stop cost`. Hooks run lint, types, secret scanning and tests. CI checks the messages again, and the pull request title.

## Security checks

| Check | Looks for | Runs in |
|---|---|---|
| Ruff `S` rules | Insecure Python patterns | Hook, `make lint`, CI |
| gitleaks | Committed secrets | Hook, CI |
| `check --deploy` | Unsafe Django settings | `make lint`, CI |
| pip-audit | Vulnerable runtime dependencies | CI |
| Trivy | Vulnerabilities, misconfiguration and secrets, in the repository and the image | CI |
| zizmor | Unsafe GitHub Actions workflows | CI |
| OWASP ZAP, passive | Problems in the responses of the running API | `make scan`, CI |
| SonarQube | Code quality and security, when a token is set | CI |

- CI also runs weekly. GitHub pauses the schedule of a public repository after 60 days without activity.
- Actions and the ZAP image are pinned by hash. Dependabot proposes updates.
- The `check --deploy` warnings that are silenced, and why, are in `config/settings.py`.

## Operations

- Logs are JSON with a request ID (`X-Request-ID` is honoured).
- One process per container, scaled with replicas, because metrics are kept per process.
- On `SIGTERM` the server finishes in-flight requests (up to 20 s).
- Keep `/metrics` and `/healthz` off the public ingress.
- The rate limit uses the connecting address. Behind a proxy, set it at the proxy.
