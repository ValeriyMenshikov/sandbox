from typing import Optional

import grpc
from grpc_reflection.v1alpha import reflection
from nuke_di import Client

from application.clients.grpc.account_proxy import account_proxy_pb2, account_proxy_pb2_grpc
from application.clients.grpc.kafka import kafka_pb2, kafka_pb2_grpc
from application.clients.grpc.kafka.kafka_api import KafkaStreamService
from application.services.account.grpc_service import AccountGrpcService
from application.settings import Settings

PORT = 50051


class GrpcServer(Client):
    """The sandbox gRPC server: dm's account service as `account_proxy`, and the Kafka stream."""

    def __init__(self, account: AccountGrpcService) -> None:
        self._account = account
        self._server: Optional[grpc.aio.Server] = None

    async def connect(self) -> None:
        server = grpc.aio.server(
            options=[
                ("grpc.http2.min_ping_interval_without_data_ms", 1000),
                ("grpc.http2.max_ping_strikes", 3),
            ],
        )
        account_proxy_pb2_grpc.add_AccountServiceProxyServicer_to_server(self._account, server)
        kafka_pb2_grpc.add_KafkaStreamServiceServicer_to_server(KafkaStreamService(settings=Settings()), server)
        services = [
            *account_proxy_pb2.DESCRIPTOR.services_by_name.values(),
            *kafka_pb2.DESCRIPTOR.services_by_name.values(),
        ]
        reflection.enable_server_reflection([reflection.SERVICE_NAME, *(s.full_name for s in services)], server)
        server.add_insecure_port(f"[::]:{PORT}")
        await server.start()
        self._server = server

    async def disconnect(self) -> None:
        if self._server is not None:
            await self._server.stop(None)
        self._server = None
