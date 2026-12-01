import asyncio
import uuid
from typing import Any
from unittest.mock import AsyncMock

from application.services.dm.events import Event
from application.services.notifications.processor import NotificationProcessor
from application.services.notifications.readable import encode_to_readable
from application.services.notifications.repository import TopicLike

LIKE_ID = uuid.uuid4()
TOPIC_ID = uuid.UUID("00000000-0000-0000-0000-0000000000a1")
AUTHOR_ID = uuid.uuid4()


def _processor() -> tuple[NotificationProcessor, AsyncMock, AsyncMock]:
    repository, rabbit = AsyncMock(), AsyncMock()
    repository.topic_like.return_value = TopicLike(
        login="liker", topic_id=TOPIC_ID, topic_author_id=AUTHOR_ID, title="Привет мир"
    )
    return NotificationProcessor(repository, rabbit), repository, rabbit


def _process(processor: NotificationProcessor, event: Event, entity_id: uuid.UUID) -> None:
    asyncio.run(processor.process({"type": event.type, "entityId": str(entity_id)}))


def test_topic_like_is_stored_and_sent_to_the_topic_author() -> None:
    processor, repository, rabbit = _processor()

    _process(processor, Event.LIKED_TOPIC, LIKE_ID)

    (stored,) = repository.create.await_args.args[0]
    topic_id = encode_to_readable(TOPIC_ID, "Привет мир")
    assert topic_id.startswith("privet-mir~")
    assert stored.event_type == 104
    assert stored.users_interested == [AUTHOR_ID]
    assert stored.metadata == {"AuthorLogin": "liker", "TopicTitle": "Привет мир", "TopicId": topic_id}

    ((exchange, routing_key, body),) = [c.args for c in rabbit.publish.await_args_list]
    assert (exchange, routing_key) == ("dm.notifications.sent", "")
    assert body == {
        "notificationId": str(stored.notification_id),
        "eventType": 104,
        "createDate": stored.create_date.isoformat().replace("+00:00", "Z"),
        "metadata": {"authorLogin": "liker", "topicTitle": "Привет мир", "topicId": topic_id},
        "recipientIds": [str(AUTHOR_ID)],
    }


def test_every_other_forum_event_creates_nothing() -> None:
    for event in (
        Event.NEW_FORUM_TOPIC,
        Event.CHANGED_FORUM_TOPIC,
        Event.DELETED_FORUM_TOPIC,
        Event.NEW_FORUM_COMMENT,
        Event.CHANGED_FORUM_COMMENT,
        Event.DELETED_FORUM_COMMENT,
        Event.LIKED_FORUM_COMMENT,
        Event.ACTIVATED_USER,
    ):
        processor, repository, rabbit = _processor()
        _process(processor, event, uuid.uuid4())
        repository.create.assert_not_awaited()
        rabbit.publish.assert_not_awaited()


def test_new_character_creates_nothing_without_games() -> None:
    processor, repository, rabbit = _processor()
    _process(processor, Event.NEW_CHARACTER, uuid.uuid4())
    repository.create.assert_not_awaited()
    rabbit.publish.assert_not_awaited()


def test_readable_guid_matches_dm_encoding() -> None:
    guid: Any = uuid.UUID("00000000-0000-0000-0000-000000000008")
    # Guid.ToByteArray() of this value is 8 zero bytes then 00 00 00 00 00 00 00 08 -> base64 without padding
    assert encode_to_readable(guid) == "AAAAAAAAAAAAAAAAAAAACA"
    assert encode_to_readable(guid, "Ёж  A") == "yozh--a~AAAAAAAAAAAAAAAAAAAACA"
