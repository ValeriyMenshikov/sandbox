"""The dm's SearchEngineService (search.proto) and the gRPC server that hosts it on :5052."""

from typing import Any, Optional

import grpc
from grpc_reflection.v1alpha import reflection
from nuke_di import Client

from application.clients.grpc.search import search_pb2, search_pb2_grpc
from application.services.search.service import SearchService

PORT = 5052


class SearchEngineGrpc(search_pb2_grpc.SearchEngineServicer):
    def __init__(self, search_service: SearchService) -> None:
        self._search = search_service

    async def Search(self, request: Any, context: Any) -> Any:  # noqa: N802
        result = await self._search.search(request.query, list(request.searchAcross), request.skip, request.size)
        return search_pb2.SearchResponse(
            total=result.total,
            entities=[
                search_pb2.SearchResponse.SearchResultEntity(
                    id=str(entity.id),
                    type=int(entity.type),  # type: ignore[arg-type]
                    foundTitle=entity.found_title,
                    originalTitle=entity.original_title,
                    foundText=entity.found_text,
                )
                for entity in result.entities
            ],
        )


class SearchGrpcServer(Client):
    """Serves the search for the lifetime of the process: dm's consumer hosts it next to the indexer."""

    def __init__(self, search_service: SearchService) -> None:
        self._search = search_service
        self._server: Optional[grpc.aio.Server] = None

    async def connect(self) -> None:
        server = grpc.aio.server()
        search_pb2_grpc.add_SearchEngineServicer_to_server(SearchEngineGrpc(self._search), server)
        names = [s.full_name for s in search_pb2.DESCRIPTOR.services_by_name.values()]
        reflection.enable_server_reflection([reflection.SERVICE_NAME, *names], server)
        server.add_insecure_port(f"[::]:{PORT}")
        await server.start()
        self._server = server

    async def disconnect(self) -> None:
        if self._server is not None:
            await self._server.stop(None)
        self._server = None
