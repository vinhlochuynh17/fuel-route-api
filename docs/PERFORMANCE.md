# Performance

How fast the system is, why the optimizer was chosen, and how to measure it again. Targets are in the [test plan](TEST_PLAN.md#performance).

## Optimizer benchmark

```bash
make bench                                               # offline, no database
make profile                                             # adds a pyinstrument call tree
```

The same candidate stations go to each algorithm, on saved routes. **With stops** adds $5 for each stop. Lower is better.

| Route | Algorithm | Fuel | Stops | With stops | Time |
|---|---|---|---|---|---|
| Chicago to Denver | **Dynamic programming** | $293.93 | 4 | **$313.93** | 4 ms |
| | Greedy | $292.98 | 10 | $342.98 | 0.1 ms |
| | Cheapest in range | $315.99 | 3 | $330.99 | 0.1 ms |
| New York to Los Angeles | **Dynamic programming** | $855.31 | 8 | **$895.31** | 16 ms |
| | Greedy | $848.59 | 19 | $943.59 | 0.2 ms |
| | Cheapest in range | $857.59 | 14 | $927.59 | 0.2 ms |
| Seattle to Miami | **Dynamic programming** | $1,019.61 | 9 | **$1,064.61** | 11 ms |
| | Greedy | $1,011.10 | 20 | $1,111.10 | 0.3 ms |
| | Cheapest in range | $1,037.83 | 12 | $1,097.83 | 0.2 ms |

- **Why dynamic programming:** it is the only one that weighs the cost of stopping, so it has the lowest total.
- **Correctness check:** with no stop cost it gives the same result as greedy on all three routes.
- **Price of the choice:** it is about 50 times slower than greedy, but still under 20 ms.

## Where the time goes

A new plan, without the routing call:

| Route | Decode and resample | Station search | Optimizer |
|---|---|---|---|
| Chicago to Denver | 11 ms | 4 ms | 4 ms |
| New York to Los Angeles | 39 ms | 9 ms | 16 ms |
| Seattle to Miami | 38 ms | 8 ms | 11 ms |

Route decoding is still the largest part: a long route has about 35,000 points, and each one is read in Python.

## Load test

[Locust](https://locust.io/) sends cached plans from 20 concurrent users for 60 seconds ([locustfile](../load/locustfile.py)). Raise the rate limit first:

```bash
RATE_LIMIT_PER_MINUTE=100000000 make up
make load
```

One local container, with the load generator on the same machine. Both routes ran in one mixed test.

| Cached plan | Requests per second | p95 | Failures |
|---|---|---|---|
| Chicago to Denver | 99 | 130 ms | 0 |
| New York to Los Angeles | 100 | 140 ms | 0 |
| **Total** | **199** | **140 ms** | **0 of 11,942** |

Only the warm-up reaches the public routing server. New routes are not load tested, because that server allows about one request per second.

Benchmark times are medians of single-threaded runs on a laptop. They show relative cost, not capacity.
