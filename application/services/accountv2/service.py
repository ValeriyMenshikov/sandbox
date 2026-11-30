import dataclasses
import uuid

from nuke_di import Client

from application.clients.smtp.client import MailClient
from application.services.account.schema import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    ResetPasswordRequest,
    UserDetailsEnvelope,
    UserEnvelope,
)
from application.services.account.service import AccountService as DmAccountService
from application.services.accountv2.exceptions import AuthorizationError, EmailNotRegisteredError
from application.services.accountv2.repository.account_cache import AccountCache
from application.services.accountv2.repository.account_repository import AccountRepository
from application.services.accountv2.schema import UserSchema
from application.services.dm.problems import DmValidationError


@dataclasses.dataclass
class AccountService(Client):
    """The sandbox's own account methods, on top of the dm account emulation."""

    dm_account: DmAccountService
    account_cache: AccountCache
    mail_client: MailClient
    account_repository: AccountRepository

    async def _login(self, token: str) -> str:
        user = await self.dm_account.authenticate(token)
        if user is None:
            raise AuthorizationError
        return str(user.Login)

    async def get_info(self, token: str) -> UserDetailsEnvelope:
        login = await self.account_cache.get_login(token)
        if login:
            cached = await self.account_cache.get_account_info(login=login)
            if cached is not None:
                return cached
        details = await self.dm_account.get_current(token)
        await self.account_cache.set_login(token=token, login=details.resource.login)
        await self.account_cache.set_account_info(user_details=details)
        return details

    async def update_info(self, token: str, user: UserSchema) -> UserDetailsEnvelope:
        login = await self._login(token)
        await self.account_repository.update_user(user_login=login, user=user)
        return await self.dm_account.get_current(token)

    async def reset_password(self, reset_password_model: ResetPasswordRequest) -> UserEnvelope:
        return await self.dm_account.reset_password(reset_password_model)

    async def change_password(self, change_password_model: ChangePasswordRequest) -> UserEnvelope:
        if not change_password_model.token:
            raise DmValidationError({"Token": ["Empty"]})
        return await self.dm_account.change_password_by_token(change_password_model)

    async def change_email(self, change_mail_model: ChangeEmailRequest) -> UserEnvelope:
        return await self.dm_account.change_email(
            change_mail_model.login, change_mail_model.password, change_mail_model.email
        )

    async def delete_account(self, token: str, email: str) -> None:
        login = await self._login(token)
        dataset = await self.account_repository.get_user(login=login)
        if dataset.Email != email:
            raise EmailNotRegisteredError

        delete_token = uuid.uuid4()
        await self.mail_client.send_email(
            subject="Delete account",
            text=f"Token for delete your account: {delete_token}, expires in 5 minutes",
            to=email,
        )
        await self.account_cache.set_delete_account_token(token=token, delete_token=str(delete_token).encode("utf-8"))

    async def delete_account_by_token(self, token: str, delete_token: str) -> str:
        login = await self._login(token)
        confirmation_token = await self.account_cache.get_delete_account_token(token=token)
        if confirmation_token == delete_token:
            await self.account_repository.delete_account(login=login)
            return "ok"
        return "error"
