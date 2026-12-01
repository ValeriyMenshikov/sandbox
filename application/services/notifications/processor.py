import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

from nuke_di import Client

from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.brokers.rabbit.topology import NOTIFICATIONS_EXCHANGE
from application.services.dm.events import Event
from application.services.notifications.generators import (
    CreateNotification,
    NewCharacterNotificationGenerator,
    TopicLikedNotificationGenerator,
)
from application.services.notifications.repository import Notification, NotificationRepository


class _Generator(Protocol):
    event: Event

    async def generate(self, entity_id: uuid.UUID) -> list[CreateNotification]: ...


def _camel(key: str) -> str:
    return key[:1].lower() + key[1:]


class NotificationProcessor(Client):
    """dm's `NotificationProcessor`: an InvokedEvent becomes stored notifications, each also sent to the API."""

    def __init__(self, repository: NotificationRepository, rabbit_client: RabbitClient) -> None:
        self._repository = repository
        self._rabbit = rabbit_client
        self._generators: list[_Generator] = [
            TopicLikedNotificationGenerator(repository),
            NewCharacterNotificationGenerator(),
        ]

    async def process(self, message: dict[str, Any]) -> None:
        event_type = message["type"]
        entity_id = uuid.UUID(message["entityId"])
        to_create: list[CreateNotification] = []
        for generator in self._generators:
            if generator.event.type == event_type:
                to_create.extend(await generator.generate(entity_id))
        if not to_create:
            return

        create_date = datetime.now(timezone.utc)
        notifications = [
            Notification(
                notification_id=uuid.uuid4(),
                create_date=create_date,
                event_type=event_type,
                users_interested=create.users_interested,
                metadata=create.metadata,
            )
            for create in to_create
        ]
        await self._repository.create(notifications)
        for notification in notifications:
            await self._rabbit.publish(NOTIFICATIONS_EXCHANGE, "", realtime_notification(notification))


def realtime_notification(notification: Notification) -> dict[str, Any]:
    """Dm's `RealtimeNotification` as System.Text.Json (web defaults) writes it."""
    return {
        "notificationId": str(notification.notification_id),
        "eventType": notification.event_type,
        "createDate": notification.create_date.isoformat().replace("+00:00", "Z"),
        "metadata": {_camel(key): value for key, value in notification.metadata.items()},
        "recipientIds": [str(user_id) for user_id in notification.users_interested],
    }
