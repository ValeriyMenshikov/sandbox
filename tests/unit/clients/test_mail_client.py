import asyncio

from application.clients.smtp.client import MailClient


def test_mail_client_connect_and_disconnect_are_safe_noops() -> None:
    client = MailClient()
    assert client.settings is not None

    async def _run() -> None:
        await client.connect()
        await client.disconnect()

    asyncio.run(_run())
