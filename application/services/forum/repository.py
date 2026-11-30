import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import and_, func, select, update
from sqlalchemy.sql import ColumnElement

from application.clients.db.pg.dm.orm_models import Comment, Fora, ForumModerator, ForumTopic, Like, User
from application.data_access.pg.base_repositoty import BaseRepository

# dm sorts the news forum by creation date and the errors forum with open topics first
NEWS_FORUM_ID = uuid.UUID("00000000-0000-0000-0000-000000000008")
ERRORS_FORUM_ID = uuid.UUID("00000000-0000-0000-0000-000000000006")


class ForumRepository(BaseRepository):
    """Fora, topics, comments, likes and moderators in dm's tables.

    The ORM models use plain `Column(...)`, so mypy types instance attributes as `Column[T]`: hence `Any` rows.
    """

    async def fora(self) -> list[Any]:
        return list((await self.execute(select(Fora).order_by(Fora.Order), autocommit=False)).scalars())

    async def moderator_ids(self, forum_id: uuid.UUID) -> set[uuid.UUID]:
        query = select(ForumModerator.UserId).where(ForumModerator.ForumId == forum_id)
        return set((await self.execute(query, autocommit=False)).scalars())

    async def moderators(self, forum_id: uuid.UUID) -> list[Any]:
        query = (
            select(User)
            .join(ForumModerator, ForumModerator.UserId == User.UserId)
            .where(ForumModerator.ForumId == forum_id)
            .order_by(User.Login)
        )
        return list((await self.execute(query, autocommit=False)).scalars())

    async def users(self, user_ids: set[Any]) -> dict[uuid.UUID, Any]:
        if not user_ids:
            return {}
        rows = (await self.execute(select(User).where(User.UserId.in_(user_ids)), autocommit=False)).scalars()
        return {row.UserId: row for row in rows}

    # Topics

    def _topics_filter(self, forum_id: uuid.UUID, attached: bool) -> ColumnElement[bool]:
        return and_(ForumTopic.ForumId == forum_id, ForumTopic.IsRemoved.is_(False), ForumTopic.Attached.is_(attached))

    async def count_topics(self, forum_id: uuid.UUID) -> int:
        query = select(func.count()).select_from(ForumTopic).where(self._topics_filter(forum_id, False))
        return int((await self.execute(query, autocommit=False)).scalar_one())

    async def topics(self, forum_id: uuid.UUID, attached: bool, skip: int = 0, take: Optional[int] = None) -> list[Any]:
        last_comment = Comment.__table__.alias("last_comment")
        last_activity = func.coalesce(last_comment.c.CreateDate, ForumTopic.CreateDate)
        query = (
            select(ForumTopic)
            .outerjoin(last_comment, last_comment.c.CommentId == ForumTopic.LastCommentId)
            .where(self._topics_filter(forum_id, attached))
        )
        if forum_id == NEWS_FORUM_ID or attached:
            query = query.order_by(ForumTopic.CreateDate.desc())
        elif forum_id == ERRORS_FORUM_ID:
            query = query.order_by(ForumTopic.Closed, last_activity.desc())
        else:
            query = query.order_by(last_activity.desc())
        query = query.offset(skip)
        if take is not None:
            query = query.limit(take)
        return list((await self.execute(query, autocommit=False)).scalars())

    async def topic(self, topic_id: uuid.UUID) -> Optional[Any]:
        query = select(ForumTopic).where(ForumTopic.ForumTopicId == topic_id, ForumTopic.IsRemoved.is_(False))
        return (await self.execute(query, autocommit=False)).scalar_one_or_none()

    async def create_topic(self, forum_id: uuid.UUID, user_id: uuid.UUID, title: str, text: Optional[str]) -> uuid.UUID:
        topic_id = uuid.uuid4()
        async with self._pg_client.session() as session:
            session.add(
                ForumTopic(
                    ForumTopicId=topic_id,
                    ForumId=forum_id,
                    UserId=user_id,
                    CreateDate=datetime.now(timezone.utc),
                    Title=title,
                    Text=text,
                    Attached=False,
                    Closed=False,
                    IsRemoved=False,
                )
            )
            await session.commit()
        return topic_id

    async def update_topic(self, topic_id: uuid.UUID, **values: Any) -> None:
        if values:
            await self.execute(update(ForumTopic).where(ForumTopic.ForumTopicId == topic_id).values(**values))

    async def comments_counts(self, topic_ids: list[Any]) -> dict[uuid.UUID, int]:
        if not topic_ids:
            return {}
        query = (
            select(Comment.EntityId, func.count())
            .where(Comment.EntityId.in_(topic_ids), Comment.IsRemoved.is_(False))
            .group_by(Comment.EntityId)
        )
        return {row[0]: row[1] for row in (await self.execute(query, autocommit=False)).all()}

    # Comments

    async def comments_by_ids(self, comment_ids: list[Any]) -> dict[uuid.UUID, Any]:
        ids = [comment_id for comment_id in comment_ids if comment_id is not None]
        if not ids:
            return {}
        rows = (await self.execute(select(Comment).where(Comment.CommentId.in_(ids)), autocommit=False)).scalars()
        return {row.CommentId: row for row in rows}

    async def count_comments(self, topic_id: uuid.UUID) -> int:
        query = select(func.count()).where(Comment.EntityId == topic_id, Comment.IsRemoved.is_(False))
        return int((await self.execute(query, autocommit=False)).scalar_one())

    async def comments(self, topic_id: uuid.UUID, skip: int, take: int) -> list[Any]:
        query = (
            select(Comment)
            .where(Comment.EntityId == topic_id, Comment.IsRemoved.is_(False))
            .order_by(Comment.CreateDate)
            .offset(skip)
            .limit(take)
        )
        return list((await self.execute(query, autocommit=False)).scalars())

    async def comment(self, comment_id: uuid.UUID) -> Optional[Any]:
        query = (
            select(Comment)
            .join(ForumTopic, ForumTopic.ForumTopicId == Comment.EntityId)
            .where(Comment.CommentId == comment_id, Comment.IsRemoved.is_(False), ForumTopic.IsRemoved.is_(False))
        )
        return (await self.execute(query, autocommit=False)).scalar_one_or_none()

    async def create_comment(self, topic_id: uuid.UUID, user_id: uuid.UUID, text: str) -> uuid.UUID:
        comment_id = uuid.uuid4()
        async with self._pg_client.session() as session:
            session.add(
                Comment(
                    CommentId=comment_id,
                    EntityId=topic_id,
                    UserId=user_id,
                    CreateDate=datetime.now(timezone.utc),
                    Text=text,
                    IsRemoved=False,
                )
            )
            await session.flush()
            await session.execute(
                update(ForumTopic).where(ForumTopic.ForumTopicId == topic_id).values(LastCommentId=comment_id)
            )
            await session.commit()
        return comment_id

    async def update_comment(self, comment_id: uuid.UUID, text: str) -> None:
        await self.execute(
            update(Comment)
            .where(Comment.CommentId == comment_id)
            .values(Text=text, LastUpdateDate=datetime.now(timezone.utc))
        )

    async def delete_comment(self, comment: Any) -> None:
        async with self._pg_client.session() as session:
            await session.execute(update(Comment).where(Comment.CommentId == comment.CommentId).values(IsRemoved=True))
            topic = await session.get(ForumTopic, comment.EntityId)
            if topic is not None and topic.LastCommentId == comment.CommentId:
                previous = await session.execute(
                    select(Comment.CommentId)
                    .where(Comment.EntityId == comment.EntityId, Comment.IsRemoved.is_(False))
                    .order_by(Comment.CreateDate.desc())
                    .limit(1)
                )
                topic.LastCommentId = previous.scalar_one_or_none()  # type: ignore[assignment]
            await session.commit()

    # Likes

    async def likes(self, entity_ids: list[Any]) -> dict[uuid.UUID, list[Any]]:
        if not entity_ids:
            return {}
        query = (
            select(Like.EntityId, User)
            .join(User, User.UserId == Like.UserId)
            .where(Like.EntityId.in_(entity_ids))
            .order_by(User.Login)
        )
        result: dict[uuid.UUID, list[Any]] = defaultdict(list)
        for entity_id, user in (await self.execute(query, autocommit=False)).all():
            result[entity_id].append(user)
        return result

    async def add_like(self, entity_id: uuid.UUID, user_id: uuid.UUID) -> uuid.UUID:
        like_id = uuid.uuid4()
        async with self._pg_client.session() as session:
            session.add(Like(LikeId=like_id, EntityId=entity_id, UserId=user_id))
            await session.commit()
        return like_id

    async def delete_like(self, entity_id: uuid.UUID, user_id: uuid.UUID) -> None:
        async with self._pg_client.session() as session:
            rows = await session.execute(select(Like).where(Like.EntityId == entity_id, Like.UserId == user_id))
            for like in rows.scalars():
                await session.delete(like)
            await session.commit()
