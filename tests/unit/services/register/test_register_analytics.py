"""The values go through aiochclient's `params=` escaping, not into the SQL text."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

from aiochclient.client import ChClient

from application.services.register.repository.register_analytics import RegisterAnalytics


def test_set_event_escapes_quotes_and_backslashes_in_request_data() -> None:
    ch_client = MagicMock()
    ch_client.connection.execute = AsyncMock()

    analytics = RegisterAnalytics(ch_client=ch_client)
    analytics.settings = MagicMock(CH_DB="mydb")

    hostile_payload = 'it\'s a "test" with a \\ backslash'

    async def _run() -> None:
        await analytics.set_event(
            request_data=hostile_payload,
            status_code=201,
            error_message="none",
        )

    asyncio.run(_run())

    ch_client.connection.execute.assert_awaited_once()
    _, call_kwargs = ch_client.connection.execute.call_args
    query = call_kwargs["query"]
    params = call_kwargs["params"]

    assert hostile_payload not in query
    assert "{request_data}" in query
    assert params["request_data"] == hostile_payload

    # Rendered as aiochclient does it internally
    rendered = query.format(**ChClient._prepare_query_params(params))

    # aiochclient escapes the quote and the backslash and leaves the double quote as is
    assert 'it\\\'s a "test" with a \\\\ backslash' in rendered
    assert rendered.count("VALUES (") == 1
    assert rendered.rstrip().endswith(");")
