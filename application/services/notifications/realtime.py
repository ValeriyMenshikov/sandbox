import logging
from typing import Optional

from nuke_di import Client

from application.clients.brokers.rabbit.consumer import ProcessResult, Subscription, subscribe
from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.brokers.rabbit.topology import API_NOTIFICATIONS

logger = logging.getLogger(__name__)


class RealtimeNotificationConsumer(Client):
    """dm's Web.API `RealtimeNotificationConsumer`; dm pushes to SignalR, the sandbox only acknowledges."""

    def __init__(self, rabbit_client: RabbitClient) -> None:
        self._rabbit = rabbit_client
        self._subscription: Optional[Subscription] = None

    async def connect(self) -> None:
        self._subscription = await subscribe(self._rabbit, API_NOTIFICATIONS, self._handle)

    async def disconnect(self) -> None:
        if self._subscription is not None:
            await self._subscription.close()
        self._subscription = None

    async def _handle(self, notification: dict) -> ProcessResult:
        logger.debug("Realtime notification: %s", notification)
        return ProcessResult.SUCCESS
