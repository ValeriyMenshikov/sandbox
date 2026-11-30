from typing import Any

from nuke_di import Client
from sqlalchemy.engine import Result
from sqlalchemy.sql.base import Executable

from application.data_access.pg.access import PgClient


class BaseRepository(Client):
    def __init__(self, pg_client: PgClient) -> None:
        self._pg_client = pg_client

    async def execute(self, query: Executable, autocommit: bool = True) -> Result[Any]:
        async with self._pg_client.session() as session:
            result = await session.execute(query)
            if autocommit:
                await session.commit()
            return result
