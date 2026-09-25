import json
from typing import Optional

from aiokafka import AIOKafkaProducer

from application.di import DI
from application.di.types import Client
from application.logger import LOGGER
from application.settings import Settings


class KafkaProducer(Client):
    """Singleton wrapping a single AIOKafkaProducer connection to the broker.

    A Kafka producer owns a client-side connection/buffer that is meant to be
    started once and reused, so this is a singleton `Client`: `connect()`
    starts the producer, `disconnect()` stops it.

    Previously `send()` worked around the fact that nothing ever called
    `connect()`/`disconnect()` for real by creating and tearing down a brand
    new `AIOKafkaProducer` on every single call (see the removed "TODO
    костыль" comment) -- and even then the last producer it created was never
    stopped (main.py:44's commented-out `kafka_producer.disconnect()`,
    referencing a variable that didn't even exist). Now that `DI.connect()`
    /`DI.disconnect()` actually drive this client's lifecycle from
    `main.py`'s lifespan, `send()` just uses the already-connected producer.
    """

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


kafka_producer = DI.resolve(KafkaProducer)
