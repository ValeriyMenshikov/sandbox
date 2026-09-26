from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from application.di import DI
from application.di.types import Client
from application.settings import Settings


class MongoClient(Client):
    """Singleton wrapping the motor async Mongo client/database handle.

    Motor's client already owns a connection pool meant to be shared across the app's lifetime,
    matching the same singleton-Client rationale as PgClient/RedisClient/ClickHouseClient.
    """

    def __init__(self) -> None:
        self._client: Optional[AsyncIOMotorClient] = None
        self.database: Optional[AsyncIOMotorDatabase] = None

    async def connect(self) -> None:
        settings = Settings()
        self._client = AsyncIOMotorClient(settings.mongo_url)
        self.database = self._client[settings.MONGO_DB]

    async def disconnect(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None
        self.database = None


mongo_client = DI.resolve(MongoClient)
