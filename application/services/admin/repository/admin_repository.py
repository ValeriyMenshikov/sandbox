import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.engine import Result
from sqlalchemy.sql import bindparam

from application.data_access.pg.base_repositoty import BaseRepository
from application.logger import LOGGER


class AdminRepository(BaseRepository):
    async def create_readonly_user(
        self,
        username: str,
        password: str,
        expiration_date: datetime,
    ) -> None:
        try:
            # CREATE USER takes no bind parameters, so values are inlined; quotes and backslashes are already
            # rejected by CreateReadOnlyUserRequest, the ''-doubling is defence in depth
            safe_username = username.replace("'", "''")
            safe_password = password.replace("'", "''")

            expiration_date_str = expiration_date.strftime("%Y-%m-%d %H:%M:%S")

            await self.execute(
                text(
                    f"CREATE USER \"{safe_username}\" WITH PASSWORD '{safe_password}' "
                    f"VALID UNTIL '{expiration_date_str}'"
                )
            )

            await self.execute(text(f'GRANT USAGE ON SCHEMA public TO "{safe_username}"'))

            await self.execute(text(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{safe_username}"'))

            await self.execute(
                text(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO "{safe_username}"')
            )

            LOGGER.info(f"Successfully created read-only user '{username}' with expiration date: {expiration_date_str}")
        except Exception as e:
            LOGGER.error(f"Error creating read-only user: {e}")
            try:
                await self.execute(text(f'DROP USER IF EXISTS "{safe_username}"'))
            except Exception as drop_error:
                LOGGER.error(f"Failed to drop user after error: {drop_error}")
            raise Exception(f"Failed to create read-only user: {str(e)}") from e

    async def revoke_user_access(self, username: str) -> None:
        try:
            safe_username = username.replace("'", "''")

            await self.execute(text(f'REVOKE ALL PRIVILEGES ON SCHEMA public FROM "{safe_username}"'))

            await self.execute(text(f'REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM "{safe_username}"'))

            current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            await self.execute(text(f"ALTER USER \"{safe_username}\" VALID UNTIL '{current_time}'"))

            LOGGER.info(f"Successfully revoked access for user '{username}'")
        except Exception as e:
            LOGGER.error(f"Error revoking user access: {e}")
            raise Exception(f"Failed to revoke user access: {str(e)}") from e

    async def check_user_exists(self, username: str) -> bool:
        try:
            result: Result = await self.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :username").bindparams(
                    bindparam("username", value=username),
                )
            )

            return result.scalar() is not None
        except Exception as e:
            LOGGER.error(f"Error checking if user exists: {e}")
            return False

    async def get_user_expiration_date(self, username: str) -> Optional[datetime]:
        try:
            result: Result = await self.execute(
                text("SELECT rolvaliduntil FROM pg_roles WHERE rolname = :username").bindparams(
                    bindparam("username", value=username),
                )
            )

            expiration_date = result.scalar()

            if expiration_date is not None:
                return expiration_date

            return None
        except Exception as e:
            LOGGER.error(f"Error getting user expiration date: {e}")
            return None

    async def extend_user_access(self, username: str, new_expiration_date: datetime) -> None:
        try:
            safe_username = username.replace("'", "''")

            expiration_date_str = new_expiration_date.strftime("%Y-%m-%d %H:%M:%S")

            await self.execute(text(f"ALTER USER \"{safe_username}\" VALID UNTIL '{expiration_date_str}'"))

            LOGGER.info(f"Successfully extended access for user '{username}' until {expiration_date_str}")
        except Exception as e:
            LOGGER.error(f"Error extending user access: {e}")
            raise Exception(f"Failed to extend user access: {str(e)}") from e

    async def upsert_forum_moderator(
        self,
        forum_moderator_id: uuid.UUID,
        forum_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        try:
            await self.execute(
                text(
                    'INSERT INTO public."ForumModerators" ("ForumModeratorId", "ForumId", "UserId")\n'
                    "VALUES (:forum_moderator_id, :forum_id, :user_id)\n"
                    'ON CONFLICT ("ForumModeratorId") DO UPDATE\n'
                    'SET "ForumId" = EXCLUDED."ForumId", "UserId" = EXCLUDED."UserId"'
                ).bindparams(
                    bindparam("forum_moderator_id", value=forum_moderator_id, type_=PGUUID(as_uuid=True)),
                    bindparam("forum_id", value=forum_id, type_=PGUUID(as_uuid=True)),
                    bindparam("user_id", value=user_id, type_=PGUUID(as_uuid=True)),
                )
            )
        except Exception as e:
            LOGGER.error(f"Error upserting forum moderator: {e}")
            raise Exception(f"Failed to upsert forum moderator: {str(e)}") from e

    async def get_forum_moderator(self, forum_moderator_id: uuid.UUID) -> Optional[dict[str, uuid.UUID]]:
        try:
            result: Result = await self.execute(
                text(
                    'SELECT "ForumModeratorId", "ForumId", "UserId"\n'
                    'FROM public."ForumModerators"\n'
                    'WHERE "ForumModeratorId" = :forum_moderator_id'
                ).bindparams(
                    bindparam("forum_moderator_id", value=forum_moderator_id, type_=PGUUID(as_uuid=True)),
                ),
                autocommit=False,
            )
            row = result.mappings().one_or_none()
            if row is None:
                return None
            return {
                "forum_moderator_id": row["ForumModeratorId"],
                "forum_id": row["ForumId"],
                "user_id": row["UserId"],
            }
        except Exception as e:
            LOGGER.error(f"Error getting forum moderator: {e}")
            raise Exception(f"Failed to get forum moderator: {str(e)}") from e
