from typing import Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.services.account.dm_app import dm_router
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    UnauthenticatedError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import UserEnvelope
from application.services.account.service import AccountService
from application.services.dm.users import to_user
from tests.unit.di_app import serve
from tests.unit.orm_users import orm_user


@pytest.fixture
def fake_account() -> Iterator[tuple[TestClient, AsyncMock]]:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    with TestClient(serve(dm_router)) as client:
        yield client, fake_service


def test_register_success_returns_201_with_location_header_and_empty_body(
    fake_account: tuple[TestClient, AsyncMock],
) -> None:
    client, service = fake_account
    service.register.return_value = None

    response = client.post(
        "/v1/account",
        json={"login": "alice", "email": "alice@example.invalid", "password": "longenough"},
    )

    assert response.status_code == 201
    assert "Location" in response.headers
    assert response.content in (b"", b"null")


def test_register_validation_failure_returns_400_validation_problem_details(
    fake_account: tuple[TestClient, AsyncMock],
) -> None:
    client, service = fake_account
    service.register.side_effect = ValidationFailedError({"Login": ["Taken"]})

    response = client.post("/v1/account", json={"login": "taken", "email": "a@b.invalid", "password": "longenough"})

    assert response.status_code == 400
    body = response.json()
    assert body["title"] == "Validation failed"
    assert body["errors"] == {"Login": ["Taken"]}


def test_activate_invalid_token_returns_410(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/v1/account/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 410
    assert "Activation token is invalid" in response.json()["title"]


def test_login_wrong_password_returns_400_keyed_under_login_field(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.login.side_effect = WrongCredentialsError(
        field="login",
        message="The password is incorrect. Did you forget to switch the keyboard?",
    )

    response = client.post("/v1/account/login", json={"login": "alice", "password": "wrong", "remember_me": False})

    assert response.status_code == 400
    assert response.json()["errors"] == {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}


def test_login_inactive_user_returns_403(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "x", "remember_me": False})

    assert response.status_code == 403


def test_login_success_sets_x_dm_auth_token_header(fake_account: tuple[TestClient, AsyncMock]) -> None:
    # camelCase on the wire both ways: `rememberMe` in, `smallPictureUrl`-style keys out
    client, service = fake_account
    envelope = UserEnvelope(resource=to_user(orm_user(Login="alice")))
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "correct", "rememberMe": True})

    assert response.status_code == 200
    assert response.headers["X-Dm-Auth-Token"] == "the-real-token"
    assert response.json()["resource"]["login"] == "alice"


def test_logout_without_valid_session_returns_401(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.logout.side_effect = UnauthenticatedError()

    response = client.delete("/v1/account/login", headers={"X-Dm-Auth-Token": "garbage"})

    assert response.status_code == 401


def test_logout_success_returns_204(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.logout.return_value = None

    response = client.delete("/v1/account/login", headers={"X-Dm-Auth-Token": "valid"})

    assert response.status_code == 204
