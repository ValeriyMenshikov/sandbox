from typing import Any

from nuke_di import Client

from application.clients.db.mongo.access import MongoClient
from application.services.dm.users import UserSettings

COLLECTION = "UserSettings"


class UserSettingsRepository(Client):
    """dm keeps user settings in Mongo; a user without a document has the defaults."""

    def __init__(self, mongo_client: MongoClient) -> None:
        self._mongo_client = mongo_client

    @property
    def _collection(self) -> Any:
        assert self._mongo_client.database is not None, "MongoClient is not connected"
        return self._mongo_client.database[COLLECTION]

    async def get(self, user_id: Any) -> UserSettings:
        document = await self._collection.find_one({"_id": str(user_id)})
        return UserSettings.model_validate(document["settings"]) if document else UserSettings()

    async def save(self, user_id: Any, settings: UserSettings) -> None:
        await self._collection.replace_one(
            {"_id": str(user_id)}, {"_id": str(user_id), "settings": settings.model_dump()}, upsert=True
        )
