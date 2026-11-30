"""Building the client is lazy: no ClickHouse needed."""

import asyncio

import pytest

from application.data_access.ch.access import ClickHouseClient


def test_ch_client_connect_then_disconnect_lifecycle() -> None:
    client = ClickHouseClient()
    assert client.client is None

    async def _run() -> None:
        await client.connect()
        assert client.client is not None

        await client.disconnect()
        assert client.client is None

    asyncio.run(_run())


def test_ch_client_connection_raises_before_connect() -> None:
    with pytest.raises(RuntimeError):
        _ = ClickHouseClient().connection
