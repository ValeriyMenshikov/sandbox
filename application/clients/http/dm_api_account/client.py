from nuke_di import Client

from application.clients.http.base import Configuration
from application.clients.http.dm_api_account.apis.account_api import AccountApi
from application.settings import Settings


class AccountApiClient(AccountApi, Client):
    """The generated `AccountApi` (old dm proxy) as a client, for `accountV2`."""

    def __init__(self) -> None:
        settings = Settings()
        super().__init__(Configuration(host=settings.HTTP_API_ACCOUNT, disable_log=settings.DISABLE_LOG))

    async def disconnect(self) -> None:
        await self.session.aclose()
