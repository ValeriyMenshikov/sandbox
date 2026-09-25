"""PgClient: connect() builds the pooled engine/session factory, disconnect() disposes it.

`create_async_engine` is lazy -- constructing it performs no I/O -- so this exercises
the real client with no Postgres server required.
"""

import asyncio

import pytest

from application.data_access.pg.access import PgClient, get_connection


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


def test_get_connection_raises_before_di_connects() -> None:
    """`get_connection` must fail loudly, not hand out a session against a never-built engine.

    This uses the real, module-level `pg_client` singleton that `get_connection`
    delegates to. Nothing in this test suite ever calls `DI.connect()` on the global
    `DI`, so it is guaranteed to still be unconnected here.
    """

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            async for _ in get_connection():
                pass

    asyncio.run(_run())
