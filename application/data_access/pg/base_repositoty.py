from typing import Any

from sqlalchemy.engine import Result
from sqlalchemy.sql.base import Executable

from application.data_access.pg.access import PgClient
from application.di.types import NotSingletonClient


class BaseRepository(NotSingletonClient):
    """Base for every PostgreSQL repository.

    Takes the singleton `PgClient` (not a per-request `AsyncSession`) and opens a session per
    `execute()` call via `PgClient.session()`. `NotSingletonClient` so `DI.resolve`'s
    constructor-graph walk can build a fresh repository per resolution while still recognising
    `pg_client: PgClient` as a resolvable dependency (see `application/di/core.py:_inspect`,
    which only resolves params whose type hint is a `NotSingletonClient` subtype).

    This module imports `PgClient` directly from `application.data_access.pg.access` (a real,
    non-`TYPE_CHECKING` import): `DI.resolve` calls `get_type_hints(cls.__init__)` on every
    subclass (`AdminRepository`, `UsersRepository`, `AccountRepository`, ...) at *resolve* time,
    which needs `PgClient` to actually be present in this module's globals, not just importable
    for a type checker. `access.py` avoids importing back from here (see its own docstring) so
    this stays a one-directional dependency instead of a circular import.
    """

    def __init__(self, pg_client: PgClient) -> None:
        self._pg_client = pg_client

    async def execute(self, query: Executable, autocommit: bool = True) -> Result[Any]:
        async with self._pg_client.session() as session:
            result = await session.execute(query)
            if autocommit:
                await session.commit()
            return result
