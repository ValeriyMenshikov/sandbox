import json
import logging
import uuid

import aio_pika
from aio_pika import ExchangeType
from nuke_di import entrypoint

from application.services.search.grpc_service import PORT, SearchGrpcServer
from application.services.search.indexer import INDEXED_EVENTS, IndexingService
from application.settings import Settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

QUEUE = "dm.search-engine"
EXCHANGE = "dm.events"


async def _consume(indexing: IndexingService) -> None:
    """Jamq's `RabbitConsumerParameters(..., Unmanaged)`: a durable queue bound to `dm.events`, no prefetch limit."""
    connection = await aio_pika.connect_robust(Settings().rabbit_url)
    async with connection:
        channel = await connection.channel()
        exchange = await channel.declare_exchange(EXCHANGE, ExchangeType.TOPIC, durable=True)
        queue = await channel.declare_queue(QUEUE, durable=True, exclusive=False, auto_delete=False)
        for event in INDEXED_EVENTS:
            await queue.bind(exchange, routing_key=event.routing_key)
        async with queue.iterator() as messages:
            async for message in messages:
                try:
                    body = json.loads(message.body.decode("utf-8"))
                    await indexing.handle(int(body["type"]), uuid.UUID(body["entityId"]))
                except Exception:
                    logger.exception("Could not index %s", message.body)
                    await message.nack(requeue=False)
                else:
                    await message.ack()


@entrypoint
async def main(indexing: IndexingService, search_server: SearchGrpcServer) -> None:
    # `search_server` connects with the other clients and serves until the process ends
    logger.info("Search gRPC is serving on :%s, consuming %s", PORT, QUEUE)
    await _consume(indexing)
