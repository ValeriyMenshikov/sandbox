"""`UsersCache`: now takes the singleton `RedisClient`, not a raw `redis.asyncio.Redis`.

Proves the redesigned constructor wires through `DI.resolve` with a mocked `RedisClient` (no
live Redis), and that `UsersCache` fails loudly -- like every other `RedisClient`/`PgClient`
consumer in this codebase -- if used before `DI.connect()` has run.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.data_access.redis.access import RedisClient
from application.di.core import Dependencies
from application.services.users.repository.users_cache import UsersCache
from application.services.users.schema import UserSchema, UsersSchema


def test_users_cache_resolves_through_di_with_a_mocked_redis_client() -> None:
    deps = Dependencies()
    mock_redis_client = MagicMock(spec=RedisClient)
    mock_redis_client.client = None
    deps.mock(RedisClient, mock_redis_client)

    cache = deps.resolve(UsersCache)

    assert isinstance(cache, UsersCache)
    assert cache.redis_client is mock_redis_client


def test_users_cache_raises_before_the_redis_client_is_connected() -> None:
    redis_client = RedisClient()
    assert redis_client.client is None
    cache = UsersCache(redis_client)

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            await cache.get_users()

    asyncio.run(_run())


def test_users_cache_get_users_reads_from_the_mocked_redis_connection() -> None:
    redis_client = RedisClient()
    fake_redis = AsyncMock()
    fake_redis.__aenter__.return_value = fake_redis
    fake_redis.__aexit__.return_value = None
    fake_user = UserSchema(login="alice", name="Alice", location=None, icq=None, skype=None, info=None)
    fake_redis.lrange.return_value = [fake_user.model_dump_json()]
    redis_client.client = fake_redis

    cache = UsersCache(redis_client)

    async def _run() -> UsersSchema:
        return await cache.get_users()

    result = asyncio.run(_run())

    assert result.users[0].login == "alice"
    fake_redis.lrange.assert_awaited_once_with("tasks", 0, -1)
