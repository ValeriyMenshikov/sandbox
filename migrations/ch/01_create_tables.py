import asyncio
import logging
from typing import Optional

from aiochclient.exceptions import ChClientError
from httpx import AsyncClient, HTTPError, Limits

from application.data_access.ch.access import ChClient
from application.settings import Settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 10
RETRY_DELAY_SECONDS = 3.0


async def _wait_for_clickhouse(client: ChClient) -> None:
    """The healthcheck pings before ClickHouse accepts queries, so retry."""
    last_error: Optional[Exception] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            await client.execute("SELECT 1")
            return
        except (HTTPError, ChClientError, OSError) as exc:
            last_error = exc
            logger.warning("ClickHouse not ready yet (attempt %s/%s): %s", attempt, MAX_ATTEMPTS, exc)
            await asyncio.sleep(RETRY_DELAY_SECONDS)
    raise RuntimeError(f"ClickHouse did not become ready after {MAX_ATTEMPTS} attempts") from last_error


async def main() -> None:
    settings = Settings()
    async with ChClient(
        AsyncClient(limits=Limits(max_keepalive_connections=10)),
        url=settings.ch_url,
        user=settings.CH_USER,
        password=settings.CH_PASSWORD,
        database="default",
    ) as client:
        await _wait_for_clickhouse(client)

        create_db_query = f"CREATE DATABASE IF NOT EXISTS {settings.CH_DB}"
        await client.execute(create_db_query)

        create_table_query = f"""
        CREATE TABLE IF NOT EXISTS {settings.CH_DB}.user_registration_events (
            id UUID,
            request_data Nullable(String),
            status_code UInt16,
            error_message Nullable(String),
            event_time DateTime
        ) ENGINE = MergeTree()
        ORDER BY event_time;
        """

        await client.execute(create_table_query)

        response = await client.fetch(query=f"SELECT * FROM {settings.CH_DB}.user_registration_events")
        for i in response:
            print(i["id"], i["request_data"], i["status_code"], i["error_message"], i["event_time"])


asyncio.run(main())
