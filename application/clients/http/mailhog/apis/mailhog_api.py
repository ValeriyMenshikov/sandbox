from typing import Optional

import httpx
from httpx import AsyncClient
from nuke_di import Client

from application.clients.http.base import BaseClient
from application.clients.http.mailhog.models.models import Item, Messages
from application.logger import get_logger
from application.services.mail.exceptions import MailNotFoundError
from application.settings import Settings


class MailhogApi(BaseClient, Client):
    """Does not call `BaseClient.__init__`: the httpx client is built in `connect()`."""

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
