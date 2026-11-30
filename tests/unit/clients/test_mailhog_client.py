"""The httpx client is lazy: no Mailhog needed."""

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
    client = MailhogApi()

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            await client.get_api_v2_messages(limit=10)

    asyncio.run(_run())


def test_mailhog_client_is_di_mockable_for_service_level_tests() -> None:
    from unittest.mock import AsyncMock

    from nuke_di import Dependencies

    deps = Dependencies()
    mock_instance = AsyncMock(spec=MailhogApi)

    returned = deps.mock(MailhogApi, mock_instance)
    assert returned is mock_instance

    def entrypoint(mail_api: MailhogApi) -> MailhogApi:
        return mail_api

    result = deps.inject(entrypoint)()
    assert result is mock_instance
