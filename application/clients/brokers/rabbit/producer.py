import json
from typing import Optional

import aio_pika
from aio_pika import ExchangeType

from application.di import DI
from application.di.types import Client
from application.settings import Settings

MAIL_EXCHANGE = "dm.mail.sending"
MAIL_QUEUE = "dm.mail.sender"
MAIL_DEAD_LETTER_EXCHANGE = "dm.mail.unsent"


class RabbitClient(Client):
    """Singleton wrapping an aio-pika connection/channel.

    `connect()` also declares the mail topology as DURABLE, so it exists (empty) the moment
    the app boots -- Review Focus item 5: a lesson polling the Management API for
    `dm.mail.sender` before any user ever registers must already see it.
    """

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

    async def disconnect(self) -> None:
        if self.connection is not None:
            await self.connection.close()
        self.connection = None
        self.channel = None

    async def publish(self, exchange_name: str, routing_key: str, body: dict) -> None:
        assert self.channel is not None, "RabbitClient is not connected; DI.connect() must run first"
        exchange = await self.channel.get_exchange(exchange_name)
        await exchange.publish(
            aio_pika.Message(body=json.dumps(body).encode("utf-8")),
            routing_key=routing_key,
        )


rabbit_client = DI.resolve(RabbitClient)
