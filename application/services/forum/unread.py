import uuid
from datetime import datetime, timezone
from typing import Any

from nuke_di import Client

from application.clients.db.mongo.access import MongoClient

COLLECTION = "UnreadCounters"
ENTRY_MESSAGE = 0
# dm's per-entity counter row that every user's own row starts from
EVERYONE = str(uuid.UUID(int=0))


class UnreadCounters(Client):
    """dm's UnreadCounters: per topic, one row for everyone and one per user who has read it.

    A user's unread count is the smallest counter among their row and everyone's row.
    """

    def __init__(self, mongo_client: MongoClient) -> None:
        self._mongo_client = mongo_client

    @property
    def _collection(self) -> Any:
        assert self._mongo_client.database is not None, "MongoClient is not connected"
        return self._mongo_client.database[COLLECTION]

    def _row(self, user_id: str, entity_id: uuid.UUID, parent_id: uuid.UUID) -> dict[str, Any]:
        return {
            "UserId": user_id,
            "EntityId": str(entity_id),
            "ParentId": str(parent_id),
            "EntryType": ENTRY_MESSAGE,
            "LastRead": datetime.now(timezone.utc),
            "Counter": 0,
            "IsRemoved": False,
        }

    async def create(self, topic_id: uuid.UUID, forum_id: uuid.UUID) -> None:
        await self._collection.insert_one(self._row(EVERYONE, topic_id, forum_id))

    async def increment(self, topic_id: uuid.UUID) -> None:
        await self._collection.update_many({"EntityId": str(topic_id)}, {"$inc": {"Counter": 1}})

    async def decrement(self, topic_id: uuid.UUID, created: datetime) -> None:
        await self._collection.update_many(
            {"EntityId": str(topic_id), "LastRead": {"$lt": created}}, {"$inc": {"Counter": -1}}
        )

    async def delete(self, topic_id: uuid.UUID) -> None:
        await self._collection.update_many({"EntityId": str(topic_id)}, {"$set": {"IsRemoved": True}})

    async def change_parent(self, old_forum_id: uuid.UUID, new_forum_id: uuid.UUID) -> None:
        await self._collection.update_many({"ParentId": str(old_forum_id)}, {"$set": {"ParentId": str(new_forum_id)}})

    async def _minimal(self, user_id: uuid.UUID, match: dict[str, Any]) -> list[dict[str, Any]]:
        pipeline = [
            {"$match": {**match, "UserId": {"$in": [str(user_id), EVERYONE]}, "IsRemoved": False}},
            {"$group": {"_id": "$EntityId", "ParentId": {"$first": "$ParentId"}, "Counter": {"$min": "$Counter"}}},
        ]
        return [row async for row in self._collection.aggregate(pipeline)]

    async def by_topics(self, user_id: uuid.UUID, topic_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        rows = await self._minimal(user_id, {"EntityId": {"$in": [str(topic_id) for topic_id in topic_ids]}})
        counters = {uuid.UUID(row["_id"]): max(row["Counter"], 0) for row in rows}
        return {topic_id: counters.get(topic_id, 0) for topic_id in topic_ids}

    async def by_fora(self, user_id: uuid.UUID, forum_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """The number of topics with unread comments in each forum."""
        rows = await self._minimal(user_id, {"ParentId": {"$in": [str(forum_id) for forum_id in forum_ids]}})
        unread: dict[uuid.UUID, int] = {forum_id: 0 for forum_id in forum_ids}
        for row in rows:
            if row["Counter"] > 0:
                unread[uuid.UUID(row["ParentId"])] += 1
        return unread

    async def flush(self, user_id: uuid.UUID, topic_id: uuid.UUID, forum_id: uuid.UUID) -> None:
        await self._collection.replace_one(
            {"UserId": str(user_id), "EntityId": str(topic_id), "EntryType": ENTRY_MESSAGE},
            self._row(str(user_id), topic_id, forum_id),
            upsert=True,
        )

    async def flush_forum(self, user_id: uuid.UUID, forum_id: uuid.UUID) -> None:
        topic_ids = await self._collection.distinct("EntityId", {"ParentId": str(forum_id)})
        for topic_id in topic_ids:
            await self.flush(user_id, uuid.UUID(topic_id), forum_id)
