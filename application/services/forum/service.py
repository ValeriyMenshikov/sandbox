import uuid
from typing import Any, Optional

from nuke_di import Client

from application.clients.brokers.rabbit.producer import RabbitClient
from application.services.dm import bbtext
from application.services.dm.events import Event
from application.services.dm.models import Paging
from application.services.dm.paging import page
from application.services.dm.problems import UNAUTHENTICATED, DmError, DmValidationError
from application.services.dm.users import ROLE_ADMINISTRATOR, User, to_user
from application.services.forum.repository import ForumRepository
from application.services.forum.schema import Comment, CommentInput, Forum, LastTopicComment, Topic, TopicInput
from application.services.forum.unread import UnreadCounters

TITLE_MAX_LENGTH = 130

# dm's ForumAccessPolicy flags, and the UserRole flags they follow from
_GUEST, _PLAYER = 1 << 6, 1 << 5
_ROLE_POLICIES = ((1 << 1, 1 << 0), (1 << 4, 1 << 1), (1 << 3, 1 << 2), (1 << 2, 1 << 3))


def _policy(user: Optional[Any]) -> int:
    if user is None or not user.Role:
        return _GUEST
    result = _GUEST | _PLAYER
    for role, policy in _ROLE_POLICIES:
        if user.Role & role:
            result |= policy
    return result


def _forbidden(intention: str) -> DmError:
    return DmError(403, f"User is not allowed to perform {intention} action")


def _require(user: Optional[Any]) -> Any:
    if user is None:
        raise DmError(401, UNAUTHENTICATED)
    return user


def _is_admin(user: Any) -> bool:
    return bool(user.Role & ROLE_ADMINISTRATOR)


def _title_errors(title: Optional[str]) -> list[str]:
    if not title or not title.strip():
        return ["Empty"]
    return ["Long"] if len(title) > TITLE_MAX_LENGTH else []


class ForumService(Client):
    """dm's forum: fora, topics, comments, likes, moderators and unread counters.

    `user` is the authenticated user, None for a guest; `mode` is the BB render mode of the request.
    """

    def __init__(self, repository: ForumRepository, unread: UnreadCounters, rabbit_client: RabbitClient) -> None:
        self._repository = repository
        self._unread = unread
        self._rabbit = rabbit_client

    async def _event(self, event: Event, entity_id: Any) -> None:
        await self._rabbit.publish_event(event.routing_key, event.type, str(entity_id))

    # Fora

    async def _visible_fora(self, user: Optional[Any]) -> list[Any]:
        policy = _policy(user)
        return [forum for forum in await self._repository.fora() if forum.ViewPolicy & policy]

    async def _forum(self, title: str, user: Optional[Any], only_visible: bool = True) -> Any:
        fora = await self._visible_fora(user) if only_visible else await self._repository.fora()
        for forum in fora:
            if forum.Title == title:
                return forum
        raise DmError(410, f"Forum {title} not found")

    async def fora(self, user: Optional[Any]) -> list[Forum]:
        fora = await self._visible_fora(user)
        unread = await self._unread.by_fora(user.UserId, [f.ForumId for f in fora]) if user else {}
        return [Forum(id=f.Title, unread_topics_count=unread.get(f.ForumId, 0)) for f in fora]

    async def forum(self, title: str, user: Optional[Any]) -> Forum:
        forum = await self._forum(title, user)
        unread = await self._unread.by_fora(user.UserId, [forum.ForumId]) if user else {}
        return Forum(id=forum.Title, unread_topics_count=unread.get(forum.ForumId, 0))

    async def moderators(self, title: str, user: Optional[Any]) -> list[User]:
        forum = await self._forum(title, user)
        return [to_user(moderator) for moderator in await self._repository.moderators(forum.ForumId)]

    async def mark_forum_read(self, title: str, user: Optional[Any]) -> None:
        user = _require(user)
        forum = await self._forum(title, user)
        await self._unread.flush_forum(user.UserId, forum.ForumId)

    # Topics

    async def _topics_dto(self, topics: list[Any], user: Optional[Any], mode: Optional[str]) -> list[Topic]:
        topic_ids = [t.ForumTopicId for t in topics]
        fora = {f.ForumId: f.Title for f in await self._repository.fora()}
        last_comments = await self._repository.comments_by_ids([t.LastCommentId for t in topics])
        counts = await self._repository.comments_counts(topic_ids)
        likes = await self._repository.likes(topic_ids)
        unread = await self._unread.by_topics(user.UserId, topic_ids) if user else {}
        users = await self._repository.users({t.UserId for t in topics} | {c.UserId for c in last_comments.values()})
        result = []
        for t in topics:
            last = last_comments.get(t.LastCommentId)
            result.append(
                Topic(
                    id=t.ForumTopicId,
                    author=to_user(users[t.UserId]),
                    created=t.CreateDate,
                    title=t.Title,
                    description=bbtext.render(t.Text, mode),
                    attached=t.Attached,
                    closed=t.Closed,
                    last_comment=LastTopicComment(created=last.CreateDate, author=to_user(users[last.UserId]))
                    if last is not None
                    else None,
                    comments_count=counts.get(t.ForumTopicId, 0),
                    unread_comments_count=unread.get(t.ForumTopicId, 0),
                    forum=Forum(id=fora[t.ForumId]),
                    likes=[to_user(u) for u in likes.get(t.ForumTopicId, [])],
                )
            )
        return result

    async def topics(
        self,
        title: str,
        user: Optional[Any],
        mode: Optional[str],
        attached: bool = False,
        skip: Optional[int] = None,
        number: Optional[int] = None,
        size: Optional[int] = None,
    ) -> tuple[list[Topic], Optional[Paging]]:
        forum = await self._forum(title, user)
        if attached:
            return await self._topics_dto(await self._repository.topics(forum.ForumId, True), user, mode), None
        current = page(await self._repository.count_topics(forum.ForumId), skip, number, size)
        topics = await self._repository.topics(forum.ForumId, False, current.skip, current.take)
        return await self._topics_dto(topics, user, mode), current.paging

    async def _topic(self, topic_id: uuid.UUID, user: Optional[Any]) -> Any:
        topic = await self._repository.topic(topic_id)
        if topic is None:
            raise DmError(410, "Topic not found")
        visible = {f.ForumId for f in await self._visible_fora(user)}
        if topic.ForumId not in visible:
            raise DmError(410, "Topic not found")
        return topic

    async def topic(self, topic_id: uuid.UUID, user: Optional[Any], mode: Optional[str]) -> Topic:
        return (await self._topics_dto([await self._topic(topic_id, user)], user, mode))[0]

    async def _administrates(self, user: Any, forum_id: uuid.UUID) -> bool:
        return _is_admin(user) or user.UserId in await self._repository.moderator_ids(forum_id)

    async def create_topic(self, title: str, request: TopicInput, user: Optional[Any], mode: Optional[str]) -> Topic:
        user = _require(user)
        errors = _title_errors(request.title)
        if errors:
            raise DmValidationError({"Title": errors})
        assert request.title is not None
        forum = await self._forum(title, user)
        if not forum.CreateTopicPolicy & _policy(user):
            raise _forbidden("CreateTopic")
        description = request.description.strip() if request.description else None
        topic_id = await self._repository.create_topic(forum.ForumId, user.UserId, request.title.strip(), description)
        await self._unread.create(topic_id, forum.ForumId)
        await self._event(Event.NEW_FORUM_TOPIC, topic_id)
        return await self.topic(topic_id, user, mode)

    async def update_topic(
        self, topic_id: uuid.UUID, request: TopicInput, user: Optional[Any], mode: Optional[str]
    ) -> Topic:
        user = _require(user)
        if request.title is not None and _title_errors(request.title):
            raise DmValidationError({"Title": _title_errors(request.title)})
        topic = await self._topic(topic_id, user)
        administrates = await self._administrates(user, topic.ForumId)
        if not (administrates or (topic.UserId == user.UserId and not topic.Closed)):
            raise _forbidden("Edit")

        changes: dict[str, Any] = {}
        if request.title is not None:
            changes["Title"] = request.title.strip()
        if request.description is not None:
            changes["Text"] = request.description.strip()
        if administrates:
            if request.closed is not None:
                changes["Closed"] = request.closed
            if request.attached is not None:
                changes["Attached"] = request.attached
            if request.forum is not None and request.forum.id:
                forum = await self._forum(request.forum.id, user, only_visible=False)
                if forum.ForumId != topic.ForumId:
                    if not forum.CreateTopicPolicy & _policy(user):
                        raise _forbidden("CreateTopic")
                    changes["ForumId"] = forum.ForumId
                    await self._unread.change_parent(topic.ForumId, forum.ForumId)
        await self._repository.update_topic(topic_id, **changes)
        await self._event(Event.CHANGED_FORUM_TOPIC, topic_id)
        return await self.topic(topic_id, user, mode)

    async def delete_topic(self, topic_id: uuid.UUID, user: Optional[Any]) -> None:
        user = _require(user)
        topic = await self._topic(topic_id, user)
        if not await self._administrates(user, topic.ForumId):
            raise _forbidden("AdministrateTopics")
        await self._repository.update_topic(topic_id, IsRemoved=True)
        await self._unread.delete(topic_id)
        await self._event(Event.DELETED_FORUM_TOPIC, topic_id)

    async def mark_topic_read(self, topic_id: uuid.UUID, user: Optional[Any]) -> None:
        user = _require(user)
        topic = await self._topic(topic_id, user)
        await self._unread.flush(user.UserId, topic_id, topic.ForumId)

    # Likes

    async def _like(self, entity_id: uuid.UUID, author_id: Any, user: Any, name: str, event: Event) -> User:
        if author_id == user.UserId:
            raise _forbidden("Like")
        likes = await self._repository.likes([entity_id])
        if any(u.UserId == user.UserId for u in likes.get(entity_id, [])):
            raise DmError(409, f"User already liked this {name}")
        like_id = await self._repository.add_like(entity_id, user.UserId)
        await self._event(event, like_id)
        return to_user(user)

    async def _dislike(self, entity_id: uuid.UUID, author_id: Any, user: Any, name: str) -> None:
        if author_id == user.UserId:
            raise _forbidden("Like")
        likes = await self._repository.likes([entity_id])
        if all(u.UserId != user.UserId for u in likes.get(entity_id, [])):
            raise DmError(409, f"User never liked this {name} in the first place")
        await self._repository.delete_like(entity_id, user.UserId)

    async def like_topic(self, topic_id: uuid.UUID, user: Optional[Any]) -> User:
        user = _require(user)
        topic = await self._topic(topic_id, user)
        return await self._like(topic_id, topic.UserId, user, "topic", Event.LIKED_TOPIC)

    async def dislike_topic(self, topic_id: uuid.UUID, user: Optional[Any]) -> None:
        user = _require(user)
        topic = await self._topic(topic_id, user)
        await self._dislike(topic_id, topic.UserId, user, "topic")

    # Comments

    async def _comments_dto(self, comments: list[Any], mode: Optional[str]) -> list[Comment]:
        ids = [c.CommentId for c in comments]
        likes = await self._repository.likes(ids)
        users = await self._repository.users({c.UserId for c in comments})
        return [
            Comment(
                id=c.CommentId,
                author=to_user(users[c.UserId]),
                created=c.CreateDate,
                updated=c.LastUpdateDate,
                text=bbtext.render(c.Text, mode),
                likes=[to_user(u) for u in likes.get(c.CommentId, [])],
            )
            for c in comments
        ]

    async def comments(
        self,
        topic_id: uuid.UUID,
        user: Optional[Any],
        mode: Optional[str],
        skip: Optional[int] = None,
        number: Optional[int] = None,
        size: Optional[int] = None,
    ) -> tuple[list[Comment], Paging]:
        await self._topic(topic_id, user)
        current = page(await self._repository.count_comments(topic_id), skip, number, size)
        comments = await self._repository.comments(topic_id, current.skip, current.take)
        return await self._comments_dto(comments, mode), current.paging

    async def _comment(self, comment_id: uuid.UUID) -> Any:
        comment = await self._repository.comment(comment_id)
        if comment is None:
            raise DmError(410, f"Comment {comment_id} not found")
        return comment

    async def comment(self, comment_id: uuid.UUID, mode: Optional[str]) -> Comment:
        return (await self._comments_dto([await self._comment(comment_id)], mode))[0]

    async def create_comment(
        self, topic_id: uuid.UUID, request: CommentInput, user: Optional[Any], mode: Optional[str]
    ) -> Comment:
        user = _require(user)
        if not request.text or not request.text.strip():
            raise DmValidationError({"Text": ["Empty"]})
        topic = await self._topic(topic_id, user)
        if topic.Closed:
            raise _forbidden("CreateComment")
        comment_id = await self._repository.create_comment(topic_id, user.UserId, request.text.strip())
        await self._unread.increment(topic_id)
        await self._event(Event.NEW_FORUM_COMMENT, comment_id)
        return await self.comment(comment_id, mode)

    def _check_comment_owner(self, comment: Any, user: Any, intention: str) -> None:
        if not (_is_admin(user) or comment.UserId == user.UserId):
            raise _forbidden(intention)

    async def update_comment(
        self, comment_id: uuid.UUID, request: CommentInput, user: Optional[Any], mode: Optional[str]
    ) -> Comment:
        user = _require(user)
        if not request.text or not request.text.strip():
            raise DmValidationError({"Text": ["Empty"]})
        comment = await self._comment(comment_id)
        self._check_comment_owner(comment, user, "Edit")
        if request.text.strip() != comment.Text:
            await self._repository.update_comment(comment_id, request.text.strip())
        await self._event(Event.CHANGED_FORUM_COMMENT, comment_id)
        return await self.comment(comment_id, mode)

    async def delete_comment(self, comment_id: uuid.UUID, user: Optional[Any]) -> None:
        user = _require(user)
        comment = await self._comment(comment_id)
        self._check_comment_owner(comment, user, "Delete")
        await self._repository.delete_comment(comment)
        await self._unread.decrement(comment.EntityId, comment.CreateDate)
        await self._event(Event.DELETED_FORUM_COMMENT, comment_id)

    async def like_comment(self, comment_id: uuid.UUID, user: Optional[Any]) -> User:
        user = _require(user)
        comment = await self._comment(comment_id)
        return await self._like(comment_id, comment.UserId, user, "comment", Event.LIKED_FORUM_COMMENT)

    async def dislike_comment(self, comment_id: uuid.UUID, user: Optional[Any]) -> None:
        user = _require(user)
        comment = await self._comment(comment_id)
        await self._dislike(comment_id, comment.UserId, user, "comment")
