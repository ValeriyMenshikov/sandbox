import sys
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    UnauthenticatedError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService


def _client_with_fake_service() -> tuple[TestClient, AsyncMock]:
    # `@fastapi_inject` (application/dependency/fastapi_di.py) resolves `AccountService` via
    # `DI.inject` at DECORATION time -- i.e. once, whenever `dm_app`'s module body first runs --
    # and bakes the resolved instance into each route handler's `functools.partial`. Python only
    # executes a module's body on its FIRST import; every later `from ... import dm_router` in
    # this file would just hand back the same already-decorated router from `sys.modules`,
    # permanently wired to whichever fake service was live during the very first test. Popping
    # `dm_app` from `sys.modules` before each import forces its body (and therefore its
    # `@fastapi_inject` decorators) to re-run against the fresh mock this test just registered,
    # matching the same underlying constraint documented in
    # `tests/unit/services/admin/test_admin_app.py` / `tests/unit/services/users/test_users_app.py`
    # (those work around it by monkeypatching a layer below the DI-resolved service instead;
    # here we re-trigger the DI resolution itself).
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    sys.modules.pop("application.services.account.dm_app", None)
    from fastapi import FastAPI

    from application.services.account.dm_app import dm_router

    app = FastAPI()
    app.include_router(dm_router)
    return TestClient(app), fake_service


def test_register_success_returns_201_with_location_header_and_empty_body() -> None:
    client, service = _client_with_fake_service()
    service.register.return_value = None

    response = client.post(
        "/v1/account",
        json={"login": "alice", "email": "alice@example.invalid", "password": "longenough"},
    )

    assert response.status_code == 201
    assert "Location" in response.headers
    assert response.content in (b"", b"null")


def test_register_validation_failure_returns_400_validation_problem_details() -> None:
    client, service = _client_with_fake_service()
    service.register.side_effect = ValidationFailedError({"login": ["Taken"]})

    response = client.post("/v1/account", json={"login": "taken", "email": "a@b.invalid", "password": "longenough"})

    assert response.status_code == 400
    body = response.json()
    assert body["errors"] == {"login": ["Taken"]}


def test_activate_invalid_token_returns_410() -> None:
    client, service = _client_with_fake_service()
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/v1/account/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 410
    assert "Activation token is invalid" in response.json()["detail"]


def test_login_wrong_password_returns_400_keyed_under_login_field() -> None:
    client, service = _client_with_fake_service()
    service.login.side_effect = WrongCredentialsError(
        field="login",
        message="The password is incorrect. Did you forget to switch the keyboard?",
    )

    response = client.post("/v1/account/login", json={"login": "alice", "password": "wrong", "remember_me": False})

    assert response.status_code == 400
    assert response.json()["errors"] == {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}


def test_login_inactive_user_returns_403() -> None:
    client, service = _client_with_fake_service()
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "x", "remember_me": False})

    assert response.status_code == 403


def test_login_success_sets_x_dm_auth_token_header() -> None:
    # Also proves the camelCase wire contract both ways (Reference Facts' "Wire-casing fact"):
    # the request body below uses `rememberMe` (not `remember_me`) as a real client would send,
    # and the response body is asserted to come back with `userId` (not `user_id`).
    client, service = _client_with_fake_service()
    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/v1/account/login", json={"login": "alice", "password": "correct", "rememberMe": True})

    assert response.status_code == 200
    assert response.headers["X-Dm-Auth-Token"] == "the-real-token"
    assert response.json()["resource"]["userId"] == "u1"


def test_logout_without_valid_session_returns_401() -> None:
    client, service = _client_with_fake_service()
    service.logout.side_effect = UnauthenticatedError()

    response = client.delete("/v1/account/login", headers={"X-Dm-Auth-Token": "garbage"})

    assert response.status_code == 401


def test_logout_success_returns_204() -> None:
    client, service = _client_with_fake_service()
    service.logout.return_value = None

    response = client.delete("/v1/account/login", headers={"X-Dm-Auth-Token": "valid"})

    assert response.status_code == 204
