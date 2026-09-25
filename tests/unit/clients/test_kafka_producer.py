"""KafkaProducer: connect() starts a single AIOKafkaProducer, disconnect() stops it.

Unlike Postgres/Redis/ClickHouse, `AIOKafkaProducer.start()` performs real broker I/O
(it fetches cluster metadata), so these tests patch `AIOKafkaProducer` itself rather
than requiring a live Kafka broker.
"""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from application.clients.brokers.kafka.producer import KafkaProducer
from application.di.core import Dependencies


def test_kafka_producer_connect_starts_and_disconnect_stops_the_underlying_producer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_producer = AsyncMock()
    monkeypatch.setattr(
        "application.clients.brokers.kafka.producer.AIOKafkaProducer",
        lambda **_kwargs: fake_producer,
    )

    client = KafkaProducer()
    assert client.producer is None

    async def _run() -> None:
        await client.connect()
        assert client.producer is fake_producer
        fake_producer.start.assert_awaited_once()

        await client.disconnect()
        assert client.producer is None
        fake_producer.stop.assert_awaited_once()

    asyncio.run(_run())


def test_kafka_producer_send_before_connect_raises() -> None:
    client = KafkaProducer()

    async def _run() -> None:
        with pytest.raises(RuntimeError):
            await client.send(topic="register-events", message={"a": 1})

    asyncio.run(_run())


def test_kafka_producer_send_uses_the_connected_producer(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_producer = AsyncMock()
    monkeypatch.setattr(
        "application.clients.brokers.kafka.producer.AIOKafkaProducer",
        lambda **_kwargs: fake_producer,
    )

    client = KafkaProducer()

    async def _run() -> None:
        await client.connect()
        await client.send(topic="register-events", message={"user": "id"})

    asyncio.run(_run())

    fake_producer.send.assert_awaited_once_with("register-events", json.dumps({"user": "id"}).encode())


def test_kafka_producer_is_di_mockable_for_service_level_tests() -> None:
    """Prove `KafkaProducer` can be swapped for a mock via `Dependencies.mock`.

    That is the pattern service-level tests (P1-2b) will need for routes that depend
    on it. Uses a fresh `Dependencies()` instance (not the global `DI`) so this is
    independent of whatever else has resolved against the real `DI` singleton
    elsewhere in the process.
    """
    deps = Dependencies()
    mock_instance = AsyncMock(spec=KafkaProducer)

    returned = deps.mock(KafkaProducer, mock_instance)
    assert returned is mock_instance

    def entrypoint(kafka_producer: KafkaProducer) -> KafkaProducer:
        return kafka_producer

    result = deps.inject(entrypoint)()
    assert result is mock_instance
