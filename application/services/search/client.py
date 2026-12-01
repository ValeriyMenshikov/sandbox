from typing import Optional

from nuke_di import Client
from opensearchpy import AsyncOpenSearch

from application.settings import Settings


class OpenSearchClient(Client):
    """The dm's `IOpenSearchClient`; the connection opens lazily, so a down OpenSearch does not stop the process."""

    def __init__(self) -> None:
        self.client: Optional[AsyncOpenSearch] = None

    async def connect(self) -> None:
        settings = Settings()
        self.client = AsyncOpenSearch(
            hosts=[{"host": settings.OPENSEARCH_HOST, "port": settings.OPENSEARCH_PORT}], use_ssl=False
        )

    async def disconnect(self) -> None:
        if self.client is not None:
            await self.client.close()
        self.client = None

    @property
    def api(self) -> AsyncOpenSearch:
        assert self.client is not None, "OpenSearchClient is not connected; DI.connect() must run first"
        return self.client
