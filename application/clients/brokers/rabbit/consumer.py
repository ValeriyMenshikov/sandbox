import json
import logging
from typing import Awaitable, Callable

from application.clients.brokers.rabbit.producer import MAIL_QUEUE, RabbitClient

logger = logging.getLogger(__name__)


async def consume_queue(
    rabbit_client: RabbitClient, queue_name: str, handler: Callable[[dict], Awaitable[None]]
) -> None:
    """Consume `queue_name` forever; the queue is declared by `RabbitClient.connect()`."""
    assert rabbit_client.channel is not None, "RabbitClient is not connected"
    queue = await rabbit_client.channel.get_queue(queue_name)
    async with queue.iterator() as queue_iter:
        async for message in queue_iter:
            async with message.process():
                body = json.loads(message.body.decode("utf-8"))
                await handler(body)


async def consume_mail_queue(rabbit_client: RabbitClient, handler: Callable[[dict], Awaitable[None]]) -> None:
    await consume_queue(rabbit_client, MAIL_QUEUE, handler)
