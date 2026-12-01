import grpc
from grpc_reflection.v1alpha import reflection
from nuke_di import Client

from application.clients.grpc.account import account_pb2, account_pb2_grpc
from application.clients.grpc.account_proxy import account_proxy_pb2, account_proxy_pb2_grpc
from application.clients.grpc.kafka import kafka_pb2, kafka_pb2_grpc
from application.clients.grpc.kafka.kafka_api import KafkaStreamService
from application.services.account.grpc_service import AccountGrpcService, DmAccountGrpcService
from application.settings import Settings

PORT = 50051
DM_PORT = 5055  # dm's own `account.AccountService`, as dm's compose publishes it


class GrpcServer(Client):
    """The sandbox gRPC servers: `account_proxy` and the Kafka stream on :50051, dm's `account` service on :5055."""

    def __init__(self, account: AccountGrpcService, dm_account: DmAccountGrpcService) -> None:
        self._account = account
        self._dm_account = dm_account
        self._servers: list[grpc.aio.Server] = []

    @staticmethod
    def _new_server() -> grpc.aio.Server:
        return grpc.aio.server(
            options=[
                ("grpc.http2.min_ping_interval_without_data_ms", 1000),
                ("grpc.http2.max_ping_strikes", 3),
            ],
        )

    async def connect(self) -> None:
        sandbox = self._new_server()
        account_proxy_pb2_grpc.add_AccountServiceProxyServicer_to_server(self._account, sandbox)
        kafka_pb2_grpc.add_KafkaStreamServiceServicer_to_server(KafkaStreamService(settings=Settings()), sandbox)
        services = [
            *account_proxy_pb2.DESCRIPTOR.services_by_name.values(),
            *kafka_pb2.DESCRIPTOR.services_by_name.values(),
        ]
        reflection.enable_server_reflection([reflection.SERVICE_NAME, *(s.full_name for s in services)], sandbox)
        sandbox.add_insecure_port(f"[::]:{PORT}")

        dm = self._new_server()
        account_pb2_grpc.add_AccountServiceServicer_to_server(self._dm_account, dm)
        dm_services = account_pb2.DESCRIPTOR.services_by_name.values()
        reflection.enable_server_reflection([reflection.SERVICE_NAME, *(s.full_name for s in dm_services)], dm)
        dm.add_insecure_port(f"[::]:{DM_PORT}")

        for server in (sandbox, dm):
            await server.start()
            self._servers.append(server)

    async def disconnect(self) -> None:
        for server in self._servers:
            await server.stop(None)
        self._servers = []
