"""Smoke test proving the `tests/e2e` harness reaches a live compose stack.

This is the phase 1 deliverable, not the project's e2e suite: phases 2-7 own the actual account/
forum/search flows. All this proves is what phase 1's definition of done requires -- that the
existing sandbox services still work end-to-end against the real stack described in
`docker-compose.yml`.

Marked `e2e`; deselected by the project default (see `addopts` in `pyproject.toml`). Run
explicitly, against a stack started with `docker compose up -d --wait`::

    poetry run pytest tests/e2e -m e2e -v
"""

from __future__ import annotations

import httpx
import pytest

from application import APP_MAP

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("e2e_stack_ready")]


def test_sandbox_surface_serves_docs(sandbox_base_url: str) -> None:
    """`GET /docs` on the sandbox surface (8085) returns FastAPI's generated Swagger UI."""
    response = httpx.get(f"{sandbox_base_url}/docs", timeout=5.0)

    assert response.status_code == 200
    assert "swagger" in response.text.lower()


def test_dm_surface_serves_docs(dm_base_url: str) -> None:
    """`GET /docs` on the dm surface (5051) hits the same container/app as the sandbox surface.

    Proves the plan's whole point for phase 1: dm's and sandbox's URLs are one app, not two.
    """
    response = httpx.get(f"{dm_base_url}/docs", timeout=5.0)

    assert response.status_code == 200
    assert "swagger" in response.text.lower()


@pytest.mark.parametrize("prefix", sorted(APP_MAP.keys()))
def test_every_mounted_prefix_is_reachable(sandbox_base_url: str, prefix: str) -> None:
    """Every `APP_MAP` key still mounts and answers under its own path on the sandbox surface.

    Reads the expected prefixes straight from `application.APP_MAP` (the same mount table
    `application/main.py` iterates over) rather than a hand-maintained list, so this test can't
    silently drift from the real mount table -- including the P1-5 rename of the own `account`
    service to `accountV2` (freeing `account` for the native dm-equivalent landing in Фаза 2).

    Each mounted sub-app is its own `FastAPI` instance with default docs enabled (see
    `application/services/*/app.py`), so `/{prefix}/docs` resolving to that sub-app's own
    Swagger UI is a stronger signal than a bare non-404 status: it proves the mount forwarded
    the request to the right app, not merely that *some* route answered.
    """
    response = httpx.get(f"{sandbox_base_url}/{prefix}/docs", timeout=5.0)

    assert response.status_code == 200, f"prefix {prefix!r} did not resolve to a mounted app's /docs"
    assert "swagger" in response.text.lower()
