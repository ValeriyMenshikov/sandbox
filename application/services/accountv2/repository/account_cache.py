import json

from nuke_di import Client
from redis.asyncio.client import Redis

from application.clients.http.dm_api_account.models.api_models import UserDetailsEnvelope
from application.data_access.redis.access import RedisClient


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

    async def get_account_info(self, login: str) -> UserDetailsEnvelope:
        async with self.redis as redis:
            key = f"user:{login}:details"
            details = await redis.get(key)
            if isinstance(details, str):
                return UserDetailsEnvelope.model_validate(json.loads(details))
            raise TypeError("Account info not found")

    async def set_account_info(self, user_details: UserDetailsEnvelope) -> None:
        async with self.redis as redis:
            if user_details is not None and user_details.resource is not None:
                login = user_details.resource.login
                key = f"user:{login}:details"
                await redis.pipeline().set(key, user_details.json()).expire(key, 20).execute()
                return
            raise TypeError("Account info not found")

    async def set_delete_account_token(self, token: str, delete_token: bytes) -> None:
        async with self.redis as redis:
            await redis.setex(f"delete_account:{token}", 360, delete_token)

    async def get_delete_account_token(self, token: str) -> str | None:
        async with self.redis as redis:
            delete_token = await redis.get(f"delete_account:{token}")
            return delete_token.decode("utf-8") if delete_token else None
