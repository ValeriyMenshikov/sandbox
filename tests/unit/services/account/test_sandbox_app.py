from typing import Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.services.account.app import app as account_app
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService
from tests.unit.di_app import serve


@pytest.fixture
def fake_service() -> AsyncMock:
    fake = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake)
    return fake


@pytest.fixture
def client(fake_service: AsyncMock) -> Iterator[TestClient]:
    with TestClient(serve(account_app)) as client:
        yield client


def test_sandbox_surface_register_and_login_are_reachable(client: TestClient, fake_service: AsyncMock) -> None:
    fake_service.register.return_value = None
    registration_payload = {"login": "alice", "email": "a@b.invalid", "password": "longenough"}
    register_response = client.post("/", json=registration_payload)
    assert register_response.status_code == 201

    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    fake_service.login.return_value = (envelope, "tok")
    login_response = client.post("/login", json={"login": "alice", "password": "x", "remember_me": False})
    assert login_response.status_code == 200
    assert login_response.headers["X-Dm-Auth-Token"] == "tok"


def test_change_password_route_is_not_shadowed_by_activate_token_route(
    client: TestClient, fake_service: AsyncMock
) -> None:
    # `PUT /{token}` must not swallow `PUT /password`
    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    fake_service.change_password_by_token.return_value = envelope

    response = client.put(
        "/password",
        json={"login": "alice", "token": "sometoken", "newPassword": "verylongpassword"},
    )

    assert response.status_code == 200
    assert response.json()["resource"]["userId"] == "u1"
    fake_service.change_password_by_token.assert_awaited_once()
    fake_service.activate.assert_not_called()


def test_change_email_route_is_not_shadowed_by_activate_token_route(
    client: TestClient, fake_service: AsyncMock
) -> None:
    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="new@e.invalid", activated=True))
    fake_service.change_email.return_value = envelope

    response = client.put(
        "/email",
        json={"login": "alice", "password": "secret", "email": "new@e.invalid"},
    )

    assert response.status_code == 200
    assert response.json()["resource"]["email"] == "new@e.invalid"
    fake_service.change_email.assert_awaited_once_with("alice", "secret", "new@e.invalid")
    fake_service.activate.assert_not_called()


def test_mounted_under_main_app_style_composition_is_reachable_at_plain_account_path(
    fake_service: AsyncMock,
) -> None:
    """Routes are relative to the mount point: no hardcoded "/account" inside the app."""
    with TestClient(serve(account_app, "/account")) as client:
        fake_service.register.return_value = None
        response = client.post("/account", json={"login": "alice", "email": "a@b.invalid", "password": "longenough"})
    assert response.status_code == 201
