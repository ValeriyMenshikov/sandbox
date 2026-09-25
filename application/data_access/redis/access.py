from typing import Optional

from redis import asyncio as redis

from application.di import DI
from application.di.types import Client
from application.settings import Settings


class RedisClient(Client):
    """Singleton wrapping the redis-py async connection pool.

    A `redis.asyncio.Redis` instance already owns a connection pool meant to
    be shared, so this is a singleton `Client`: `connect()` creates the
    (lazily connecting) pool, `disconnect()` closes it.
    """

    def __init__(self) -> None:
        self.client: Optional[redis.Redis] = None

    async def connect(self) -> None:
        settings = Settings()
        self.client = redis.Redis(host=settings.CACHE_HOST, port=settings.CACHE_PORT, db=settings.CACHE_DB)

    async def disconnect(self) -> None:
        if self.client is not None:
            # `aclose()` is the real redis-py 5.x API (`close()` is a deprecated
            # alias for it); the installed `types-redis` stub predates it, hence
            # the ignore.
            await self.client.aclose()  # type: ignore[attr-defined]
        self.client = None


redis_client = DI.resolve(RedisClient)


async def get_redis_connection() -> redis.Redis:
    if redis_client.client is None:
        raise RuntimeError("RedisClient is not connected; DI.connect() must run before serving requests")

    return redis_client.client
