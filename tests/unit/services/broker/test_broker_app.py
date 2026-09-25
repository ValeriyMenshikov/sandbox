"""`broker/app.py`: `kafka_send_message` off `Depends`, onto `fastapi_inject`/`DI.inject`.

`KafkaProducer` is already a singleton `Client` (P1-2); this route just stopped extracting it
via `Depends(get_kafka_producer)` and now gets it from `fastapi_inject` at import time. Since
`KafkaProducer` is a singleton, the module-level `kafka_producer` variable
(`application.clients.brokers.kafka.producer.kafka_producer`) *is* the exact object baked into
the route handler's partial -- monkeypatching its `send` method controls what the real,
already-mounted `broker_app` calls, without connecting to a live Kafka broker.
"""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from application.clients.brokers.kafka.producer import kafka_producer
from application.services.broker.app import app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def test_kafka_send_message_invokes_the_di_resolved_kafka_producer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_send = AsyncMock()
    monkeypatch.setattr(kafka_producer, "send", fake_send)

    response = client.post(
        "/kafka/send-message",
        params={"topic": "register-events"},
        json={"user_id": "123"},
    )

    assert response.status_code == 201
    assert response.json() == {"message": "Message has been sent"}
    fake_send.assert_awaited_once_with("register-events", {"user_id": "123"})


def test_kafka_send_message_route_requires_no_di_depends_in_its_visible_signature() -> None:
    """The `kafka_producer` param is gone from what FastAPI sees.

    `fastapi_inject` resolved it at import time; only `topic` (query) and `message` (body)
    remain for FastAPI to fill in per request, matching the constraint's `Depends` exception
    (headers/query only).
    """
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/kafka/send-message"]["post"]
    param_names = {p["name"] for p in operation.get("parameters", [])}

    assert param_names == {"topic"}
    assert "requestBody" in operation
