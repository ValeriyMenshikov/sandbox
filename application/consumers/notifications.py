import logging

from nuke_di import entrypoint

from application.clients.brokers.rabbit.consumer import consume
from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.brokers.rabbit.topology import NOTIFICATIONS
from application.services.notifications.processor import NotificationProcessor

logging.basicConfig(level=logging.INFO)


@entrypoint
async def main(rabbit_client: RabbitClient, processor: NotificationProcessor) -> None:
    await consume(rabbit_client, NOTIFICATIONS, processor.process)
