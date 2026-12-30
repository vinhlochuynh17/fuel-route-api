# Fuel-Optimized Routing: System Design

Given a start and finish in the USA, the system returns the route on a map, the most cost-effective fuel stops and the total money spent on fuel.

## 1. Requirements

### 1.1 Functional requirements

- Take a start and a finish location, both within the USA.
- Return a map of the route.
- Show the optimal places to fuel up along the route, chosen mainly for cost based on fuel prices.
- Support a maximum vehicle range of 500 miles, with as many fuel stops as the route needs.
- Return the total money spent on fuel, at 10 miles per gallon.
- Use the supplied fuel price list.

**Extensions beyond the core:** configurable range and mileage, several price sources.

**Assumptions:** the tank starts empty, partial fills are allowed and fuel used on detours is ignored.

**Out of scope:** station list and price update APIs (not designed here), user accounts, live traffic, truck height and weight restrictions.

### 1.2 Non-functional requirements

| Attribute      | Target                                                                     |
| -------------- | -------------------------------------------------------------------------- |
| Correctness    | Never exceed the range; cheapest plan within the model                     |
| Latency        | p95 under 300 ms with a cached route, under 2 s otherwise                  |
| External calls | One map or routing call per request (never above three), using a free API  |
| Scalability    | 120 requests per second, 200,000 stations, 1 million price updates per day |
| Availability   | 99.9% in production, with self-hosted routing                              |
| Freshness      | New prices used within 5 minutes                                           |
| Degradation    | If routing or a price feed fails, serve cached routes and the last prices  |
| Framework      | Latest stable Django                                                       |

These are targets for the full design ([stage 2](#13-delivery-stages)). The 120 requests per second comes from 1 million requests a day (about 12 a second on average), times 10 for the peak. The repository is the stage 0 prototype: only its cached plans have been load tested (150 to 250 per second on one local container).

**Priority when goals conflict:** correctness > latency > availability > freshness > cost.

### 1.3 Delivery stages

The system grows in four stages. **This repository is stage 0.** This document describes the full design, sized for stage 2. Stage 0 handles about 1 new route per second because the public OSRM server's usage policy allows about one request per second; cached plans make no call and are much faster.

|                    | Stage 0: Prototype | Stage 1: Production  | Stage 2: High availability | Stage 3: Large scale     |
| ------------------ | ------------------ | -------------------- | -------------------------- | ------------------------ |
| **Status**         | Built              | Designed             | Designed                   | Designed                 |
| **Peak requests**  | 1 new route/s      | 20 per second        | 120 per second             | 1,000 per second or more |
| **API**            | 1 process          | 2 nodes              | 3 nodes, autoscaled        | Multiple regions         |
| **Cache**          | Memory or Redis    | Redis                | Redis with replica         | Redis per region         |
| **Cache preload**  | No                 | Popular routes       | Popular routes             | Popular routes per region |
| **Database**       | Single instance    | Primary with backups | Primary and replica        | Regional read replicas   |
| **Routing**        | Public OSRM        | Self-hosted          | 2 or more instances        | Pool per region          |
| **Ingestion**      | Manual command     | Scheduled job        | Queue and workers          | Streaming log            |
| **Database tables**| `station_tab` with price | All in section 5 | All in section 5       | All in section 5         |

## 2. Estimation and capacity planning

Design targets: 1 million plans and 1 million price updates a day, 200,000 stations.

### 2.1 Estimates and decisions

| Dimension      | Estimate                            | Decision                                  |
| -------------- | ----------------------------------- | ----------------------------------------- |
| Traffic        | 12 plans/s average, 120/s peak      | Cache reads, add stateless nodes          |
| Writes         | 12 price updates/s                  | No sharding                               |
| Bandwidth      | 30 KB per response, 29 Mbps at peak | Simplify and compress the route           |
| History        | 242 MB/day, 96 GB in 13 months      | Partition and compact to 33 GB (5.6)      |
| Station memory | 40 MB per process                   | Hold stations in memory                   |
| Cache memory   | About 7 GB                          | 16 GB Redis                               |
| CPU            | 50 ms per plan, 6 cores at peak     | A few API nodes are enough                |
| Routing        | 1.19 s per call, measured once      | Cache routes, self-host, use an async API |

### 2.2 Capacity at peak

| Component        | Size                      | Count                |
| ---------------- | ------------------------- | -------------------- |
| Load balancer    | Managed                   | 1                    |
| API node         | 8 vCPU, 16 GB             | 3                    |
| Redis            | 16 GB                     | 1 primary, 1 replica |
| PostgreSQL       | 4 vCPU, 16 GB, 150 GB SSD | 1 primary, 1 replica |
| Routing engine   | 8 vCPU, 32 GB or more     | 2                    |
| Ingestion worker | 4 vCPU, 8 GB              | 2                    |

**Scale out when:** API CPU above 60%, Redis or disk above 70%, or routing p95 above 500 ms.

## 3. High-level architecture

```mermaid
flowchart LR
    subgraph Ingestion
        Sources[CSV, partner APIs, price feeds] --> Worker[Validate, geocode, match]
        Worker --> DB[(PostgreSQL)]
        DB --> Publisher[Snapshot publisher]
        Publisher --> Snap[(Versioned snapshots)]
    end
    subgraph Serving
        Client --> LB[Load balancer] --> API[Stateless API nodes]
        API <--> Redis[(Redis)]
        API --> OSRM[[Routing engine]]
    end
    Snap -.reload.-> API
    Preload[Preload job] --> OSRM
    Preload --> Redis
```

Plan requests never query PostgreSQL. If ingestion fails, the API keeps serving the last good snapshot.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API node
    participant R as Redis
    participant O as Routing engine
    C->>A: Request a plan
    A->>A: Validate and geocode
    A->>R: Look up plan
    alt plan cached
        R-->>A: Plan
    else not cached
        A->>R: Look up route
        opt route not cached
            A->>O: One routing call
            O-->>A: Route and distance
        end
        A->>A: Find stations and optimize
        A->>R: Store route and plan
    end
    A-->>C: Plan and map link
```

## 4. API design

Response format, data types and error codes follow the [conventions](CONVENTIONS.md#api).

### 4.1 Endpoints

| Method | Path                      | Purpose                          | Auth     |
| ------ | ------------------------- | -------------------------------- | -------- |
| GET    | `/api/route/get-plan`     | Route, fuel stops and total cost | Public   |
| GET    | `/api/route/get-map`      | Map page for a plan              | Public   |

Two related APIs are **out of scope** and have no design here:

| Method | Path                      | Purpose                       | Status       |
| ------ | ------------------------- | ----------------------------- | ------------ |
| GET    | `/api/station/get-list`   | Stations with current prices  | Out of scope |
| POST   | `/api/price/batch-update` | Price sources send new prices | Out of scope |

### 4.2 Get route plan
**Method:** GET · **Path:** `/api/route/get-plan` · **Auth:** Public

Used by client applications to plan a trip.

**Request**

| Field         | Type   | Required | Description                                   |
| ------------- | ------ | -------- | --------------------------------------------- |
| `start`       | string | Yes      | `City, ST` or `lat,lon`, up to 100 characters |
| `finish`      | string | Yes      | Same format as `start`                        |
| `range_miles` | int    | No       | Vehicle range, 100 to 1,000, default 500      |
| `mpg`         | number | No       | Miles per gallon, 1 to 50, default 10         |

**Response `data`**

Money and prices are strings because floating-point numbers cannot hold every decimal value exactly. Miles, gallons and coordinates are numbers, so clients can calculate and draw with them directly.

| Field                                   | Type   | Description                    |
| --------------------------------------- | ------ | ------------------------------ |
| `distance_miles`                        | number | Driving distance               |
| `total_gallons`                         | number | Fuel bought for the trip       |
| `total_cost`                            | string | Total money spent on fuel      |
| `stops`                                 | array  | Fuel stops in driving order    |
| `stops[].station_id`                    | int    | Station identifier             |
| `stops[].station_name`                  | string | Station name                   |
| `stops[].city`, `stops[].state_code`    | string | Station location               |
| `stops[].latitude`, `stops[].longitude` | number | Map position                   |
| `stops[].route_mile`                    | number | Distance from the start        |
| `stops[].price_per_gallon`              | string | Price used in the plan         |
| `stops[].gallons`                       | number | Fuel bought at this stop       |
| `stops[].cost`                          | string | Money spent at this stop       |
| `route`                                 | object | GeoJSON line of the route      |
| `map_url`                               | string | Link to the map page           |
| `price_version`                         | string | Version of the price data used |
| `corridor_miles`                        | number | Search distance used, 10 or 25 |
| `start_price_estimated`                 | bool   | First tank priced from a station further along |
| `meta.external_calls`                   | int    | Routing calls made for this request |
| `meta.cached`                           | bool   | The whole plan came from cache |
| `meta.timings_ms`                       | object | Time spent in each step        |

**Notes:**

- **Stop cost:** stopping is not free, so the optimizer weighs a cost per stop (`STOP_COST` setting, default $5) against the fuel saved. It does not change how `total_cost` is counted: fuel only. If needed, this can grow into a per-request value or a limit on the number of stops.
- **No pagination:** `stops` and `route` are returned in full because the client needs all of them to draw the map. Trip length keeps them small: Seattle to Miami is about 27 KB compressed.

**Errors**

| Code                   | HTTP | Description                                |
| ---------------------- | ---- | ------------------------------------------ |
| `LOCATION_NOT_FOUND`   | 400  | The place is unknown                       |
| `LOCATION_AMBIGUOUS`   | 400  | The city needs a state                     |
| `LOCATION_OUTSIDE_USA` | 400  | The location is outside the USA            |
| `NO_STATION_IN_RANGE`  | 422  | Part of the route has no reachable station |
| `NO_ROUTE_FOUND`       | 422  | The places are not connected by road       |
| `ROUTING_UNAVAILABLE`  | 502  | No route could be obtained                 |

**Example request**

```
GET /api/route/get-plan?start=Chicago,IL&finish=Denver,CO
```

**Example response** (illustrative values)

```json
{
  "status": "OK",
  "data": {
    "distance_miles": 1000.0,
    "total_gallons": 100.0,
    "total_cost": "315.60",
    "stops": [
      {"station_id": 1001, "station_name": "Station A", "city": "Chicago", "state_code": "IL",
       "latitude": 41.88, "longitude": -87.63, "route_mile": 0,
       "price_per_gallon": "3.200", "gallons": 48.0, "cost": "153.60"},
      {"station_id": 1002, "station_name": "Station B", "city": "Omaha", "state_code": "NE",
       "latitude": 41.26, "longitude": -95.93, "route_mile": 480,
       "price_per_gallon": "3.100", "gallons": 48.0, "cost": "148.80"},
      {"station_id": 1003, "station_name": "Station C", "city": "Fort Morgan", "state_code": "CO",
       "latitude": 40.25, "longitude": -103.80, "route_mile": 960,
       "price_per_gallon": "3.300", "gallons": 4.0, "cost": "13.20"}
    ],
    "route": {"type": "LineString", "coordinates": [[-87.63, 41.88], [-104.99, 39.74]]},
    "map_url": "/api/route/get-map?start=Chicago,IL&finish=Denver,CO",
    "price_version": "42",
    "corridor_miles": 10,
    "start_price_estimated": false,
    "meta": {"external_calls": 1, "cached": false,
             "timings_ms": {"geocode": 0.1, "route": 1190.0, "optimize": 40.0}}
  }
}
```

### 4.3 Map page
**Method:** GET · **Path:** `/api/route/get-map` · **Auth:** Public

Takes the same request fields as get route plan and returns an HTML page that draws the route and numbered fuel stops. Errors are the same as get route plan.

## 5. Database design

### Overview

We use **PostgreSQL** for its widely supported index extensions. The [non-functional requirements](#12-non-functional-requirements) mean about 12 price updates a second, which fits on one primary with a replica, without sharding.

- **Core (built):** one table, a simplified `station_tab` that also holds the price.
- **Extended (not built):** several price sources and price history, in the other tables.
- **Reads:** plan requests never query the database; stations are held in memory.
- **Indexes:** only for frequent queries and uniqueness.
- **References:** no foreign key constraints, which keeps data migrations and backfills flexible. In Django they are `ForeignKey(..., db_constraint=False)`, so the application keeps them valid.

```mermaid
erDiagram
    station_tab ||..o{ station_source_ref_tab : station_id
    price_source_tab ||..o{ station_source_ref_tab : price_source_id
    station_tab ||..o{ current_price_tab : station_id
    price_source_tab ||..o{ current_price_tab : price_source_id
    station_tab ||..o{ price_observation_tab : station_id
    price_source_tab ||..o{ price_observation_tab : price_source_id
    station_tab ||..o{ price_weekly_tab : station_id
    price_source_tab ||..o{ price_weekly_tab : price_source_id
    price_source_tab ||..o{ ingest_reject_tab : price_source_id
    station_tab {
        int id PK
        int public_id UK
        varchar station_name
        varchar city
        char state_code
    }
    price_source_tab {
        int id PK
        varchar source_code UK
    }
    station_source_ref_tab {
        int id PK
        int price_source_id FK
        varchar external_id
        int station_id FK
    }
    current_price_tab {
        bigint id PK
        int station_id FK
        smallint fuel_kind
        int price_source_id FK
        numeric price
        bigint observed_at
    }
    price_observation_tab {
        bigint id PK
        bigint observed_at PK
        int station_id FK
        smallint fuel_kind
        int price_source_id FK
        numeric price
    }
    price_weekly_tab {
        int id PK
        int station_id FK
        smallint fuel_kind
        int price_source_id FK
        bigint week_start_at
        numeric avg_price
    }
    price_snapshot_tab {
        int id PK
        int snapshot_version UK
        varchar file_uri
    }
    ingest_reject_tab {
        int id PK
        int price_source_id FK
        varchar batch_ref
        jsonb raw_row
    }
```

Main columns only; the full definitions follow. `FK` marks a reference without a database constraint.

| Extension          | Used for                              |
| ------------------ | ------------------------------------- |
| PostGIS            | Match stations across sources by place |
| pg_trgm            | Match misspelled city names           |
| pg_partman         | Monthly history partitions            |
| pg_stat_statements | Find slow queries                     |

### Loading the price file

The supplied file needs cleaning before use:

- **Repeated stations:** rows for one station carry different prices and no timestamp, so the median is used.
- **Outside the USA:** 620 rows are skipped.
- **Unknown city:** 29 of 7,531 US rows have no matching place and are skipped.
- **Fuel type:** the file has none, so each station has one price.

The result is 6,598 stations.

### 5.1 station_tab

One row per fuel station: its name, address and position.

```sql
CREATE TABLE station_tab (
    id               INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    public_id        INTEGER      NOT NULL UNIQUE,
    station_name     VARCHAR(100) NOT NULL,
    street_address   VARCHAR(150) NOT NULL,
    city             VARCHAR(100) NOT NULL,
    state_code       CHAR(2)      NOT NULL,
    latitude         DOUBLE PRECISION,
    longitude        DOUBLE PRECISION,
    location         geography(Point, 4326),
    location_quality SMALLINT     NOT NULL DEFAULT 0,  -- 0 unknown, 1 city center, 2 exact
    created_at       BIGINT       NOT NULL,
    updated_at       BIGINT       NOT NULL,
    deleted_at       BIGINT
);
CREATE INDEX idx_station_state_city ON station_tab (state_code, city)    WHERE deleted_at IS NULL;
CREATE INDEX idx_station_city_trgm  ON station_tab USING gin (city gin_trgm_ops);
CREATE INDEX idx_station_location   ON station_tab USING gist (location);
```

- `public_id` keeps internal keys private.
- Partial indexes skip deleted rows.
- `location_quality` records how far a position can be trusted.

| Index                   | Query it serves                     | Why it helps                          |
| ----------------------- | ----------------------------------- | ------------------------------------- |
| `public_id` (unique)    | Look up a station from the API      | One row found directly                |
| `(state_code, city)`    | Stations in a city                  | Narrows by state, then city           |
| `city` trigram (GIN)    | Misspelled or partial city names    | A B-tree cannot do fuzzy matching     |
| `location` (GiST)       | Stations within a distance          | Searches by area, not by sorted value |

### 5.2 current_price_tab

The latest price of each station, fuel and source. Snapshots are built from it.

```sql
CREATE TABLE current_price_tab (
    id              BIGINT        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    station_id      INTEGER       NOT NULL,  -- station_tab.id
    fuel_kind       SMALLINT      NOT NULL,  -- 1 diesel, 2 gasoline
    price_source_id INTEGER       NOT NULL,  -- price_source_tab.id
    price           NUMERIC(12,8) NOT NULL CHECK (price > 0),
    observed_at     BIGINT        NOT NULL,
    created_at      BIGINT        NOT NULL,
    updated_at      BIGINT        NOT NULL,
    UNIQUE (station_id, fuel_kind, price_source_id)
) WITH (fillfactor = 90);
CREATE INDEX idx_current_source ON current_price_tab (price_source_id);
```

- One row per station, fuel and source, so its size does not grow with time.
- `updated_at` is not indexed: a full read takes 0.34 s, and updates avoid index writes (HOT).
- `NUMERIC` keeps prices exact.

| Index                                      | Query it serves                | Why it helps                          |
| ------------------------------------------ | ------------------------------ | ------------------------------------- |
| `(station_id, fuel_kind, price_source_id)` | Upsert and prices of a station | Finds the row to update; one per key  |
| `price_source_id`                          | Prices from one source         | Fast removal or audit of a bad source |

### 5.3 price_observation_tab

Every price ever received, for audit and price history.

```sql
CREATE TABLE price_observation_tab (
    id              BIGINT        GENERATED ALWAYS AS IDENTITY,
    station_id      INTEGER       NOT NULL,  -- station_tab.id
    fuel_kind       SMALLINT      NOT NULL,
    price_source_id INTEGER       NOT NULL,  -- price_source_tab.id
    price           NUMERIC(12,8) NOT NULL CHECK (price > 0),
    observed_at     BIGINT        NOT NULL,
    created_at      BIGINT        NOT NULL,
    updated_at      BIGINT        NOT NULL,
    PRIMARY KEY (id, observed_at),
    UNIQUE (price_source_id, station_id, fuel_kind, observed_at)
) PARTITION BY RANGE (observed_at);
CREATE INDEX idx_obs_station_time ON price_observation_tab (station_id, fuel_kind, observed_at);
```

- Append-only, so any past price can be explained.
- Monthly partitions make old data cheap to remove. PostgreSQL requires the partition column in unique keys.
- The unique key makes re-importing a feed safe.

| Index                                                   | Query it serves            | Why it helps                            |
| ------------------------------------------------------- | -------------------------- | --------------------------------------- |
| `(price_source_id, station_id, fuel_kind, observed_at)` | Re-import of a feed        | Rejects duplicates                      |
| `(station_id, fuel_kind, observed_at)`                  | Price history of a station | Equality columns first, then time range |

The history query takes 1.2 ms on 5 million rows with the second index.

### 5.4 Supporting tables

Extended scope, not built (as are 5.2 and 5.3): needed only for several price sources and price history.

| Table                    | Holds                               | Unique key                                  |
| ------------------------ | ----------------------------------- | ------------------------------------------- |
| `price_source_tab`       | Who sends prices, and their priority | Source code                                 |
| `station_source_ref_tab` | Each source's ID for our stations   | Source, external ID                         |
| `price_weekly_tab`       | Weekly min, average, max and last   | Station, fuel, source, week                 |
| `price_snapshot_tab`     | Published versions, for rollback    | Snapshot version                            |
| `ingest_reject_tab`      | Rows that failed validation         | None; looked up by source and batch         |

### 5.5 Write path

```sql
INSERT INTO price_observation_tab (...) VALUES (...)
ON CONFLICT (price_source_id, station_id, fuel_kind, observed_at) DO NOTHING;

INSERT INTO current_price_tab AS c (...) VALUES (...)
ON CONFLICT (station_id, fuel_kind, price_source_id) DO UPDATE
SET price = excluded.price, observed_at = excluded.observed_at, updated_at = excluded.updated_at
WHERE excluded.observed_at > c.observed_at;
```

### 5.6 Data retention and compaction

| Data           | Kept as                          | Retention      | Size                      |
| -------------- | -------------------------------- | -------------- | ------------------------- |
| Recent history | Every observation                | 3 months       | 22 GB                     |
| Older history  | Weekly summary                   | Months 4 to 13 | About 10 GB               |
| Raw archive    | Compressed files, object storage | 2 years        | Outside the database      |
| Snapshots      | All for 24 hours, then one a day | 13 months      | About 28 GB, object store |
| Rejected rows  | Original data                    | 30 days        | Small                     |

**Monthly job:** summarizes prices older than 3 months by week, archives the raw rows, and drops the partition only after verifying the archive.

## 6. Core algorithm

**Locate places:** geocoding is offline, using GeoNames data, so routing stays the only external call. The price file has no coordinates, so each station is placed at its city centre.

**Find candidate stations:** decode the route and search an in-memory grid index within a 10-mile corridor. If that leaves a gap longer than the range, search again within 25 miles.

**Price the first tank:** use the cheapest station in the first 10 miles of the route. If there is none, use the price of the first station on the route and set `start_price_estimated`.

**Chosen optimizer: dynamic programming over fuel stops.** It minimizes fuel cost plus the [stop cost](#42-get-route-plan) of each stop. For any set of stops, the cheapest plan either fills the tank or buys just enough to arrive empty, so each station has only a few states to keep.

It matched exhaustive search on random routes, with and without a stop cost.

| Alternative                 | Result                     | Speed                | When to choose it                |
| --------------------------- | -------------------------- | -------------------- | -------------------------------- |
| Greedy                      | Cheapest fuel, many stops  | Faster               | Stops cost nothing               |
| Shortest path over stations | Same, if states are exact  | Slower, more memory  | Routes with optional detours     |
| Linear programming          | Cannot count stops alone   | Slower, needs solver | Many extra constraints           |
| Cheapest station in range   | Can cost more              | Fast                 | Not recommended                  |

**CPU cost:** this step is CPU-bound, with no I/O. Finding stations and optimizing took 26 to 96 ms on three routes of 1,000 to 3,300 miles. It runs in a worker thread so the server stays responsive, but Python's GIL limits each process to about one core, so it scales by adding processes, and a cached plan skips it.

**Possible improvements** (not built), if this step becomes the bottleneck:

| Improvement                                  | Gain                                     | Trade-off                  |
| -------------------------------------------- | ---------------------------------------- | -------------------------- |
| Cache the stations found along each route    | A price change only reruns the optimizer | More cache memory          |
| Skip a station with a cheaper one close by   | Fewer stations to evaluate               | Plan may cost a little more |
| Rewrite the optimizer in a compiled language | Faster, with the same results            | Harder build and upkeep    |

**Safety margin:** plan with 96% of the range while station positions are approximate.

## 7. Performance and scaling

Routing dominates the latency of a new route, so the design removes every other wait and avoids repeating that call. The [delivery stages](#13-delivery-stages) show what changes as traffic grows.

### 7.1 Latency budget for a new route

| Step                   | Budget                      | How                                              |
| ---------------------- | --------------------------- | ------------------------------------------------ |
| Validate and geocode   | 1 ms                        | In-memory place index                            |
| Cache lookups          | 5 ms                        | Redis                                            |
| Routing call           | 1.2 s public, measured once | Pooled keep-alive connection, polyline6, timeout |
| Station search         | 50 ms                       | Grid index built at startup                         |
| Optimize               | 100 ms                      | Dynamic programming, in a worker thread          |
| Serialize and compress | 20 ms                       | Simplified route geometry, gzip                  |

A cached plan skips everything after the cache lookup.

### 7.2 Caching

The routing call is the expensive step (about 1.2 s, rate limited), so routes and plans are cached separately.

| Cache | Key                                                | Lifetime   |
| ----- | -------------------------------------------------- | ---------- |
| Route | Start and finish coordinates, routing server       | 24 hours   |
| Plan  | Route, range, mpg, stop cost, price version        | 5 minutes  |

- **Invalidation:** new prices change the plan key, so nothing is deleted. Routes stay: **a price update costs CPU, never routing calls.**
- **Hit rate sets routing load:** at 120 plans per second, a 50% route hit rate means 60 routing calls per second, and 99% means 1.2.
- **Stampedes:** identical requests in one process share one call; across nodes, use a Redis lock. A scheduled job refreshes the top 1,000 routes before they expire.
- **Failures:** without Redis, plans are still computed. If routing is down, cached routes still work.

**Not built yet:** Redis lock, preload, compression (needed to fit 100,000 routes in 7 GB), a format version in keys and a short Redis timeout (0.5 s per call today).

### 7.3 Bottlenecks as traffic grows

| Order | Bottleneck             | Signal                       | Action                                   |
| ----- | ---------------------- | ---------------------------- | ---------------------------------------- |
| 1     | Public routing limits  | Errors, throttling           | Self-host the routing engine             |
| 2     | Routing CPU and memory | Rising latency               | Add instances, precompute popular routes |
| 3     | API CPU                | High latency on cache misses | Add stateless nodes                      |
| 4     | Cache memory           | Evictions                    | Compress, then shard                     |
| 5     | History size           | Slow maintenance             | Compact and archive                      |

### 7.4 Trade-offs

| Decision                          | Performance gain                               | Cost                                  | Alternative                   |
| --------------------------------- | ---------------------------------------------- | ------------------------------------- | ----------------------------- |
| Async API on ASGI                 | Workers are not blocked while routing responds | More care with blocking code          | Synchronous API               |
| In-memory station index           | No database on the request path                | Each process holds a copy and reloads | Query PostGIS per request     |
| Two-level cache                   | Repeat trips need no routing call              | Memory, and invalidation logic        | Cache the final response only |
| Merge identical requests          | One routing call for many callers              | Coordination across nodes             | Let each request call         |
| 5-minute price batches            | High cache hit rate                            | Prices up to 5 minutes old            | Invalidate per station        |
| Self-hosted routing in production | No public network hop or throttling            | Server and map upkeep                 | Public or paid API            |
| Dynamic programming optimizer     | Far fewer stops for almost the same fuel cost  | Up to 100 ms on long routes           | Greedy                        |

## 8. Reliability, security and observability

| Failure               | Response                                                 |
| --------------------- | -------------------------------------------------------- |
| Routing slow or down  | Timeout, one retry, circuit breaker, serve cached routes |
| Bad price feed        | Hold rejected rows, keep the last snapshot, alert        |
| Redis down            | Compute without cache and limit load on routing          |
| API node or zone lost | Load balancer removes it                                 |
| Database primary lost | Fail over to the replica                                 |

| Area     | Measures                                                                    |
| -------- | --------------------------------------------------------------------------- |
| Security | Input limits, rate limiting, fixed routing host, Content-Security-Policy |
| Metrics  | Latency per step, cache hit rate, routing errors, price age, rejected rows  |
| Alerts   | p95 latency, error rate, stale snapshot, disk and replication lag           |
