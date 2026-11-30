"""Building the pool is lazy: no Redis needed."""

import asyncio

import pytest

from application.data_access.redis.access import RedisClient


def test_redis_client_connect_then_disconnect_lifecycle() -> None:
    client = RedisClient()
    assert client.client is None

    async def _run() -> None:
        await client.connect()
        assert client.client is not None

        await client.disconnect()
        assert client.client is None

    asyncio.run(_run())


def test_redis_client_connection_raises_before_connect() -> None:
    with pytest.raises(RuntimeError):
        _ = RedisClient().connection
