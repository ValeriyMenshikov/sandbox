import asyncio
import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from application.clients.db.pg.dm.orm_models import Token, User
from application.data_access.pg.access import PgClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 10
RETRY_DELAY_SECONDS = 3.0


async def _wait_for_postgres(client: PgClient) -> None:
    """Same rationale as migrations/ch/01_create_tables.py's _wait_for_clickhouse: the
    healthcheck and this script both race the same readiness window."""
    last_error: Optional[Exception] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with client.session() as session:
                await session.execute(text("SELECT 1"))
            return
        except OperationalError as exc:
            last_error = exc
            logger.warning("Postgres not ready yet (attempt %s/%s): %s", attempt, MAX_ATTEMPTS, exc)
            await asyncio.sleep(RETRY_DELAY_SECONDS)
    raise RuntimeError(f"Postgres did not become ready after {MAX_ATTEMPTS} attempts") from last_error


async def main() -> None:
    client = PgClient()
    await client.connect()
    try:
        await _wait_for_postgres(client)
        assert client.engine is not None
        async with client.engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: User.metadata.create_all(
                    sync_conn, tables=[User.__table__, Token.__table__], checkfirst=True
                )
            )
        logger.info("Users and Tokens tables ready.")
    finally:
        await client.disconnect()


asyncio.run(main())
