"""MailhogApi: converted from a per-`Depends`-construction `BaseClient` into a `Client`.

`connect()` now builds a persistent `httpx.AsyncClient` from `Settings()` directly (mirroring
`PgClient`/`RedisClient`/`ClickHouseClient`'s own `connect()`), `disconnect()` closes it.
`AsyncClient(base_url=...)` is lazy -- constructing it performs no I/O -- so this exercises the
real client with no Mailhog server required, same shape as
`tests/unit/clients/test_pg_client.py`/`test_redis_client.py`/`test_ch_client.py`.
"""

import asyncio

import pytest

from application.clients.http.mailhog.apis.mailhog_api import MailhogApi


def test_mailhog_client_connect_then_disconnect_lifecycle() -> None:
    client = MailhogApi()
    assert client.session is None

    async def _run() -> None:
        await client.connect()
        assert client.session is not None

        await client.disconnect()
        assert client.session is None

    asyncio.run(_run())


def test_mailhog_client_uses_settings_derived_host() -> None:
    from application.settings import Settings

    client = MailhogApi()
    assert client.host == Settings().HTTP_MAILHOG


def test_mailhog_client_raises_before_di_connects() -> None:
    """`_send_request` must fail loudly, not dereference a `None` session.

    This applies to every `get_api_*`/`delete_api_*` call, before `connect()` has run.
    """
    client = MailhogApi()

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            await client.get_api_v2_messages(limit=10)

    asyncio.run(_run())


def test_mailhog_client_is_di_mockable_for_service_level_tests() -> None:
    """Same shape as `test_kafka_producer.py`'s DI-mockability test.

    Proves `MailhogApi` can be swapped for a mock via `Dependencies.mock`, the pattern
    `mail/app.py`'s route handlers rely on being possible for callers, even though this task's
    own route tests instead monkeypatch the module-level singleton directly (see
    `tests/unit/services/mail/test_mail_app.py`).
    """
    from unittest.mock import AsyncMock

    from application.di.core import Dependencies

    deps = Dependencies()
    mock_instance = AsyncMock(spec=MailhogApi)

    returned = deps.mock(MailhogApi, mock_instance)
    assert returned is mock_instance

    def entrypoint(mail_api: MailhogApi) -> MailhogApi:
        return mail_api

    result = deps.inject(entrypoint)()
    assert result is mock_instance
