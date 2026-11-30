"""The root app's startup connects every client its routes take, mounted sub-apps included; shutdown disconnects them.

Kafka and RabbitMQ connect with I/O and are patched; the other clients connect lazily.
"""

import contextlib
from typing import AsyncGenerator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import Dependencies

import application.main as main_module
from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.db.mongo.access import MongoClient
from application.data_access.ch.access import ClickHouseClient
from application.data_access.pg.access import PgClient
from application.data_access.redis.access import RedisClient


@contextlib.asynccontextmanager
async def _fake_grpc_server(_app: object, _interceptors: list) -> AsyncGenerator[None, None]:
    yield


def test_lifespan_connects_and_disconnects_every_route_client(
    monkeypatch: pytest.MonkeyPatch, global_di: Dependencies
) -> None:
    fake_aiokafka_producer = AsyncMock()
    monkeypatch.setattr(
        "application.clients.brokers.kafka.producer.AIOKafkaProducer",
        lambda **_kwargs: fake_aiokafka_producer,
    )
    monkeypatch.setattr("application.clients.brokers.rabbit.producer.aio_pika.connect_robust", AsyncMock())
    monkeypatch.setattr(main_module, "grpc_server", _fake_grpc_server)

    with TestClient(main_module.main_app):
        assert global_di.connected is True
        pg_client = global_di.resolve(PgClient)
        redis_client = global_di.resolve(RedisClient)
        ch_client = global_di.resolve(ClickHouseClient)
        mongo_client = global_di.resolve(MongoClient)
        rabbit_client = global_di.resolve(RabbitClient)
        kafka_producer = global_di.resolve(KafkaProducer)

        assert pg_client.engine is not None
        assert redis_client.client is not None
        assert ch_client.client is not None
        assert mongo_client.database is not None
        assert rabbit_client.channel is not None
        assert kafka_producer.producer is fake_aiokafka_producer
        fake_aiokafka_producer.start.assert_awaited_once()

    assert global_di.connected is False
    assert pg_client.engine is None
    assert redis_client.client is None
    assert ch_client.client is None
    assert mongo_client.database is None
    assert rabbit_client.channel is None
    assert kafka_producer.producer is None
    fake_aiokafka_producer.stop.assert_awaited_once()
