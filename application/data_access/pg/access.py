from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, AsyncGenerator, Callable, Optional, Type

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from application.di import DI
from application.di.types import Client
from application.settings import Settings

if TYPE_CHECKING:
    # Only needed for the `Type[BaseRepository]` annotation below; importing it for real
    # would create a cycle (`base_repositoty.py` imports `PgClient` from this module to type
    # its own constructor -- see that file's docstring). `from __future__ import annotations`
    # above keeps every annotation in this module a lazy string, so this import never needs
    # to happen at runtime.
    from application.data_access.pg.base_repositoty import BaseRepository


class PgClient(Client):
    """Singleton wrapping the SQLAlchemy async engine and session factory.

    The engine owns a connection pool shared across every request, which is exactly what a
    singleton `Client` is for: `connect()` builds the (lazily connecting) engine and session
    factory once, `disconnect()` disposes the pool.

    `session()` is the per-call checkout, mirroring nuke's `Postgres.client(role)` pattern
    (see `nuke/pg/postgres.py`): the pool lives on this singleton, and every caller opens
    (and the `async with` block closes) its own `AsyncSession` from the shared pool via this
    `@asynccontextmanager` method -- not via a FastAPI-generator dependency. `DI.resolve`'s
    constructor-graph model has no equivalent for yield/teardown dependencies, so the
    previous `Depends(get_connection)` generator could not be ported as-is; this method is
    the replacement call site, used by `BaseRepository.execute()`.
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

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        if self.session_factory is None:
            raise RuntimeError("PgClient is not connected; DI.connect() must run before serving requests")
        async with self.session_factory() as session:
            yield session


pg_client = DI.resolve(PgClient)


def get_repository(
    repo_type: Type["BaseRepository"],
) -> Callable[[], "BaseRepository"]:
    """Build a FastAPI-`Depends`-compatible factory for a repository.

    `repo_type` now constructs from the singleton `PgClient` (each repository opens its own
    session per method call inside `BaseRepository.execute()`), not from a per-request
    `AsyncSession` extracted via `Depends(get_connection)`. Still used by `accountv2`'s
    `Depends`-based wiring (out of scope for this task); repositories that migrated onto
    `DI.inject` (`AdminRepository`, `UsersRepository`) no longer go through this factory at
    all -- `DI.resolve` builds them directly from their `NotSingletonClient` type hints.
    """

    def _get_repo() -> "BaseRepository":
        return repo_type(pg_client)

    return _get_repo
