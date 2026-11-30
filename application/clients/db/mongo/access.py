from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from nuke_di import Client

from application.settings import Settings


class MongoClient(Client):
    def __init__(self) -> None:
        self._client: Optional[AsyncIOMotorClient] = None
        self.database: Optional[AsyncIOMotorDatabase] = None

    async def connect(self) -> None:
        settings = Settings()
        # pymongo waits 30s per operation for a server by default; a down Mongo should fail fast
        self._client = AsyncIOMotorClient(settings.mongo_url, serverSelectionTimeoutMS=1000)
        self.database = self._client[settings.MONGO_DB]

    async def disconnect(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None
        self.database = None
