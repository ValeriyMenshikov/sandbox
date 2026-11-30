"""Fixtures for the live-stack tests: `docker compose up -d --wait`, then `uv run pytest tests/e2e -m e2e -v`.

`E2E_BASE_URL` / `E2E_DM_BASE_URL` point them at another server.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator

import httpx
import pytest

DEFAULT_SANDBOX_BASE_URL = "http://localhost:8085"
DEFAULT_DM_BASE_URL = "http://localhost:5051"

# The same check as the compose healthcheck of `api`
READINESS_PATH = "/docs"

# A cold start of the whole stack takes ~90s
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
    """The dm HTTP surface (host port 5051 by default), the same app as the sandbox one."""
    return os.environ.get("E2E_DM_BASE_URL", DEFAULT_DM_BASE_URL)


@pytest.fixture(scope="session")
def e2e_stack_ready(sandbox_base_url: str, dm_base_url: str) -> Iterator[None]:
    """Wait for both surfaces of `api`; on timeout, name the ones that did not answer and why."""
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
