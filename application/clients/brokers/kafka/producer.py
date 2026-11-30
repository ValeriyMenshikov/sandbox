import json
from typing import Optional

from aiokafka import AIOKafkaProducer
from nuke_di import Client

from application.logger import LOGGER
from application.settings import Settings


class KafkaProducer(Client):
    def __init__(self) -> None:
        self._bootstrap_servers = Settings().KAFKA_URL
        self.producer: Optional[AIOKafkaProducer] = None

    async def connect(self) -> None:
        LOGGER.debug("Connecting to Kafka producer")
        self.producer = AIOKafkaProducer(bootstrap_servers=[self._bootstrap_servers])
        await self.producer.start()

    async def disconnect(self) -> None:
        if self.producer is not None:
            LOGGER.debug("Disconnecting from Kafka producer")
            await self.producer.stop()
        self.producer = None

    async def send(self, topic: str, message: dict) -> None:
        if self.producer is None:
            raise RuntimeError("KafkaProducer is not connected; DI.connect() must run before sending messages")

        try:
            await self.producer.send(topic, json.dumps(message).encode())
        except Exception as e:
            LOGGER.error(e)
