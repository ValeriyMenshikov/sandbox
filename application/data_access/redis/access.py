from typing import Optional

from nuke_di import Client
from redis import asyncio as redis

from application.settings import Settings


class RedisClient(Client):
    def __init__(self) -> None:
        self.client: Optional[redis.Redis] = None

    async def connect(self) -> None:
        settings = Settings()
        self.client = redis.Redis(host=settings.CACHE_HOST, port=settings.CACHE_PORT, db=settings.CACHE_DB)

    async def disconnect(self) -> None:
        if self.client is not None:
            # The types-redis stub predates `aclose()`
            await self.client.aclose()  # type: ignore[attr-defined]
        self.client = None

    @property
    def connection(self) -> redis.Redis:
        if self.client is None:
            raise RuntimeError("RedisClient is not connected; DI.connect() must run before serving requests")
        return self.client
