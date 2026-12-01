"""dm's notification generators (DM.Services.Notifications.Consumer/Implementation/Notifiers).

Only two exist in dm: for `forum.topic.liked` and `game.character.created`; no other event creates a notification.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from application.services.dm.events import Event
from application.services.notifications.readable import encode_to_readable
from application.services.notifications.repository import NotificationRepository


@dataclass(frozen=True)
class CreateNotification:
    users_interested: list[uuid.UUID]
    metadata: dict[str, Any]  # keys as dm's anonymous objects spell them: PascalCase


class TopicLikedNotificationGenerator:
    event = Event.LIKED_TOPIC

    def __init__(self, repository: NotificationRepository) -> None:
        self._repository = repository

    async def generate(self, entity_id: uuid.UUID) -> list[CreateNotification]:
        like = await self._repository.topic_like(entity_id)
        return [
            CreateNotification(
                users_interested=[like.topic_author_id],
                metadata={
                    "AuthorLogin": like.login,
                    "TopicTitle": like.title,
                    "TopicId": encode_to_readable(like.topic_id, like.title),
                },
            )
        ]


class NewCharacterNotificationGenerator:
    """Tells a game's master and assistant about a new character; the sandbox has no games, so it never does."""

    event = Event.NEW_CHARACTER

    async def generate(self, entity_id: uuid.UUID) -> list[CreateNotification]:
        return []
