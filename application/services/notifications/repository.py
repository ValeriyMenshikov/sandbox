import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bson import Binary, UuidRepresentation
from sqlalchemy import select

from application.clients.db.mongo.access import MongoClient
from application.clients.db.pg.dm.orm_models import ForumTopic, Like, User
from application.data_access.pg.access import PgClient
from application.data_access.pg.base_repositoty import BaseRepository

# dm's `[MongoCollectionName("RealtimeNotifications")]` on `Notification`
COLLECTION = "RealtimeNotifications"


@dataclass(frozen=True)
class TopicLike:
    login: str
    topic_id: uuid.UUID
    topic_author_id: uuid.UUID
    title: str


@dataclass(frozen=True)
class Notification:
    notification_id: uuid.UUID
    create_date: datetime
    event_type: int
    users_interested: list[uuid.UUID]
    metadata: dict[str, Any]


def _guid(value: uuid.UUID) -> Binary:
    # The C# driver's default Guid encoding
    return Binary.from_uuid(value, UuidRepresentation.CSHARP_LEGACY)


class NotificationRepository(BaseRepository):
    def __init__(self, pg_client: PgClient, mongo_client: MongoClient) -> None:
        super().__init__(pg_client)
        self._mongo = mongo_client

    async def topic_like(self, like_id: uuid.UUID) -> TopicLike:
        """The like an event is about; dm's `FirstAsync` throws when it is gone, so does this."""
        query = (
            select(User.Login, ForumTopic.ForumTopicId, ForumTopic.UserId, ForumTopic.Title)
            .select_from(Like)
            .join(User, User.UserId == Like.UserId)
            .join(ForumTopic, ForumTopic.ForumTopicId == Like.EntityId)
            .where(Like.LikeId == like_id)
        )
        row = (await self.execute(query, autocommit=False)).first()
        if row is None:
            raise LookupError(f"Like {like_id} of a topic not found")
        return TopicLike(login=row[0], topic_id=row[1], topic_author_id=row[2], title=row[3])

    async def create(self, notifications: list[Notification]) -> None:
        assert self._mongo.database is not None, "MongoClient is not connected"
        await self._mongo.database[COLLECTION].insert_many(
            [
                {
                    "NotificationId": _guid(n.notification_id),
                    "CreateDate": n.create_date,
                    "UsersInterested": [_guid(user_id) for user_id in n.users_interested],
                    "UsersNotified": [],
                    "Metadata": n.metadata,
                    "EventType": n.event_type,
                }
                for n in notifications
            ]
        )
