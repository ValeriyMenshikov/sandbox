"""RedisClient: connect() builds the pooled redis.asyncio.Redis, disconnect() closes it.

Constructing `redis.asyncio.Redis` is lazy -- no socket is opened until a command is
issued -- so this exercises the real client with no Redis server required.
"""

import asyncio

import pytest

from application.data_access.redis.access import RedisClient, get_redis_connection


def test_redis_client_connect_then_disconnect_lifecycle() -> None:
    client = RedisClient()
    assert client.client is None

    async def _run() -> None:
        await client.connect()
        assert client.client is not None

        await client.disconnect()
        assert client.client is None

    asyncio.run(_run())


def test_get_redis_connection_raises_before_di_connects() -> None:
    """Prove the real `get_redis_connection` fails loudly before DI connects.

    Uses the real, module-level `redis_client` singleton that `get_redis_connection`
    delegates to. Nothing in this test suite ever calls `DI.connect()` on the global
    `DI`, so it is guaranteed to still be unconnected here.
    """

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            await get_redis_connection()

    asyncio.run(_run())
