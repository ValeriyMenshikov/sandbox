"""Pins the mount table in `application.APP_MAP`.

`application/main.py` mounts every `APP_MAP` entry at `/{key}`, so a key *is* a URL prefix on
the sandbox surface (`:8085`). This test exists specifically to catch an accidental rename: the
plan (Фаза 1, bullet 5) renamed the own `account` service to `accountV2` to free the `account`
name for the native dm-equivalent implementation, which Фаза 2 Task 13 then landed --
`dm_api_account`'s old APP_MAP slot is now served by the native `account` app instead. If a
future change silently renames a key -- including re-colliding `accountV2` back to `account`,
or touching `dm_api_forum` ahead of its own phase -- this test fails fast instead of the
breakage surfacing only against a live stack.

No infrastructure is required: importing `application` resolves every service's FastAPI `app`
object, but does not connect anything (that only happens in `application.main.lifespan`).
"""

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
    """Фаза 2 Task 13 reclaimed `account` for the native dm-equivalent app."""
    assert "account" in APP_MAP
    assert "dm_api_account" not in APP_MAP


def test_app_map_dm_forum_prefix_was_not_renamed_ahead_of_its_phase() -> None:
    """`dm_api_forum` (Фаза 4) renames later -- not here."""
    assert "dm_api_forum" in APP_MAP
