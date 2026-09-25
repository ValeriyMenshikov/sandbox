"""RegisterAnalytics.set_event: quote-bearing input must not break out of the SQL literal.

`request_data`/`error_message` are attacker-influenced (raw request payload / exception
text). A prior revision of this method interpolated them directly into an f-string SQL
query with zero escaping -- a live SQL injection vector into the ClickHouse analytics
table. The fix routes them through `aiochclient.ChClient.execute`'s own `params=`
substitution instead of string interpolation.

This test locks that fix in: it captures the `query`/`params` passed to a mocked
`ch_client.execute`, then re-renders them exactly the way the real `aiochclient` library
does internally (`ChClient._prepare_query_params` + `str.format`) to prove a quote- and
backslash-bearing `request_data` comes out correctly escaped rather than breaking the
statement.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock

from aiochclient.client import ChClient

from application.services.register.repository.register_analytics import RegisterAnalytics


def test_set_event_escapes_quotes_and_backslashes_in_request_data() -> None:
    ch_client = MagicMock()
    ch_client.execute = AsyncMock()
    settings = MagicMock()
    settings.CH_DB = "mydb"

    analytics = RegisterAnalytics(ch_client=ch_client, settings=settings)

    hostile_payload = 'it\'s a "test" with a \\ backslash'

    async def _run() -> None:
        await analytics.set_event(
            request_data=hostile_payload,
            status_code=201,
            error_message="none",
        )

    asyncio.run(_run())

    ch_client.execute.assert_awaited_once()
    _, call_kwargs = ch_client.execute.call_args
    query = call_kwargs["query"]
    params = call_kwargs["params"]

    # The query template itself must carry the raw payload nowhere -- only a
    # `{request_data}` placeholder for aiochclient to substitute.
    assert hostile_payload not in query
    assert "{request_data}" in query
    assert params["request_data"] == hostile_payload

    # Render exactly how aiochclient._execute does it internally, and prove the
    # rendered SQL keeps the literal intact instead of letting the payload's quotes
    # terminate it early.
    rendered = query.format(**ChClient._prepare_query_params(params))

    # ClickHouse string literals are single-quoted, so aiochclient escapes `'` and `\`
    # (the characters that could terminate the literal or start a new escape) but
    # leaves `"` alone -- assert exactly that, rather than a made-up escaping scheme.
    assert 'it\\\'s a "test" with a \\\\ backslash' in rendered
    # The statement must still be well-formed: exactly one VALUES(...) tuple, closed.
    assert rendered.count("VALUES (") == 1
    assert rendered.rstrip().endswith(");")
