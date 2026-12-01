import asyncio
import json
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Awaitable, Callable, Optional

from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractQueue

from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.brokers.rabbit.topology import (
    MAIL_SENDER,
    ConsumerTopology,
    ProcessingOrder,
    declare_consumer,
)

logger = logging.getLogger(__name__)


class ProcessResult(Enum):
    SUCCESS = "success"  # ack
    RETRY = "retry"  # nack, requeue
    FAILURE = "failure"  # nack, no requeue: dead-lettered if the queue has a DLX, dropped otherwise


Handler = Callable[[dict], Awaitable[Optional[ProcessResult]]]


async def settle(message: AbstractIncomingMessage, handler: Handler) -> None:
    """Jamq's consume loop step: a handler returns a result (None is success); an exception is a failure."""
    try:
        result = await handler(json.loads(message.body.decode("utf-8"))) or ProcessResult.SUCCESS
    except Exception:
        logger.exception("Could not process a message from %s", message.routing_key)
        result = ProcessResult.FAILURE

    if result is ProcessResult.SUCCESS:
        await message.ack()
    else:
        await message.nack(requeue=result is ProcessResult.RETRY)


@dataclass
class Subscription:
    channel: AbstractChannel
    queue: AbstractQueue
    consumer_tag: str

    async def close(self) -> None:
        await self.queue.cancel(self.consumer_tag)
        await self.channel.close()


async def subscribe(rabbit_client: RabbitClient, consumer: ConsumerTopology, handler: Handler) -> Subscription:
    """Declare the consumer's queue the Jamq way, apply its ordering and start consuming on a channel of its own."""
    assert rabbit_client.connection is not None, "RabbitClient is not connected"
    channel = await rabbit_client.connection.channel()
    if consumer.order is ProcessingOrder.SEQUENTIAL:
        await channel.set_qos(prefetch_count=1, global_=True)

    queue = await declare_consumer(channel, consumer)

    async def on_message(message: AbstractIncomingMessage) -> None:
        await settle(message, handler)

    consumer_tag = await queue.consume(on_message)
    return Subscription(channel=channel, queue=queue, consumer_tag=consumer_tag)


async def consume(rabbit_client: RabbitClient, consumer: ConsumerTopology, handler: Handler) -> None:
    """Consume until cancelled."""
    subscription = await subscribe(rabbit_client, consumer, handler)
    try:
        await asyncio.Event().wait()
    finally:
        await subscription.close()


async def consume_mail_queue(rabbit_client: RabbitClient, handler: Handler) -> None:
    await consume(rabbit_client, MAIL_SENDER, handler)
