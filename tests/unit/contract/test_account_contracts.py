import sys
import uuid
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService
from tests.contract.helper import assert_matches_fixture

FIXTURE_DIR = "tests/contract/fixtures"
FIXED_USER_ID = "11111111-1111-1111-1111-111111111111"


def _client() -> tuple[TestClient, AsyncMock]:
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    # `@fastapi_inject` resolves `AccountService` eagerly at import/decoration time (see
    # application/dependency/fastapi_di.py's module docstring) -- without forcing a fresh import
    # here, every test after the first in this file would silently reuse the FIRST test's
    # already-decorated, already-mock-bound handlers instead of this test's own fake_service.
    # Same fix as tests/unit/services/account/test_dm_app.py (Task 12).
    sys.modules.pop("application.services.account.dm_app", None)
    from application.services.account.dm_app import dm_router

    app = FastAPI()
    app.include_router(dm_router)
    return TestClient(app), fake_service


def test_register_success_is_201_with_empty_body_and_location_header() -> None:
    # Not a fixture: a genuinely empty 201 body has no JSON for assert_matches_fixture to diff
    # (calling .json() on it raises) -- proven directly instead.
    client, service = _client()
    service.register.return_value = None

    response = client.post("/v1/account", json={"login": "alice", "email": "a@b.invalid", "password": "longenough"})

    assert response.status_code == 201
    assert response.content == b""
    assert "Location" in response.headers


def test_register_login_taken_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"login": ["Taken"]})

    response = client.post("/v1/account", json={"login": "taken", "email": "a@b.invalid", "password": "longenough"})

    assert_matches_fixture(response, "account/register_login_taken.json", fixture_dir=FIXTURE_DIR)


def test_register_email_taken_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"email": ["Taken"]})

    response = client.post("/v1/account", json={"login": "alice", "email": "taken@b.invalid", "password": "longenough"})

    assert_matches_fixture(response, "account/register_email_taken.json", fixture_dir=FIXTURE_DIR)


def test_register_login_short_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"login": ["Short"]})

    response = client.post("/v1/account", json={"login": "a", "email": "a@b.invalid", "password": "longenough"})

    assert_matches_fixture(response, "account/register_login_short.json", fixture_dir=FIXTURE_DIR)


def test_register_password_short_matches_fixture() -> None:
    client, service = _client()
    service.register.side_effect = ValidationFailedError({"password": ["Short"]})

    response = client.post("/v1/account", json={"login": "alice", "email": "a@b.invalid", "password": "short"})

    assert_matches_fixture(response, "account/register_password_short.json", fixture_dir=FIXTURE_DIR)


def test_activate_success_matches_fixture() -> None:
    client, service = _client()
    service.activate.return_value = UserEnvelope(
        resource=User(user_id=FIXED_USER_ID, login="alice", email="alice@example.invalid", activated=True)
    )

    response = client.put(f"/v1/account/{uuid.uuid4()}")

    assert_matches_fixture(response, "account/activate_success.json", fixture_dir=FIXTURE_DIR)


def test_activate_invalid_token_matches_fixture() -> None:
    client, service = _client()
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/v1/account/00000000-0000-0000-0000-000000000000")

    assert_matches_fixture(response, "account/activate_invalid_token.json", fixture_dir=FIXTURE_DIR)


def test_login_success_matches_fixture() -> None:
    client, service = _client()
    envelope = UserEnvelope(
        resource=User(user_id=FIXED_USER_ID, login="alice", email="alice@example.invalid", activated=True)
    )
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "correct", "rememberMe": False})

    assert_matches_fixture(
        response, "account/login_success.json", fixture_dir=FIXTURE_DIR, header_keys=["x-dm-auth-token"]
    )


def test_login_wrong_login_matches_fixture() -> None:
    client, service = _client()
    service.login.side_effect = WrongCredentialsError(
        field="login", message="There are no users found with this login. Maybe there was a typo?"
    )

    response = client.post("/v1/account/login", json={"login": "nouser", "password": "x", "rememberMe": False})

    assert_matches_fixture(response, "account/login_wrong_login.json", fixture_dir=FIXTURE_DIR)


def test_login_wrong_password_matches_fixture() -> None:
    client, service = _client()
    service.login.side_effect = WrongCredentialsError(
        field="login", message="The password is incorrect. Did you forget to switch the keyboard?"
    )

    response = client.post("/v1/account/login", json={"login": "alice", "password": "wrong", "rememberMe": False})

    assert_matches_fixture(response, "account/login_wrong_password.json", fixture_dir=FIXTURE_DIR)


def test_login_inactive_matches_fixture() -> None:
    client, service = _client()
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "x", "rememberMe": False})

    assert_matches_fixture(response, "account/login_inactive.json", fixture_dir=FIXTURE_DIR)


def test_change_password_bad_token_matches_fixture() -> None:
    client, service = _client()
    service.change_password_by_token.side_effect = ValidationFailedError({"token": ["Invalid"]})

    response = client.put(
        "/v1/account/password",
        json={"login": "x", "token": str(uuid.uuid4()), "newPassword": "newlongpass"},
    )

    assert_matches_fixture(response, "account/change_password_bad_token.json", fixture_dir=FIXTURE_DIR)
