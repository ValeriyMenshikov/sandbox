import json

from redis.asyncio.client import Redis

from application.data_access.redis.access import RedisClient
from application.di.types import NotSingletonClient
from application.services.users.schema import UserSchema, UsersSchema


class UsersCache(NotSingletonClient):
    """Redis-backed cache for the users listing/search endpoints.

    Takes the singleton `RedisClient` (not a raw `redis.asyncio.Redis`) so `DI.resolve` can
    build this from a type hint, matching the other `RedisClient`-consuming call sites
    (`application/data_access/redis/access.py`'s `get_redis_connection`). `NotSingletonClient`
    (not `Client`): a fresh `UsersCache` per resolution is correct here, it just wraps the one
    shared `RedisClient` singleton underneath.
    """

    def __init__(self, redis_client: RedisClient) -> None:
        self.redis_client = redis_client

    @property
    def redis(self) -> Redis:
        if self.redis_client.client is None:
            raise RuntimeError("RedisClient is not connected; DI.connect() must run before serving requests")
        return self.redis_client.client

    async def get_users(self) -> UsersSchema:
        async with self.redis as redis:
            tasks_json = await redis.lrange("tasks", 0, -1)
            return UsersSchema(users=[UserSchema.model_validate(json.loads(task)) for task in tasks_json])

    async def set_users_by_search(self, search: str, limit: int, offset: int, users_cache: UsersSchema) -> None:
        async with self.redis as redis:
            key = f"search:{search}:limit:{limit}:offset:{offset}"
            pipeline = redis.pipeline()
            for user in users_cache.users:
                pipeline.rpush(key, user.json())
            pipeline.expire(key, 20)
            await pipeline.execute()

    async def get_users_by_query_params(self, search: str, limit: int, offset: int) -> UsersSchema:
        async with self.redis as redis:
            key = f"search:{search}:limit:{limit}:offset:{offset}"
            tasks_json = await redis.lrange(key, 0, -1)
            return UsersSchema(users=[UserSchema.model_validate(json.loads(task)) for task in tasks_json])

    async def set_users(self, users: UsersSchema) -> None:
        users_json = [task.model_dump_json() for task in users.users]
        async with self.redis as redis:
            for task_json in users_json:
                await redis.pipeline().lpush("tasks", task_json).expire("tasks", 20).execute()
