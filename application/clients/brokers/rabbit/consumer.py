import json
import logging
from typing import Awaitable, Callable

from application.clients.brokers.rabbit.producer import MAIL_QUEUE, RabbitClient

logger = logging.getLogger(__name__)


async def consume_queue(
    rabbit_client: RabbitClient, queue_name: str, handler: Callable[[dict], Awaitable[None]]
) -> None:
    """Drain `queue_name` forever, calling `handler` for every message body and acking on success.

    Uses a passive `get_queue` lookup, not `declare_queue`: the mail topology is already declared
    durable by `RabbitClient.connect()`, so this consumer only needs to attach to it.
    """
    assert rabbit_client.channel is not None, "RabbitClient is not connected"
    queue = await rabbit_client.channel.get_queue(queue_name)
    async with queue.iterator() as queue_iter:
        async for message in queue_iter:
            async with message.process():
                body = json.loads(message.body.decode("utf-8"))
                await handler(body)


async def consume_mail_queue(rabbit_client: RabbitClient, handler: Callable[[dict], Awaitable[None]]) -> None:
    await consume_queue(rabbit_client, MAIL_QUEUE, handler)
