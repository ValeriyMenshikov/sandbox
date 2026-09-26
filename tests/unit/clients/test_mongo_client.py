"""MongoClient: connect() builds the motor-backed database handle, disconnect() closes it.

Unlike PgClient's lazy `create_async_engine`/RedisClient's lazy `redis.asyncio.Redis`,
`AsyncIOMotorClient` construction is also non-blocking (no socket opened until a command is
issued), but `client.database.name` still requires a real, reachable Mongo to resolve the
default database against -- matching the existing `test_pg_client.py`/`test_redis_client.py`
precedent of exercising the real client against the live compose stack's infra.
"""

import asyncio

from application.clients.db.mongo.access import MongoClient


def test_mongo_client_connect_builds_database_from_settings() -> None:
    async def _run() -> None:
        client = MongoClient()
        assert client.database is None
        await client.connect()
        try:
            assert client.database is not None
            assert client.database.name == "sandbox"
        finally:
            await client.disconnect()
            assert client.database is None

    asyncio.run(_run())


def test_mongo_client_disconnect_before_connect_is_a_noop() -> None:
    async def _run() -> None:
        client = MongoClient()
        await client.disconnect()  # must not raise
        assert client.database is None

    asyncio.run(_run())
