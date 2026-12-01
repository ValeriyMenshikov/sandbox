import json
from typing import Optional

import aio_pika
from nuke_di import Client

from application.clients.brokers.rabbit.topology import (
    EVENTS_EXCHANGE,
    MAIL_DEAD_LETTER_EXCHANGE,
    MAIL_EXCHANGE,
    MAIL_SENDER,
    declare_durable_topology,
)
from application.settings import Settings

MAIL_QUEUE = MAIL_SENDER.queue

__all__ = ["EVENTS_EXCHANGE", "MAIL_DEAD_LETTER_EXCHANGE", "MAIL_EXCHANGE", "MAIL_QUEUE", "RabbitClient"]


class RabbitClient(Client):
    """`connect()` declares dm's durable topology (see `topology.py`): it exists before the first message."""

    def __init__(self) -> None:
        self.connection: Optional[aio_pika.abc.AbstractRobustConnection] = None
        self.channel: Optional[aio_pika.abc.AbstractChannel] = None

    async def connect(self) -> None:
        settings = Settings()
        self.connection = await aio_pika.connect_robust(settings.rabbit_url)
        self.channel = await self.connection.channel()
        await declare_durable_topology(self.channel)

    async def disconnect(self) -> None:
        if self.connection is not None:
            await self.connection.close()
        self.connection = None
        self.channel = None

    async def publish_event(self, routing_key: str, event_type: int, entity_id: str) -> None:
        """Dm's InvokedEvent on `dm.events`, e.g. `forum.topic.created`."""
        await self.publish(EVENTS_EXCHANGE, routing_key, {"type": event_type, "entityId": entity_id})

    async def publish(self, exchange_name: str, routing_key: str, body: dict) -> None:
        """Like Jamq's producer: mandatory, body only (no content type, headers or persistence)."""
        assert self.channel is not None, "RabbitClient is not connected; DI.connect() must run first"
        exchange = await self.channel.get_exchange(exchange_name)
        await exchange.publish(
            aio_pika.Message(body=json.dumps(body, separators=(",", ":")).encode("utf-8")),
            routing_key=routing_key,
            mandatory=True,
        )
