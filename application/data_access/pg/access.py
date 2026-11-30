from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional

from nuke_di import Client
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from application.settings import Settings


class PgClient(Client):
    """`session()` opens a session per call from the shared engine."""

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
