"""APP_MAP keys are URL prefixes of the sandbox surface (frozen contract)."""

from __future__ import annotations

from application import APP_MAP

EXPECTED_APP_MAP_KEYS = {
    "register",
    "users",
    "auth",
    "mail",
    "accountV2",
    "broker",
    "admin",
    "accountV1",
    "forum",
}


def test_app_map_keys_are_pinned() -> None:
    assert set(APP_MAP.keys()) == EXPECTED_APP_MAP_KEYS


def test_app_map_v1_apps_serve_the_dm_routes() -> None:
    paths = {getattr(route, "path", "") for route in APP_MAP["accountV1"].routes}
    assert "/v1/account/login" in paths
    assert "/v1/fora/{id}/topics" in {getattr(route, "path", "") for route in APP_MAP["forum"].routes}
