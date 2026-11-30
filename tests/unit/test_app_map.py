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
    "account",
    "dm_api_forum",
}


def test_app_map_keys_are_pinned() -> None:
    assert set(APP_MAP.keys()) == EXPECTED_APP_MAP_KEYS


def test_app_map_account_key_now_serves_the_native_implementation() -> None:
    assert "account" in APP_MAP
    assert "dm_api_account" not in APP_MAP


def test_app_map_dm_forum_prefix_was_not_renamed_ahead_of_its_phase() -> None:
    """Renamed to `forum` in Фаза 4."""
    assert "dm_api_forum" in APP_MAP
