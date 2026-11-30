"""The live stack answers on both surfaces and every APP_MAP mount."""

from __future__ import annotations

import httpx
import pytest

from application import APP_MAP

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("e2e_stack_ready")]


def test_sandbox_surface_serves_docs(sandbox_base_url: str) -> None:
    response = httpx.get(f"{sandbox_base_url}/docs", timeout=5.0)

    assert response.status_code == 200
    assert "swagger" in response.text.lower()


def test_dm_surface_serves_docs(dm_base_url: str) -> None:
    """5051 and 8085 are the same app."""
    response = httpx.get(f"{dm_base_url}/docs", timeout=5.0)

    assert response.status_code == 200
    assert "swagger" in response.text.lower()


@pytest.mark.parametrize("prefix", sorted(APP_MAP.keys()))
def test_every_mounted_prefix_is_reachable(sandbox_base_url: str, prefix: str) -> None:
    """`/{prefix}/docs` is the sub-app's own Swagger UI, so the mount reached the right app."""
    response = httpx.get(f"{sandbox_base_url}/{prefix}/docs", timeout=5.0)

    assert response.status_code == 200, f"prefix {prefix!r} did not resolve to a mounted app's /docs"
    assert "swagger" in response.text.lower()
