from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.clients.brokers.kafka.producer import KafkaProducer
from application.services.broker.app import app
from tests.unit.di_app import serve


@pytest.fixture()
def kafka_producer() -> Any:
    return DI.mock(KafkaProducer)


@pytest.fixture()
def client(kafka_producer: Any) -> Iterator[TestClient]:
    with TestClient(serve(app)) as client:
        yield client


def test_kafka_send_message_invokes_the_di_resolved_kafka_producer(client: TestClient, kafka_producer: Any) -> None:
    response = client.post(
        "/kafka/send-message",
        params={"topic": "register-events"},
        json={"user_id": "123"},
    )

    assert response.status_code == 201
    assert response.json() == {"message": "Message has been sent"}
    kafka_producer.send.assert_awaited_once_with("register-events", {"user_id": "123"})


def test_kafka_send_message_route_requires_no_di_depends_in_its_visible_signature() -> None:
    """nuke-di fills `kafka_producer`: FastAPI sees only `topic` and the body."""
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/kafka/send-message"]["post"]
    param_names = {p["name"] for p in operation.get("parameters", [])}

    assert param_names == {"topic"}
    assert "requestBody" in operation
