import dataclasses
import uuid
from datetime import datetime, timedelta
from typing import Optional

from nuke_di import Client

from application.logger import LOGGER
from application.services.admin.repository.admin_repository import AdminRepository


@dataclasses.dataclass
class AdminService(Client):
    admin_repository: AdminRepository

    async def create_readonly_user(
        self,
        username: str,
        password: str,
        expiration_date: datetime,
    ) -> None:
        user_exists = await self.admin_repository.check_user_exists(username)
        if user_exists:
            LOGGER.warning(f"User '{username}' already exists. Updating permissions and expiration date.")
            await self.admin_repository.revoke_user_access(username)

        await self.admin_repository.create_readonly_user(
            username=username,
            password=password,
            expiration_date=expiration_date,
        )

        LOGGER.info(f"Successfully created/updated read-only user '{username}' with expiration date: {expiration_date}")

    async def revoke_user_access(self, username: str) -> None:
        user_exists = await self.admin_repository.check_user_exists(username)
        if not user_exists:
            LOGGER.warning(f"User '{username}' does not exist. Cannot revoke access.")
            return

        await self.admin_repository.revoke_user_access(username)
        LOGGER.info(f"Successfully revoked access for user '{username}'")

    async def get_user_expiration_date(self, username: str) -> datetime:
        expiration_date = await self.admin_repository.get_user_expiration_date(username)
        if expiration_date is None:
            raise Exception(f"User '{username}' does not exist or has no expiration date")

        return expiration_date

    async def extend_user_access(self, username: str, days_to_extend: int) -> datetime:
        user_exists = await self.admin_repository.check_user_exists(username)
        if not user_exists:
            raise Exception(f"User '{username}' does not exist")

        current_expiration = await self.admin_repository.get_user_expiration_date(username)

        if current_expiration is None:
            current_expiration = datetime.now()

        new_expiration_date = current_expiration + timedelta(days=days_to_extend)

        await self.admin_repository.extend_user_access(username, new_expiration_date)

        LOGGER.info(f"Successfully extended access for user '{username}' until {new_expiration_date}")

        return new_expiration_date

    async def upsert_forum_moderator(
        self,
        forum_moderator_id: uuid.UUID,
        forum_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        await self.admin_repository.upsert_forum_moderator(
            forum_moderator_id=forum_moderator_id,
            forum_id=forum_id,
            user_id=user_id,
        )

    async def get_forum_moderator(self, forum_moderator_id: uuid.UUID) -> Optional[dict[str, uuid.UUID]]:
        return await self.admin_repository.get_forum_moderator(
            forum_moderator_id=forum_moderator_id,
        )
