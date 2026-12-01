"""The dm's CompositeIndexer and its indexers: one `dm.events` message becomes index writes."""

import logging
import uuid

from nuke_di import Client

from application.services.dm import bbtext
from application.services.dm.events import Event
from application.services.search.index import SearchIndex
from application.services.search.model import SearchDocument, SearchEntityType, authorized_roles
from application.services.search.source import IndexSource

logger = logging.getLogger(__name__)

# The routing keys the `dm.search-engine` queue is bound to
INDEXED_EVENTS = (
    Event.ACTIVATED_USER,
    Event.NEW_FORUM_COMMENT,
    Event.CHANGED_FORUM_COMMENT,
    Event.DELETED_FORUM_COMMENT,
    Event.NEW_FORUM_TOPIC,
    Event.CHANGED_FORUM_TOPIC,
    Event.DELETED_FORUM_TOPIC,
)


class IndexingService(Client):
    def __init__(self, source: IndexSource, index: SearchIndex) -> None:
        self._source = source
        self._index = index

    async def handle(self, event_type: int, entity_id: uuid.UUID) -> bool:
        """Indexes the entity of an event; False if no indexer takes this event type."""
        event = next((e for e in INDEXED_EVENTS if e.type == event_type), None)
        if event is None:
            return False
        if event is Event.ACTIVATED_USER:
            await self._index_user(entity_id)
        elif event in (Event.NEW_FORUM_TOPIC, Event.CHANGED_FORUM_TOPIC):
            await self._index_topic(entity_id, update_children=event is Event.CHANGED_FORUM_TOPIC)
        elif event is Event.DELETED_FORUM_TOPIC:
            await self._index.delete_by_parent(entity_id)
        elif event is Event.DELETED_FORUM_COMMENT:
            await self._index.delete(entity_id)
        else:
            await self._index_comment(entity_id)
        logger.info("DM.Event %s for entity %s is indexed", event_type, entity_id)
        return True

    async def _index_user(self, user_id: uuid.UUID) -> None:
        user = await self._source.user(user_id)
        await self._index.index(
            SearchDocument(id=user_id, entity_type=SearchEntityType.USER, title=user.login, text=user.name)
        )

    async def _index_topic(self, topic_id: uuid.UUID, update_children: bool) -> None:
        topic = await self._source.topic(topic_id)
        roles = authorized_roles(topic.view_policy)
        if update_children:
            await self._index.update_roles_by_parent(topic_id, roles)
        await self._index.index(
            SearchDocument(
                id=topic_id,
                parent_id=topic_id,
                entity_type=SearchEntityType.FORUM_TOPIC,
                title=topic.title,
                text=bbtext.render(topic.text, None),
                authorized_roles=roles,
            )
        )

    async def _index_comment(self, comment_id: uuid.UUID) -> None:
        comment = await self._source.comment(comment_id)
        await self._index.index(
            SearchDocument(
                id=comment_id,
                parent_id=comment.topic_id,
                entity_type=SearchEntityType.FORUM_COMMENT,
                text=bbtext.render(comment.text, None),
                authorized_roles=authorized_roles(comment.view_policy),
            )
        )
