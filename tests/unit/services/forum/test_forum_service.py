import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock

import pytest

from application.clients.db.pg.dm.orm_models import Comment, Fora, ForumTopic
from application.services.dm.problems import DmError, DmValidationError
from application.services.forum.schema import CommentInput, TopicInput
from application.services.forum.service import ForumService
from tests.unit.orm_users import orm_user

GENERAL = Fora(ForumId=uuid.uuid4(), Title="Общий", Order=0, ViewPolicy=64, CreateTopicPolicy=32)
NEWS = Fora(ForumId=uuid.uuid4(), Title="Новости проекта", Order=8, ViewPolicy=64, CreateTopicPolicy=3)
ADMINS = Fora(ForumId=uuid.uuid4(), Title="Администрация", Order=11, ViewPolicy=15, CreateTopicPolicy=15)


def _topic(author: Any, closed: bool = False) -> Any:
    return ForumTopic(
        ForumTopicId=uuid.uuid4(),
        ForumId=GENERAL.ForumId,
        UserId=author.UserId,
        CreateDate=datetime.now(timezone.utc),
        Title="t",
        Attached=False,
        Closed=closed,
        IsRemoved=False,
    )


def _service(**repository: Any) -> tuple[ForumService, AsyncMock]:
    repo = AsyncMock()
    repo.fora.return_value = [GENERAL, NEWS, ADMINS]
    repo.moderator_ids.return_value = set()
    repo.likes.return_value = {}
    for name, value in repository.items():
        getattr(repo, name).return_value = value
    unread = AsyncMock()
    unread.by_fora.return_value = {}
    unread.by_topics.return_value = {}
    return ForumService(repository=repo, unread=unread, rabbit_client=AsyncMock()), repo


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def test_guests_do_not_see_staff_fora() -> None:
    service, _ = _service()

    assert [forum.id for forum in _run(service.fora(None))] == ["Общий", "Новости проекта"]
    assert "Администрация" in [forum.id for forum in _run(service.fora(orm_user(Role=1 | 2)))]


def test_creating_a_topic_needs_a_user_a_title_and_the_forum_policy() -> None:
    service, _ = _service()

    with pytest.raises(DmError) as unauthenticated:
        _run(service.create_topic("Общий", TopicInput(title="t"), None, None))
    assert unauthenticated.value.status == 401

    with pytest.raises(DmValidationError) as empty:
        _run(service.create_topic("Общий", TopicInput(title=" "), orm_user(), None))
    assert empty.value.errors == {"Title": ["Empty"]}

    with pytest.raises(DmValidationError) as long:
        _run(service.create_topic("Общий", TopicInput(title="x" * 131), orm_user(), None))
    assert long.value.errors == {"Title": ["Long"]}

    with pytest.raises(DmError) as forbidden:
        _run(service.create_topic("Новости проекта", TopicInput(title="t"), orm_user(), None))
    assert forbidden.value.status == 403


def test_only_the_author_of_an_open_topic_or_staff_edit_it() -> None:
    author, stranger = orm_user(), orm_user(Login="bob")
    closed = _topic(author, closed=True)
    service, repo = _service(topic=closed)

    for user in (stranger, author):
        with pytest.raises(DmError) as forbidden:
            _run(service.update_topic(closed.ForumTopicId, TopicInput(title="new"), user, None))
        assert forbidden.value.status == 403
    repo.update_topic.assert_not_awaited()


def test_an_author_cannot_delete_a_topic_but_a_moderator_can() -> None:
    author, moderator = orm_user(), orm_user(Login="moder")
    topic = _topic(author)
    service, repo = _service(topic=topic, moderator_ids={moderator.UserId})

    with pytest.raises(DmError) as forbidden:
        _run(service.delete_topic(topic.ForumTopicId, author))
    assert forbidden.value.status == 403

    _run(service.delete_topic(topic.ForumTopicId, moderator))
    repo.update_topic.assert_awaited_once_with(topic.ForumTopicId, IsRemoved=True)


def test_likes_reject_own_topics_repeats_and_missing_likes() -> None:
    author, reader = orm_user(), orm_user(Login="bob")
    topic = _topic(author)
    service, repo = _service(topic=topic)

    with pytest.raises(DmError) as own:
        _run(service.like_topic(topic.ForumTopicId, author))
    assert own.value.status == 403

    with pytest.raises(DmError) as missing:
        _run(service.dislike_topic(topic.ForumTopicId, reader))
    assert (missing.value.status, missing.value.title) == (409, "User never liked this topic in the first place")

    repo.likes.return_value = {topic.ForumTopicId: [reader]}
    with pytest.raises(DmError) as repeated:
        _run(service.like_topic(topic.ForumTopicId, reader))
    assert (repeated.value.status, repeated.value.title) == (409, "User already liked this topic")


def test_comments_need_text_and_an_open_topic() -> None:
    author = orm_user()
    service, _ = _service(topic=_topic(author, closed=True))

    with pytest.raises(DmValidationError) as empty:
        _run(service.create_comment(uuid.uuid4(), CommentInput(text=""), author, None))
    assert empty.value.errors == {"Text": ["Empty"]}

    with pytest.raises(DmError) as closed:
        _run(service.create_comment(uuid.uuid4(), CommentInput(text="hi"), author, None))
    assert closed.value.status == 403


def test_only_the_author_or_an_administrator_deletes_a_comment() -> None:
    author, stranger, admin = orm_user(), orm_user(Login="bob"), orm_user(Login="admin", Role=1 | 2)
    comment: Any = Comment(
        CommentId=uuid.uuid4(), EntityId=uuid.uuid4(), UserId=author.UserId, CreateDate=datetime.now(timezone.utc)
    )
    service, repo = _service(comment=comment)

    with pytest.raises(DmError) as forbidden:
        _run(service.delete_comment(comment.CommentId, stranger))
    assert forbidden.value.status == 403

    _run(service.delete_comment(comment.CommentId, admin))
    repo.delete_comment.assert_awaited_once_with(comment)
