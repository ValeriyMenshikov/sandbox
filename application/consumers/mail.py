import logging
from email.message import EmailMessage

import aiosmtplib
from nuke_di import entrypoint

from application.clients.brokers.rabbit.consumer import consume_mail_queue
from application.clients.brokers.rabbit.producer import RabbitClient
from application.settings import Settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _send(body: dict) -> None:
    settings = Settings()
    message = EmailMessage()
    message["From"] = settings.MAIL_FROM
    message["To"] = body["address"]
    message["Subject"] = body["subject"]
    message.set_content(body["body"], subtype="html")

    await aiosmtplib.send(
        message,
        hostname=settings.SMTP_HOST,
        port=settings.SMTP_PORT,
    )
    logger.info("Sent mail to %s: %s", body["address"], body["subject"])


@entrypoint
async def main(rabbit_client: RabbitClient) -> None:
    await consume_mail_queue(rabbit_client, _send)
