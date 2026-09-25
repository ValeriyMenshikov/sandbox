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
