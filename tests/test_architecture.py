"""The layer and app rules in docs/CONVENTIONS.md, checked on every import."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Pure Python: no framework, database or network. It may import only other pure code.
PURE = ("apps.route.domain", "apps.station.stations", "common.geo", "common.errors")
SHARED = (*PURE, "common", "apps.route.core.metrics")
# What each layer of the route app may import besides SHARED. core wires things up.
LAYERS = {
    "integrations": ("apps.route.integrations",),
    "services": ("apps.route.integrations", "apps.route.services"),
    "api": ("apps.route.services", "apps.route.api", "apps.route.core"),
}
FRAMEWORKS = ("django", "rest_framework", "httpx", "redis", "psycopg", "prometheus_client")


def imports(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names += [f"{node.module}.{alias.name}" for alias in node.names]
    return names


def within(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes)


def modules(dotted: str) -> list[Path]:
    path = ROOT.joinpath(*dotted.split("."))
    found = list(path.rglob("*.py")) if path.is_dir() else [path.with_suffix(".py")]
    assert found and all(module.exists() for module in found), dotted
    return found


def broken(dotted: str, allowed: tuple[str, ...]) -> list[str]:
    """First-party imports under `dotted` that are not allowed."""
    return [
        f"{module.name}: {name}"
        for module in modules(dotted)
        for name in imports(module)
        if within(name, ("apps", "common")) and not within(name, allowed)
    ]


@pytest.mark.parametrize("part", PURE)
def test_pure_code_stays_pure(part: str) -> None:
    assert broken(part, PURE) == []
    assert [n for m in modules(part) for n in imports(m) if within(n, FRAMEWORKS)] == []


@pytest.mark.parametrize("layer", LAYERS)
def test_route_layers_import_only_what_they_may(layer: str) -> None:
    assert broken(f"apps.route.{layer}", (*SHARED, *LAYERS[layer])) == []


def test_station_knows_nothing_about_route() -> None:
    assert broken("apps.station", ("apps.station", "common")) == []


def test_common_imports_no_app() -> None:
    assert broken("common", ("common",)) == []
