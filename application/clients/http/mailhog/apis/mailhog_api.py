from typing import Optional

import httpx
from httpx import AsyncClient

from application.clients.http.base import BaseClient
from application.clients.http.mailhog.models.models import Item, Messages
from application.di import DI
from application.di.types import Client
from application.logger import get_logger
from application.services.mail.exceptions import MailNotFoundError
from application.settings import Settings


class MailhogApi(BaseClient, Client):
    """Singleton HTTP client for the Mailhog API.

    `BaseClient` (`application/clients/http/base.py`) was built for the request-scoped
    `Configuration(host=..., disable_log=...)` pattern the other `dm_api_account`/
    `dm_api_forum` proxy clients still use (untouched, out of scope for this task) -- a fresh
    `httpx.AsyncClient` built per construction. Mailhog is permanent infrastructure, not a
    client scheduled for deletion, so it gets the same treatment as `PgClient`/`RedisClient`/
    `ClickHouseClient`: a persistent `httpx.AsyncClient` built once in `connect()` from
    `Settings()` directly, closed in `disconnect()`, and resolved once at module scope below so
    `DI.connect()`/`DI.disconnect()` drive its lifecycle automatically.

    `__init__` deliberately does not call `BaseClient.__init__` (that would need a
    `Configuration` object and build the `AsyncClient` eagerly, before `connect()` runs); it
    sets the same attributes `BaseClient`'s inherited `post`/`get`/`put`/`delete`/
    `_send_request` methods expect (`host`, `disable_log`, `session`, `log`) directly.
    """

    def __init__(self) -> None:
        settings = Settings()
        self.host = settings.HTTP_MAILHOG
        self.disable_log = settings.DISABLE_LOG
        self.session: Optional[AsyncClient] = None
        self.log = get_logger(__name__).bind(service="api")

    async def connect(self) -> None:
        self.session = AsyncClient(base_url=self.host)

    async def disconnect(self) -> None:
        if self.session is not None:
            await self.session.aclose()
        self.session = None

    async def _send_request(self, method: str, path: str, **kwargs: object) -> httpx.Response:
        if self.session is None:
            raise RuntimeError("MailhogApi is not connected; DI.connect() must run before serving requests")
        return await super()._send_request(method, path, **kwargs)

    async def get_api_v2_messages(self, limit=50):
        params = {
            "limit": limit,
        }
        response = await self.get(
            path="/api/v2/messages",
            params=params,
        )
        return Messages.model_validate_json(response.content)

    async def get_api_v2_search(self, kind, query, start=0, limit=50):
        params = {"kind": kind, "query": query, "start": start, "limit": limit}
        response = await self.get(
            path="/api/v2/search",
            params=params,
        )
        return Messages.model_validate_json(response.content)

    async def delete_api_v1_messages(self):
        response = await self.delete(path="/api/v1/messages")
        return response

    async def get_api_v1_message(self, message_id: str):
        response = await self.get(path=f"/api/v1/messages/{message_id}")
        if response.text == "null":
            raise MailNotFoundError
        return Item.model_validate_json(response.content)

    async def delete_api_v1_message(self, message_id: str):
        try:
            response = await self.delete(path=f"/api/v1/messages/{message_id}")
        except httpx.HTTPStatusError as e:
            raise MailNotFoundError from e
        return response


mailhog_client = DI.resolve(MailhogApi)
