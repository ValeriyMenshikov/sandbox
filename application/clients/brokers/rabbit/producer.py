import json
from typing import Optional

import aio_pika
from aio_pika import ExchangeType
from nuke_di import Client

from application.settings import Settings

MAIL_EXCHANGE = "dm.mail.sending"
MAIL_QUEUE = "dm.mail.sender"
MAIL_DEAD_LETTER_EXCHANGE = "dm.mail.unsent"
EVENTS_EXCHANGE = "dm.events"


class RabbitClient(Client):
    """`connect()` declares the mail topology and `dm.events` durable: they exist before the first message."""

    def __init__(self) -> None:
        self.connection: Optional[aio_pika.abc.AbstractRobustConnection] = None
        self.channel: Optional[aio_pika.abc.AbstractChannel] = None

    async def connect(self) -> None:
        settings = Settings()
        self.connection = await aio_pika.connect_robust(settings.rabbit_url)
        self.channel = await self.connection.channel()

        dead_letter_exchange = await self.channel.declare_exchange(
            MAIL_DEAD_LETTER_EXCHANGE, ExchangeType.FANOUT, durable=True
        )
        mail_exchange = await self.channel.declare_exchange(MAIL_EXCHANGE, ExchangeType.TOPIC, durable=True)
        mail_queue = await self.channel.declare_queue(
            MAIL_QUEUE,
            durable=True,
            arguments={"x-dead-letter-exchange": dead_letter_exchange.name},
        )
        await mail_queue.bind(mail_exchange, routing_key="#")
        await self.channel.declare_exchange(EVENTS_EXCHANGE, ExchangeType.TOPIC, durable=True)

    async def disconnect(self) -> None:
        if self.connection is not None:
            await self.connection.close()
        self.connection = None
        self.channel = None

    async def publish_event(self, routing_key: str, event_type: int, entity_id: str) -> None:
        """Dm's InvokedEvent on `dm.events`, e.g. `forum.topic.created`."""
        await self.publish(EVENTS_EXCHANGE, routing_key, {"type": event_type, "entityId": entity_id})

    async def publish(self, exchange_name: str, routing_key: str, body: dict) -> None:
        assert self.channel is not None, "RabbitClient is not connected; DI.connect() must run first"
        exchange = await self.channel.get_exchange(exchange_name)
        await exchange.publish(
            aio_pika.Message(body=json.dumps(body).encode("utf-8")),
            routing_key=routing_key,
        )
