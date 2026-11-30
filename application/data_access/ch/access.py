from typing import Optional

import orjson
from aiochclient import ChClient
from httpx import AsyncClient, Limits
from nuke_di import Client

from application.settings import Settings


class ClickHouseClient(Client):
    def __init__(self) -> None:
        self.client: Optional[ChClient] = None

    async def connect(self) -> None:
        settings = Settings()
        self.client = ChClient(
            AsyncClient(limits=Limits(max_keepalive_connections=10)),
            url=settings.ch_url,
            user=settings.CH_USER,
            password=settings.CH_PASSWORD,
            database=settings.CH_DB,
            json=orjson,
        )

    async def disconnect(self) -> None:
        if self.client is not None:
            await self.client.close()
        self.client = None

    @property
    def connection(self) -> ChClient:
        if self.client is None:
            raise RuntimeError("ClickHouseClient is not connected; DI.connect() must run before serving requests")
        return self.client
