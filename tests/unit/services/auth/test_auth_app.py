from typing import Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.services.account.exceptions import ForbiddenError, UnauthenticatedError, WrongCredentialsError
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService
from application.services.auth.app import app
from tests.unit.di_app import serve


@pytest.fixture
def fake_account() -> Iterator[tuple[TestClient, AsyncMock]]:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    with TestClient(serve(app)) as client:
        yield client, fake_service


def test_auth_success_returns_token_in_response_body_not_header(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/auth/auth", json={"login": "alice", "password": "correct", "rememberMe": True})

    assert response.status_code == 200
    # Frozen contract: the token is in the body, not in X-Dm-Auth-Token
    assert "x-dm-auth-token" not in {k.lower() for k in response.headers}
    assert response.json()["metadata"]["token"] == "the-real-token"
    assert response.json()["resource"]["userId"] == "u1"


def test_auth_wrong_credentials_returns_400_keyed_under_field(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.login.side_effect = WrongCredentialsError(
        field="login",
        message="The password is incorrect. Did you forget to switch the keyboard?",
    )

    response = client.post("/auth/auth", json={"login": "alice", "password": "wrong", "rememberMe": False})

    assert response.status_code == 400
    assert response.json()["detail"] == {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}


def test_auth_forbidden_returns_403(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/auth/auth", json={"login": "alice", "password": "x", "rememberMe": False})

    assert response.status_code == 403
    assert response.json()["detail"] == "User is inactive. Address the technical support for more details"


def test_logout_success_returns_204(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.logout.return_value = None

    # Frozen contract: the header is named `token`
    response = client.delete("/auth/logout", headers={"token": "valid"})

    assert response.status_code == 204
    service.logout.assert_awaited_once_with("valid")


def test_logout_unauthenticated_returns_401(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.logout.side_effect = UnauthenticatedError()

    response = client.delete("/auth/logout", headers={"token": "garbage"})

    assert response.status_code == 401


def test_logout_all_success_returns_204(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.logout_all.return_value = None

    response = client.delete("/auth/logout/all", headers={"token": "valid"})

    assert response.status_code == 204
    service.logout_all.assert_awaited_once_with("valid")


def test_logout_all_unauthenticated_returns_401(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.logout_all.side_effect = UnauthenticatedError()

    response = client.delete("/auth/logout/all", headers={"token": "garbage"})

    assert response.status_code == 401
