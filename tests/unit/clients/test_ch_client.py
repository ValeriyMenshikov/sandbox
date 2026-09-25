"""ClickHouseClient: connect() builds the pooled client, disconnect() closes it.

Constructing `httpx.AsyncClient`/`ChClient` is lazy -- no connection is opened until a
query is issued -- so this exercises the real client with no ClickHouse server
required.
"""

import asyncio

import pytest

from application.data_access.ch.access import ClickHouseClient, get_ch_client, get_ch_connection


def test_ch_client_connect_then_disconnect_lifecycle() -> None:
    client = ClickHouseClient()
    assert client.client is None

    async def _run() -> None:
        await client.connect()
        assert client.client is not None

        await client.disconnect()
        assert client.client is None

    asyncio.run(_run())


def test_get_ch_client_raises_before_di_connects() -> None:
    """Prove the real `get_ch_client` fails loudly before DI connects.

    Uses the real, module-level `ch_client` singleton. Nothing in this test suite
    ever calls `DI.connect()` on the global `DI`, so it is guaranteed to still be
    unconnected here.
    """

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            await get_ch_client()

    asyncio.run(_run())


def test_get_ch_connection_raises_before_di_connects() -> None:
    async def _run() -> None:
        with pytest.raises(RuntimeError):
            async for _ in get_ch_connection():
                pass

    asyncio.run(_run())
