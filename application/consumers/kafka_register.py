import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer
from nuke_di import entrypoint

from application.clients.brokers.kafka.consumer import KafkaRegisterConsumer, KafkaRetryRegisterConsumer
from application.services.register.service import RegisterService
from application.settings import Settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _consumer(topic: str, group_id: str) -> AIOKafkaConsumer:
    return AIOKafkaConsumer(
        topic,
        bootstrap_servers=Settings().KAFKA_URL,
        value_deserializer=lambda message: json.loads(message.decode("utf-8")),
        group_id=group_id,
    )


@entrypoint
async def main(register_service: RegisterService) -> None:
    settings = Settings()
    register_consumer = KafkaRegisterConsumer(
        register_service=register_service,
        consumer=_consumer(settings.KAFKA_REGISTER_TOPIC, "register-events-job"),
    )
    retry_consumer = KafkaRetryRegisterConsumer(
        register_service=register_service,
        consumer=_consumer(settings.KAFKA_REGISTER_TOPIC_ERROR, "register-events-error-job"),
    )

    register = asyncio.create_task(register_consumer.registration_consume())
    retry = asyncio.create_task(retry_consumer.retry_registration_consume())
    try:
        await asyncio.gather(register, retry)
    finally:
        register.cancel()
        retry.cancel()
        await register_consumer.close_connection()
        await retry_consumer.close_connection()
