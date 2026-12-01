"""dm's RabbitMQ topology, declared the way the Jamq.Client.Rabbit library does.

Sources: `DM.Services.MessageQueuing` (exchanges) and the consumers' `RabbitConsumerParameters`:
mail sender, search, notifications (`Notifications.Consumer`), realtime notifications (`Web.API`).
"""

import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from aio_pika import ExchangeType
from aio_pika.abc import AbstractChannel, AbstractQueue

from application.services.dm.events import Event

MAIL_EXCHANGE = "dm.mail.sending"
MAIL_DEAD_LETTER_EXCHANGE = "dm.mail.unsent"
EVENTS_EXCHANGE = "dm.events"
NOTIFICATIONS_EXCHANGE = "dm.notifications.sent"

# Producer exchanges: topic, durable
PRODUCER_EXCHANGES = (MAIL_EXCHANGE, EVENTS_EXCHANGE, NOTIFICATIONS_EXCHANGE)


class ProcessingOrder(Enum):
    SEQUENTIAL = "sequential"  # basic.qos(prefetch_count=1, global=true)
    UNMANAGED = "unmanaged"  # no basic.qos


@dataclass(frozen=True)
class ConsumerTopology:
    queue: str
    exchange: str
    routing_keys: tuple[str, ...]
    order: ProcessingOrder
    dead_letter_exchange: Optional[str] = None
    # Jamq appends a random suffix to an exclusive queue's name
    exclusive: bool = False

    @property
    def dead_letter_queue(self) -> Optional[str]:
        return f"{self.dead_letter_exchange}-dlq" if self.dead_letter_exchange else None


MAIL_SENDER = ConsumerTopology(
    queue="dm.mail.sender",
    exchange=MAIL_EXCHANGE,
    routing_keys=("#",),
    order=ProcessingOrder.SEQUENTIAL,
    dead_letter_exchange=MAIL_DEAD_LETTER_EXCHANGE,
)

SEARCH_ENGINE = ConsumerTopology(
    queue="dm.search-engine",
    exchange=EVENTS_EXCHANGE,
    routing_keys=tuple(
        event.routing_key
        for event in (
            Event.ACTIVATED_USER,
            Event.NEW_FORUM_COMMENT,
            Event.CHANGED_FORUM_COMMENT,
            Event.DELETED_FORUM_COMMENT,
            Event.NEW_FORUM_TOPIC,
            Event.CHANGED_FORUM_TOPIC,
            Event.DELETED_FORUM_TOPIC,
        )
    ),
    order=ProcessingOrder.UNMANAGED,
)

NOTIFICATIONS = ConsumerTopology(
    queue="dm.notifications",
    exchange=EVENTS_EXCHANGE,
    routing_keys=tuple(
        event.routing_key
        for event in (
            Event.ACTIVATED_USER,
            Event.NEW_FORUM_COMMENT,
            Event.CHANGED_FORUM_COMMENT,
            Event.DELETED_FORUM_COMMENT,
            Event.LIKED_FORUM_COMMENT,
            Event.NEW_FORUM_TOPIC,
            Event.CHANGED_FORUM_TOPIC,
            Event.DELETED_FORUM_TOPIC,
            Event.NEW_CHARACTER,
            Event.LIKED_TOPIC,
        )
    ),
    order=ProcessingOrder.UNMANAGED,
)

API_NOTIFICATIONS = ConsumerTopology(
    queue="dm.notifications.api",
    exchange=NOTIFICATIONS_EXCHANGE,
    routing_keys=("#",),
    order=ProcessingOrder.SEQUENTIAL,
    exclusive=True,
)

# The queues that outlive their consumer; the API declares them on startup so they exist before any message
DURABLE_CONSUMERS = (MAIL_SENDER, SEARCH_ENGINE, NOTIFICATIONS)


async def declare_producer_exchanges(channel: AbstractChannel) -> None:
    for name in PRODUCER_EXCHANGES:
        await channel.declare_exchange(name, ExchangeType.TOPIC, durable=True)


async def declare_consumer(channel: AbstractChannel, consumer: ConsumerTopology) -> AbstractQueue:
    """Jamq's consumer declarations: exchange, dead-letter pair, queue, one binding per routing key."""
    exchange = await channel.declare_exchange(consumer.exchange, ExchangeType.TOPIC, durable=True)
    queue_name = f"{consumer.queue}-{uuid.uuid4().hex}" if consumer.exclusive else consumer.queue

    arguments = None
    if consumer.dead_letter_exchange is not None:
        dead_letter_exchange = await channel.declare_exchange(
            consumer.dead_letter_exchange, ExchangeType.FANOUT, durable=True
        )
        dead_letter_queue = await channel.declare_queue(consumer.dead_letter_queue, durable=True)
        await dead_letter_queue.bind(dead_letter_exchange, routing_key="")
        arguments = {"x-dead-letter-exchange": consumer.dead_letter_exchange, "x-dead-letter-routing-key": queue_name}

    queue = await channel.declare_queue(queue_name, durable=True, exclusive=consumer.exclusive, arguments=arguments)
    for routing_key in consumer.routing_keys:
        await queue.bind(exchange, routing_key=routing_key)
    return queue


async def declare_durable_topology(channel: AbstractChannel) -> None:
    await declare_producer_exchanges(channel)
    for consumer in DURABLE_CONSUMERS:
        await declare_consumer(channel, consumer)
