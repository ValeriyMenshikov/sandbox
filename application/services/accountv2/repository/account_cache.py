import json

from nuke_di import Client
from redis.asyncio.client import Redis

from application.data_access.redis.access import RedisClient
from application.services.account.schema import UserDetailsEnvelope


class AccountCache(Client):
    def __init__(self, redis_client: RedisClient) -> None:
        self.redis_client = redis_client

    @property
    def redis(self) -> Redis:
        return self.redis_client.connection

    async def get_login(self, token: str) -> str | None:
        async with self.redis as redis:
            login = await redis.get(f"login:{token}")
            return login.decode("utf-8") if login else None

    async def set_login(self, token: str, login: str) -> None:
        async with self.redis as redis:
            await redis.setex(f"login:{token}", 20, login)

    async def get_account_info(self, login: str) -> UserDetailsEnvelope | None:
        async with self.redis as redis:
            details = await redis.get(f"user:{login}:details")
            return UserDetailsEnvelope.model_validate(json.loads(details)) if details else None

    async def set_account_info(self, user_details: UserDetailsEnvelope) -> None:
        async with self.redis as redis:
            key = f"user:{user_details.resource.login}:details"
            await redis.pipeline().set(key, json.dumps(user_details.dump())).expire(key, 20).execute()

    async def set_delete_account_token(self, token: str, delete_token: bytes) -> None:
        async with self.redis as redis:
            await redis.setex(f"delete_account:{token}", 360, delete_token)

    async def get_delete_account_token(self, token: str) -> str | None:
        async with self.redis as redis:
            delete_token = await redis.get(f"delete_account:{token}")
            return delete_token.decode("utf-8") if delete_token else None
