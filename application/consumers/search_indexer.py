import logging
import uuid

from nuke_di import entrypoint

from application.clients.brokers.rabbit.consumer import consume
from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.brokers.rabbit.topology import SEARCH_ENGINE
from application.services.search.grpc_service import PORT, SearchGrpcServer
from application.services.search.indexer import IndexingService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@entrypoint
async def main(rabbit_client: RabbitClient, indexing: IndexingService, search_server: SearchGrpcServer) -> None:
    # `search_server` connects with the other clients and serves until the process ends
    logger.info("Search gRPC is serving on :%s, consuming %s", PORT, SEARCH_ENGINE.queue)

    async def handle(message: dict) -> None:
        await indexing.handle(int(message["type"]), uuid.UUID(message["entityId"]))

    await consume(rabbit_client, SEARCH_ENGINE, handle)
