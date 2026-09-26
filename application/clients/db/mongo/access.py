from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from application.di import DI
from application.di.types import Client
from application.settings import Settings


class MongoClient(Client):
    """Singleton wrapping the motor async Mongo client/database handle.

    Motor's client already owns a connection pool meant to be shared across the app's lifetime,
    matching the same singleton-Client rationale as PgClient/RedisClient/ClickHouseClient.
    """

    def __init__(self) -> None:
        self._client: Optional[AsyncIOMotorClient] = None
        self.database: Optional[AsyncIOMotorDatabase] = None

    async def connect(self) -> None:
        settings = Settings()
        # Without an explicit bound, pymongo's server-selection default is 30s -- *per
        # operation*, not per connection attempt -- so a down/unreachable Mongo turns every
        # caller's first real command (find_one/update_one/...) into a ~30s stall instead of
        # a fast failure, and this compounds: a test file with N such operations (e.g. one per
        # test, plus one for that test's own cleanup) stalls roughly N times as long, not once.
        # Measured empirically against tests/unit/services/account/test_session_repository.py
        # (4 tests, 2 blocking ops each -- the first real call plus that test's `finally`-block
        # cleanup -- 8 ops total) with Mongo down: serverSelectionTimeoutMS=5000 still took
        # ~42s for the whole file (8 ops x ~5s), nowhere near "fails fast". 1000ms brings the
        # same file's worst case down to ~8s while remaining generous for a genuinely healthy
        # local/dev Mongo, which resolves server selection in low tens of milliseconds once up
        # (confirmed: the full `tests/unit` suite still passes in ~1s with Mongo healthy).
        self._client = AsyncIOMotorClient(settings.mongo_url, serverSelectionTimeoutMS=1000)
        self.database = self._client[settings.MONGO_DB]

    async def disconnect(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None
        self.database = None


mongo_client = DI.resolve(MongoClient)
