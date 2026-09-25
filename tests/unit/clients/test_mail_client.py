"""MailClient: connect()/disconnect() are the inherited no-ops.

`send_email` already opens and closes its own `smtplib.SMTP` connection per call
(unchanged by this task); there is no persistent connection for connect()/disconnect()
to manage. This proves the class still satisfies the `NotSingletonClient` protocol
(both methods exist and can be safely awaited) without needing a live SMTP server.
"""

import asyncio

from application.clients.smtp.client import MailClient


def test_mail_client_connect_and_disconnect_are_safe_noops() -> None:
    client = MailClient()
    assert client.settings is not None

    async def _run() -> None:
        await client.connect()
        await client.disconnect()

    asyncio.run(_run())
