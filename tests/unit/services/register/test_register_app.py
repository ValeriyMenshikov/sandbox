from typing import Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.clients.brokers.kafka.producer import KafkaProducer
from application.services.account.exceptions import ActivationTokenInvalidError
from application.services.account.schema import UserEnvelope
from application.services.account.service import AccountService
from application.services.dm.users import to_user
from application.services.register.app import app
from application.services.register.service import RegisterService
from tests.unit.di_app import serve
from tests.unit.orm_users import orm_user


@pytest.fixture
def fake_account() -> Iterator[tuple[TestClient, AsyncMock]]:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    # Taken by the app's other routes; mocked so the startup connects no Kafka/ClickHouse
    DI.mock(RegisterService)
    DI.mock(KafkaProducer)
    with TestClient(serve(app)) as client:
        yield client, fake_service


def test_activate_success_returns_native_user_envelope(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    envelope = UserEnvelope(resource=to_user(orm_user(Login="alice")))
    service.activate.return_value = envelope

    response = client.put("/user/activate", params={"token": "00000000-0000-0000-0000-000000000000"})

    assert response.status_code == 200
    assert response.json()["resource"]["login"] == "alice"


def test_activate_invalid_token_returns_410(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/user/activate", params={"token": "garbage"})

    assert response.status_code == 410
    assert "Activation token is invalid" in response.json()["detail"]
