"""PgClient: connect() builds the pooled engine/session factory, disconnect() disposes it.

`create_async_engine` is lazy -- constructing it performs no I/O -- so this exercises
the real client with no Postgres server required.

`PgClient.session()` replaced the old `Depends(get_connection)` generator (see
`application/data_access/pg/access.py`'s module docstring for why: `DI.resolve`'s
constructor-graph model has no yield/teardown equivalent). These tests mock the session
factory itself, so `session()`/`BaseRepository.execute()` are exercised without a live
Postgres server either.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import text

from application.data_access.pg.access import PgClient
from application.data_access.pg.base_repositoty import BaseRepository


def test_pg_client_connect_then_disconnect_lifecycle() -> None:
    client = PgClient()
    assert client.engine is None
    assert client.session_factory is None

    async def _run() -> None:
        await client.connect()
        assert client.engine is not None
        assert client.session_factory is not None

        await client.disconnect()
        assert client.engine is None
        assert client.session_factory is None

    asyncio.run(_run())


def test_session_raises_before_di_connects() -> None:
    """`session()` must fail loudly, not hand out a session against a never-built engine.

    This uses a fresh `PgClient`, not the real module-level singleton, but the behaviour it
    exercises (raising before `connect()` has run) is identical to what the real singleton
    guarantees for the whole test suite: nothing here ever calls `DI.connect()`.
    """
    client = PgClient()

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            async with client.session():
                pass

    asyncio.run(_run())


def _fake_session_factory() -> MagicMock:
    """A `session_factory()` stand-in shaped like `async_sessionmaker`'s call result.

    `PgClient.session()` does `async with self.session_factory() as session: yield session`,
    so the factory's return value needs to itself be an async context manager. `AsyncMock`
    gives every method (`__aenter__`/`__aexit__`) an awaitable by default.
    """
    fake_session = AsyncMock()
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = fake_session
    factory.return_value.__aexit__.return_value = None
    return factory


def test_session_yields_a_session_from_the_connected_factory() -> None:
    client = PgClient()
    factory = _fake_session_factory()
    client.session_factory = factory  # type: ignore[assignment]

    async def _run() -> None:
        async with client.session() as session:
            assert session is factory.return_value.__aenter__.return_value

    asyncio.run(_run())
    factory.assert_called_once()


def test_base_repository_execute_opens_a_session_and_commits_by_default() -> None:
    """`BaseRepository.execute()` opens a session per call via `PgClient.session()`.

    Proves the redesigned contract end to end: no live Postgres, no `AsyncSession` handed in
    at construction (the old shape) -- just the singleton `PgClient`, mocked at the session
    factory boundary.
    """
    client = PgClient()
    factory = _fake_session_factory()
    client.session_factory = factory  # type: ignore[assignment]
    fake_session = factory.return_value.__aenter__.return_value

    repo = BaseRepository(client)
    query = text("SELECT 1")

    async def _run() -> None:
        await repo.execute(query)

    asyncio.run(_run())

    fake_session.execute.assert_awaited_once_with(query)
    fake_session.commit.assert_awaited_once()


def test_base_repository_execute_skips_commit_when_autocommit_is_false() -> None:
    client = PgClient()
    factory = _fake_session_factory()
    client.session_factory = factory  # type: ignore[assignment]
    fake_session = factory.return_value.__aenter__.return_value

    repo = BaseRepository(client)
    query = text("SELECT 1")

    async def _run() -> None:
        await repo.execute(query, autocommit=False)

    asyncio.run(_run())

    fake_session.execute.assert_awaited_once_with(query)
    fake_session.commit.assert_not_called()
