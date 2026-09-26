import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import func, select

from application.clients.db.pg.dm.orm_models import Token, User
from application.data_access.pg.access import PgClient
from application.di.types import NotSingletonClient


class AccountRepository(NotSingletonClient):
    """Postgres-backed CRUD for `Users`/`Tokens`, the shared foundation of the account/login domain.

    `orm_models.py`'s `User`/`Token` are mapped with plain `Column(...)` declarations, not
    SQLAlchemy 2.0's `Mapped[T]` style, so mypy has no way to know an *instance* attribute
    (`user.Activated`) resolves to `T` rather than the class-level `Column[T]` -- there is no
    `Mapped[]`/plugin annotation here to tell it otherwise (confirmed: adding
    `sqlalchemy.ext.mypy.plugin` to `[tool.mypy]` and rerunning changed nothing, so this isn't a
    missing-config fix). Every attribute *mutation* below (`user.Activated = True`, etc.) is
    therefore `# type: ignore[assignment]` -- narrowly scoped per line, matching the one
    precedent already in this codebase (`users_repository.py`'s `# type: ignore[assignment]` on
    its `select(...)` call). No prior Postgres repository constructed or mutated a `User`/`Token`
    instance directly (they only `select`/`update`/`delete` by query), so this is the first call
    site to surface it.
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
            Role=0,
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
