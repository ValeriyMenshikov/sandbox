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
    "dm_api_forum",
}


def test_app_map_keys_are_pinned() -> None:
    assert set(APP_MAP.keys()) == EXPECTED_APP_MAP_KEYS


def test_app_map_account_v1_emulates_dm_account() -> None:
    from application.services.account.app import app as dm_account_app

    assert APP_MAP["accountV1"] is dm_account_app


def test_app_map_dm_forum_prefix_was_not_renamed_ahead_of_its_phase() -> None:
    """Renamed to `forum` in Фаза 4."""
    assert "dm_api_forum" in APP_MAP
