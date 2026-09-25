"""Pins the mount table in `application.APP_MAP`.

`application/main.py` mounts every `APP_MAP` entry at `/{key}`, so a key *is* a URL prefix on
the sandbox surface (`:8085`). This test exists specifically to catch an accidental rename: the
plan (Фаза 1, bullet 5) renamed the own `account` service to `accountV2` to free the `account`
name for the native dm-equivalent implementation landing in Фаза 2. If a future change silently
renames a key -- including re-colliding `accountV2` back to `account`, or touching
`dm_api_account`/`dm_api_forum` ahead of their own phases -- this test fails fast instead of the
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
    "dm_api_account",
    "dm_api_forum",
}


def test_app_map_keys_are_pinned() -> None:
    assert set(APP_MAP.keys()) == EXPECTED_APP_MAP_KEYS


def test_app_map_account_key_was_freed_for_phase_2() -> None:
    """`account` is deliberately absent: Фаза 2 reclaims it for the native dm-equivalent."""
    assert "account" not in APP_MAP


def test_app_map_dm_prefixes_were_not_renamed_ahead_of_their_phase() -> None:
    """`dm_api_account` (Фаза 2) and `dm_api_forum` (Фаза 4) rename later -- not here."""
    assert "dm_api_account" in APP_MAP
    assert "dm_api_forum" in APP_MAP
