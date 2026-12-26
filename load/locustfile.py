"""Load test of cached plans. The warm-up is the only traffic that reaches the routing server."""

import random
import time
from typing import Any

import requests
from locust import FastHttpUser, constant, events, task

ROUTES = {
    "Chicago to Denver": {"start": "Chicago,IL", "finish": "Denver,CO"},
    "New York to Los Angeles": {"start": "New York,NY", "finish": "Los Angeles,CA"},
}
PLAN = "/api/route/get-plan"


@events.init.add_listener  # blocks until done, before any user starts
def warm_up(environment: Any, **_: Any) -> None:
    for params in ROUTES.values():
        requests.get(
            (environment.host or Client.host) + PLAN, params=params, timeout=30
        ).raise_for_status()
        time.sleep(1.1)  # the public routing server allows about one request per second


class Client(FastHttpUser):
    host = "http://localhost:8000"
    wait_time = constant(0)

    @task
    def cached_plan(self) -> None:
        name, params = random.choice(list(ROUTES.items()))  # noqa: S311
        with self.client.get(PLAN, params=params, name=name, catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"HTTP {response.status_code}")
            elif not response.json()["data"]["meta"]["cached"]:
                # A miss would call the routing server again, so it is not this test.
                response.failure("not cached")
