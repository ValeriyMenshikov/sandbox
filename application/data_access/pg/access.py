from typing import (
    AsyncGenerator,
    Callable,
    Optional,
    Type,
)

from fastapi import Depends
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from application.data_access.pg.base_repositoty import BaseRepository
from application.di import DI
from application.di.types import Client
from application.settings import Settings


class PgClient(Client):
    """Singleton wrapping the SQLAlchemy async engine and session factory.

    The engine owns a connection pool shared across every request, which is
    exactly what a singleton `Client` is for: `connect()` builds the (lazily
    connecting) engine and session factory once, `disconnect()` disposes the
    pool. Individual `AsyncSession` objects handed out per request are *not*
    this client -- `get_connection()` below still opens a fresh session per
    request, unchanged from before.
    """

    def __init__(self) -> None:
        self.engine: Optional[AsyncEngine] = None
        self.session_factory: Optional[async_sessionmaker[AsyncSession]] = None

    async def connect(self) -> None:
        settings = Settings()
        self.engine = create_async_engine(url=settings.db_url, future=True, echo=True, pool_pre_ping=True)
        self.session_factory = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession, autoflush=False
        )

    async def disconnect(self) -> None:
        if self.engine is not None:
            await self.engine.dispose()
        self.engine = None
        self.session_factory = None


pg_client = DI.resolve(PgClient)


async def get_connection() -> AsyncGenerator[AsyncSession, None]:
    if pg_client.session_factory is None:
        raise RuntimeError("PgClient is not connected; DI.connect() must run before serving requests")

    async with pg_client.session_factory() as session:
        yield session


def get_repository(
    repo_type: Type[BaseRepository],
) -> Callable[[AsyncSession], BaseRepository]:
    def _get_repo(session: AsyncSession = Depends(get_connection)) -> BaseRepository:  # noqa: B008
        return repo_type(session)

    return _get_repo
