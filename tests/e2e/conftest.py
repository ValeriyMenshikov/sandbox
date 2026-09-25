"""Shared fixtures for `tests/e2e/`.

These tests run against a live `docker compose` stack (see `docker-compose.yml`) rather than
in-process. They are marked `e2e` and excluded by the project default (see the `addopts` in
`pyproject.toml`), so a developer with no Docker running never sees them fail -- they are
deselected, not skipped-with-noise, and never even attempt a connection.

To actually run them::

    docker compose up -d --wait
    poetry run pytest tests/e2e -m e2e -v

Base URLs default to the compose file's published ports (`api` on host 8085 and 5051, both
mapping to container port 8085 -- see docker-compose.yml's comment on why both exist: one app,
two historical surfaces). Override with `E2E_BASE_URL` / `E2E_DM_BASE_URL` to point the same
suite at the owner's server later.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator

import httpx
import pytest

DEFAULT_SANDBOX_BASE_URL = "http://localhost:8085"
DEFAULT_DM_BASE_URL = "http://localhost:5051"

# Matches the `api` service's own docker-compose healthcheck (`GET /docs`), so "the stack is
# ready" means the same thing here as it does to Docker.
READINESS_PATH = "/docs"

# A measured cold start of the full 14-service compose stack (docker compose down -v; up -d;
# time to `api` healthy) took ~90s, dominated by kafka/opensearch/opensearch-dashboards
# health-starting periods (see docker-compose.yml review and the P1-4 report). 180s is a ~2x
# margin on that measurement -- enough that the natural workflow of `docker compose up -d`
# immediately followed by `pytest tests/e2e -m e2e` (no manual pre-polling) waits out a real
# cold start instead of misreporting it as a broken dependency.
DEFAULT_READY_TIMEOUT_SECONDS = 180.0
DEFAULT_READY_POLL_INTERVAL_SECONDS = 1.0


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return float(raw) if raw else default


@pytest.fixture(scope="session")
def sandbox_base_url() -> str:
    """The sandbox HTTP surface (host port 8085 by default)."""
    return os.environ.get("E2E_BASE_URL", DEFAULT_SANDBOX_BASE_URL)


@pytest.fixture(scope="session")
def dm_base_url() -> str:
    """The legacy dm HTTP surface (host port 5051 by default) -- same container as sandbox."""
    return os.environ.get("E2E_DM_BASE_URL", DEFAULT_DM_BASE_URL)


@pytest.fixture(scope="session")
def e2e_stack_ready(sandbox_base_url: str, dm_base_url: str) -> Iterator[None]:
    """Block until both published surfaces of `api` answer, or fail with a named diagnostic.

    The app is fail-fast: if Kafka/Postgres/Redis/ClickHouse was not reachable at boot, `api`
    raises `SystemExit` and the container is simply gone. Without this fixture, a test hitting
    that state would see a bare `ConnectionRefused`, which tells a developer nothing about
    *why*. This fixture instead polls up to `E2E_READY_TIMEOUT` seconds (default 180s --
    ~2x a measured ~90s cold start of the full compose stack) and, on timeout, raises a
    failure naming exactly which surface(s) were unreachable and the last error seen for each.
    """
    timeout = _env_float("E2E_READY_TIMEOUT", DEFAULT_READY_TIMEOUT_SECONDS)
    interval = _env_float("E2E_READY_POLL_INTERVAL", DEFAULT_READY_POLL_INTERVAL_SECONDS)
    targets = {
        "sandbox surface (8085)": f"{sandbox_base_url}{READINESS_PATH}",
        "dm surface (5051)": f"{dm_base_url}{READINESS_PATH}",
    }

    deadline = time.monotonic() + timeout
    last_errors: dict[str, str] = {}
    while True:
        last_errors = {}
        for name, url in targets.items():
            try:
                response = httpx.get(url, timeout=2.0)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                last_errors[name] = f"{type(exc).__name__}: {exc}"
        if not last_errors:
            yield
            return
        if time.monotonic() >= deadline:
            break
        time.sleep(interval)

    unreachable = "\n".join(f"  - {name} ({targets[name]}): {last_errors[name]}" for name in last_errors)
    pytest.fail(
        f"e2e stack not ready after {timeout:.0f}s waiting on {READINESS_PATH}. Unreachable:\n"
        f"{unreachable}\n\n"
        "Is the compose stack up? Try `docker compose up -d --wait` and `docker compose ps` "
        "to see which service is unhealthy (the app is fail-fast: if Kafka/Postgres/Redis/"
        "ClickHouse was not ready at boot, the `api` container exits and is simply gone).",
        pytrace=False,
    )
