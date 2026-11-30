import uuid
from datetime import datetime
from typing import Optional

from nuke_di import Client
from sqlalchemy import func, select, update

from application.clients.db.pg.dm.orm_models import Token, User
from application.data_access.pg.access import PgClient
from application.services.dm.users import ROLE_PLAYER


class AccountRepository(Client):
    """`Users`/`Tokens` in Postgres.

    The ORM models use plain `Column(...)`, not `Mapped[T]`, so mypy types instance attributes as `Column[T]`:
    hence the `# type: ignore[assignment]` on every mutation.
    """

    def __init__(self, pg_client: PgClient) -> None:
        self._pg_client = pg_client

    async def create_user(self, login: str, email: str, password_hash: str, salt: str = "") -> User:
        user = User(
            UserId=uuid.uuid4(),
            Login=login,
            Email=email,
            PasswordHash=password_hash,
            Salt=salt,
            RegistrationDate=func.now(),
            Role=ROLE_PLAYER,
            AccessPolicy=0,
            RatingDisabled=False,
            QualityRating=0,
            QuantityRating=0,
            Activated=False,
            CanMerge=False,
            IsRemoved=False,
        )
        async with self._pg_client.session() as session:
            session.add(user)
            await session.commit()
            await session.refresh(user)
        return user

    async def get_by_login(self, login: str) -> Optional[User]:
        async with self._pg_client.session() as session:
            result = await session.execute(select(User).where(func.lower(User.Login) == login.lower()))
            return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> Optional[User]:
        async with self._pg_client.session() as session:
            result = await session.execute(select(User).where(func.lower(User.Email) == email.lower()))
            return result.scalar_one_or_none()

    async def get_by_id(self, user_id: uuid.UUID) -> Optional[User]:
        async with self._pg_client.session() as session:
            result = await session.execute(select(User).where(User.UserId == user_id))
            return result.scalar_one_or_none()

    async def touch(self, user_id: uuid.UUID) -> None:
        """Set LastVisitDate, as dm does on a visit: the community list shows users seen within 30 days."""
        async with self._pg_client.session() as session:
            await session.execute(update(User).where(User.UserId == user_id).values(LastVisitDate=func.now()))
            await session.commit()

    async def login_taken(self, login: str) -> bool:
        return await self.get_by_login(login) is not None

    async def email_taken(self, email: str) -> bool:
        return await self.get_by_email(email) is not None

    async def mark_activated(self, user_id: uuid.UUID) -> None:
        user = await self.get_by_id(user_id)
        assert user is not None
        async with self._pg_client.session() as session:
            user.Activated = True  # type: ignore[assignment]
            session.add(user)
            await session.commit()

    async def set_email_and_deactivate(self, user_id: uuid.UUID, email: str) -> None:
        user = await self.get_by_id(user_id)
        assert user is not None
        async with self._pg_client.session() as session:
            user.Email = email  # type: ignore[assignment]
            user.Activated = False  # type: ignore[assignment]
            session.add(user)
            await session.commit()

    async def set_password(self, user_id: uuid.UUID, password_hash: str) -> None:
        user = await self.get_by_id(user_id)
        assert user is not None
        async with self._pg_client.session() as session:
            user.PasswordHash = password_hash  # type: ignore[assignment]
            session.add(user)
            await session.commit()

    async def create_token(self, user_id: uuid.UUID, token_type: int) -> Token:
        token = Token(
            TokenId=uuid.uuid4(),
            UserId=user_id,
            CreateDate=func.now(),
            Type=token_type,
            IsRemoved=False,
        )
        async with self._pg_client.session() as session:
            session.add(token)
            await session.commit()
            await session.refresh(token)
        return token

    async def find_valid_token(self, token_id: uuid.UUID, token_type: int, created_since: datetime) -> Optional[Token]:
        async with self._pg_client.session() as session:
            result = await session.execute(
                select(Token).where(
                    Token.TokenId == token_id,
                    Token.Type == token_type,
                    Token.CreateDate > created_since,
                    Token.IsRemoved.is_(False),
                )
            )
            return result.scalar_one_or_none()

    async def mark_token_removed(self, token_id: uuid.UUID) -> None:
        async with self._pg_client.session() as session:
            result = await session.execute(select(Token).where(Token.TokenId == token_id))
            token = result.scalar_one_or_none()
            if token is not None:
                token.IsRemoved = True  # type: ignore[assignment]
                session.add(token)
                await session.commit()
