"""application.main.lifespan drives every DI-managed client through connect()/disconnect().

This includes the Kafka producer that used to leak. Before this task, nothing ever
called `KafkaProducer.connect()`, and the one line that tried to close it on shutdown
(`await kafka_producer.disconnect()` in the old main.py:44) referenced a variable that
did not exist in that scope -- it was dead, commented-out code. This test proves the
fix: entering the lifespan connects the
producer (and Postgres/Redis/ClickHouse/SMTP alongside it), and exiting disconnects
all of them.

The real `application.main` module is exercised directly (`main_module.lifespan`), but
`DI` is swapped for a fresh `Dependencies()` instance for the duration of the test, and
the two Kafka consumer factories plus the gRPC server context manager are replaced with
no-op fakes. Those three pieces are pre-existing, unrelated machinery this task does
not touch (real broker/gRPC I/O, `NotSingletonClient`-agnostic composition of
`RegisterService`) -- exercising them for real is out of scope and would require a
live Kafka broker and gRPC upstream. What is under test here is exactly the DI wiring
this task adds: `await DI.connect()` before the consumer tasks start, `await
DI.disconnect()` after they are cancelled.
"""

import asyncio
import contextlib
from typing import AsyncGenerator
from unittest.mock import AsyncMock

import pytest

import application.main as main_module
from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.smtp.client import MailClient
from application.data_access.ch.access import ClickHouseClient
from application.data_access.pg.access import PgClient
from application.data_access.redis.access import RedisClient
from application.di.core import Dependencies


class _FakeConsumer:
    """Stands in for KafkaRegisterConsumer/KafkaRetryRegisterConsumer.

    Its `*_consume` coroutines block until cancelled, mirroring the real consumers'
    `async for message in self.consumer` loop without needing a live broker.
    """

    def __init__(self) -> None:
        self.close_connection = AsyncMock()

    async def registration_consume(self) -> None:
        await asyncio.Event().wait()

    async def retry_registration_consume(self) -> None:
        await asyncio.Event().wait()


@contextlib.asynccontextmanager
async def _fake_grpc_server(_app: object, _interceptors: list) -> AsyncGenerator[None, None]:
    yield


def test_lifespan_connects_and_disconnects_every_di_client(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh_deps = Dependencies()
    pg_client = fresh_deps.resolve(PgClient)
    redis_client = fresh_deps.resolve(RedisClient)
    ch_client = fresh_deps.resolve(ClickHouseClient)
    kafka_producer = fresh_deps.resolve(KafkaProducer)
    fresh_deps.resolve(MailClient)

    fake_aiokafka_producer = AsyncMock()
    monkeypatch.setattr(
        "application.clients.brokers.kafka.producer.AIOKafkaProducer",
        lambda **_kwargs: fake_aiokafka_producer,
    )

    monkeypatch.setattr(main_module, "DI", fresh_deps)
    monkeypatch.setattr(main_module, "get_kafka_register_consumer", AsyncMock(return_value=_FakeConsumer()))
    monkeypatch.setattr(main_module, "get_kafka_retry_register_consumer", AsyncMock(return_value=_FakeConsumer()))
    monkeypatch.setattr(main_module, "grpc_server", _fake_grpc_server)

    assert pg_client.engine is None
    assert redis_client.client is None
    assert ch_client.client is None
    assert kafka_producer.producer is None

    async def _run() -> None:
        async with main_module.lifespan(None):  # type: ignore[arg-type]
            assert fresh_deps.connected is True
            assert pg_client.engine is not None
            assert redis_client.client is not None
            assert ch_client.client is not None
            assert kafka_producer.producer is fake_aiokafka_producer
            fake_aiokafka_producer.start.assert_awaited_once()

    asyncio.run(_run())

    assert fresh_deps.connected is False
    assert pg_client.engine is None
    assert redis_client.client is None
    assert ch_client.client is None
    assert kafka_producer.producer is None
    fake_aiokafka_producer.stop.assert_awaited_once()
