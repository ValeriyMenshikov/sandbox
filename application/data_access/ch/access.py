from typing import AsyncGenerator, Optional

import orjson
from aiochclient import ChClient
from httpx import AsyncClient, Limits

from application.di import DI
from application.di.types import Client
from application.settings import Settings


class ClickHouseClient(Client):
    """Singleton wrapping the aiochclient client (itself backed by a pooled httpx.AsyncClient).

    The httpx client keeps a keepalive connection pool, meant to be shared
    across requests, so this is a singleton `Client`: `connect()` builds the
    (lazily connecting) client, `disconnect()` closes it. Previously
    `get_ch_connection()` opened and closed a fresh httpx pool on every
    request via `async with`; it now reuses this shared pool instead, which
    is strictly cheaper and matches how `get_ch_client()` (used by the Kafka
    consumers) already treated the client as long-lived.
    """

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


ch_client = DI.resolve(ClickHouseClient)


async def get_ch_connection() -> AsyncGenerator[ChClient, None]:
    if ch_client.client is None:
        raise RuntimeError("ClickHouseClient is not connected; DI.connect() must run before serving requests")

    yield ch_client.client


async def get_ch_client() -> ChClient:
    if ch_client.client is None:
        raise RuntimeError("ClickHouseClient is not connected; DI.connect() must run before serving requests")

    return ch_client.client
