import uuid
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select

from application.clients.db.pg.dm.orm_models import Comment, Fora, ForumTopic, User
from application.data_access.pg.base_repositoty import BaseRepository


@dataclass
class UserInfo:
    login: Optional[str]
    name: Optional[str]


@dataclass
class TopicInfo:
    title: Optional[str]
    text: Optional[str]
    view_policy: int


@dataclass
class CommentInfo:
    text: Optional[str]
    topic_id: uuid.UUID
    view_policy: int


class IndexSource(BaseRepository):
    """What dm's indexers read from `DmDbContext`; every getter raises `LookupError` like EF's `FirstAsync`."""

    async def user(self, user_id: uuid.UUID) -> UserInfo:
        row = (await self.execute(select(User.Login, User.Name).where(User.UserId == user_id), False)).first()
        if row is None:
            raise LookupError(f"User {user_id} not found")
        return UserInfo(login=row.Login, name=row.Name)

    async def topic(self, topic_id: uuid.UUID) -> TopicInfo:
        query = (
            select(ForumTopic.Title, ForumTopic.Text, Fora.ViewPolicy)
            .join(Fora, Fora.ForumId == ForumTopic.ForumId)
            .where(ForumTopic.ForumTopicId == topic_id)
        )
        row = (await self.execute(query, False)).first()
        if row is None:
            raise LookupError(f"Topic {topic_id} not found")
        return TopicInfo(title=row.Title, text=row.Text, view_policy=row.ViewPolicy)

    async def comment(self, comment_id: uuid.UUID) -> CommentInfo:
        query = (
            select(Comment.Text, ForumTopic.ForumTopicId, Fora.ViewPolicy)
            .join(ForumTopic, ForumTopic.ForumTopicId == Comment.EntityId)
            .join(Fora, Fora.ForumId == ForumTopic.ForumId)
            .where(Comment.CommentId == comment_id)
        )
        row = (await self.execute(query, False)).first()
        if row is None:
            raise LookupError(f"Comment {comment_id} not found")
        return CommentInfo(text=row.Text, topic_id=row.ForumTopicId, view_policy=row.ViewPolicy)
