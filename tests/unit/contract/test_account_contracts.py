import uuid
from typing import Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.services.account.dm_app import dm_router
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import UserEnvelope
from application.services.account.service import AccountService
from application.services.dm.users import to_user
from tests.contract.helper import assert_matches_fixture
from tests.unit.di_app import serve
from tests.unit.orm_users import orm_user

FIXTURE_DIR = "tests/contract/fixtures"
FIXED_USER_ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def fake_account() -> Iterator[tuple[TestClient, AsyncMock]]:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    with TestClient(serve(dm_router)) as client:
        yield client, fake_service


def test_register_success_is_201_with_empty_body_and_location_header(
    fake_account: tuple[TestClient, AsyncMock],
) -> None:
    # An empty body has no JSON to compare with a fixture
    client, service = fake_account
    service.register.return_value = None

    response = client.post("/v1/account", json={"login": "alice", "email": "a@b.invalid", "password": "longenough"})

    assert response.status_code == 201
    assert response.content == b""
    assert "Location" in response.headers


def test_register_login_taken_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.register.side_effect = ValidationFailedError({"Login": ["Taken"]})

    response = client.post("/v1/account", json={"login": "taken", "email": "a@b.invalid", "password": "longenough"})

    assert_matches_fixture(
        response, "account/register_login_taken.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_register_email_taken_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.register.side_effect = ValidationFailedError({"Email": ["Taken"]})

    response = client.post("/v1/account", json={"login": "alice", "email": "taken@b.invalid", "password": "longenough"})

    assert_matches_fixture(
        response, "account/register_email_taken.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_register_login_short_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.register.side_effect = ValidationFailedError({"Login": ["Short"]})

    response = client.post("/v1/account", json={"login": "a", "email": "a@b.invalid", "password": "longenough"})

    assert_matches_fixture(
        response, "account/register_login_short.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_register_password_short_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.register.side_effect = ValidationFailedError({"Password": ["Short"]})

    response = client.post("/v1/account", json={"login": "alice", "email": "a@b.invalid", "password": "short"})

    assert_matches_fixture(
        response, "account/register_password_short.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_activate_success_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.activate.return_value = UserEnvelope(resource=to_user(orm_user(Login="alice")))

    response = client.put(f"/v1/account/{uuid.uuid4()}")

    assert_matches_fixture(
        response, "account/activate_success.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_activate_invalid_token_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/v1/account/00000000-0000-0000-0000-000000000000")

    assert_matches_fixture(
        response, "account/activate_invalid_token.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_login_success_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    envelope = UserEnvelope(resource=to_user(orm_user(Login="alice")))
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "correct", "rememberMe": False})

    assert_matches_fixture(
        response, "account/login_success.json", fixture_dir=FIXTURE_DIR, header_keys=["x-dm-auth-token"]
    )


def test_login_wrong_login_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.login.side_effect = WrongCredentialsError(
        field="login", message="There are no users found with this login. Maybe there was a typo?"
    )

    response = client.post("/v1/account/login", json={"login": "nouser", "password": "x", "rememberMe": False})

    assert_matches_fixture(
        response, "account/login_wrong_login.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_login_wrong_password_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.login.side_effect = WrongCredentialsError(
        field="login", message="The password is incorrect. Did you forget to switch the keyboard?"
    )

    response = client.post("/v1/account/login", json={"login": "alice", "password": "wrong", "rememberMe": False})

    assert_matches_fixture(
        response, "account/login_wrong_password.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_login_inactive_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "x", "rememberMe": False})

    assert_matches_fixture(
        response, "account/login_inactive.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )


def test_change_password_bad_token_matches_fixture(fake_account: tuple[TestClient, AsyncMock]) -> None:
    client, service = fake_account
    service.change_password_by_token.side_effect = ValidationFailedError({"Token": ["Invalid"]})

    response = client.put(
        "/v1/account/password",
        json={"login": "x", "token": str(uuid.uuid4()), "newPassword": "newlongpass"},
    )

    assert_matches_fixture(
        response, "account/change_password_bad_token.json", fixture_dir=FIXTURE_DIR, normalize_paths=["traceId"]
    )
