import sys
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.exceptions import ForbiddenError, UnauthenticatedError, WrongCredentialsError
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService


def _client_with_fake_service() -> tuple[TestClient, AsyncMock]:
    # Same DI-decoration-time-binding constraint as
    # `tests/unit/services/register/test_app.py` / `tests/unit/services/account/test_dm_app.py`:
    # `sys.modules` must be popped before each import so `@fastapi_inject` re-runs against the
    # fresh mock this test just registered.
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    sys.modules.pop("application.services.auth.app", None)
    from application.services.auth.app import app

    return TestClient(app), fake_service


def test_auth_success_returns_token_in_response_body_not_header() -> None:
    client, service = _client_with_fake_service()
    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    service.login.return_value = (envelope, "the-real-token")

    response = client.post("/auth/auth", json={"login": "alice", "password": "correct", "rememberMe": True})

    assert response.status_code == 200
    # This route's historical, frozen contract puts the token in the BODY, not a header --
    # unlike the dm-surface's `X-Dm-Auth-Token` response header.
    assert "x-dm-auth-token" not in {k.lower() for k in response.headers}
    assert response.json()["metadata"]["token"] == "the-real-token"
    assert response.json()["resource"]["userId"] == "u1"


def test_auth_wrong_credentials_returns_400_keyed_under_field() -> None:
    client, service = _client_with_fake_service()
    service.login.side_effect = WrongCredentialsError(
        field="login",
        message="The password is incorrect. Did you forget to switch the keyboard?",
    )

    response = client.post("/auth/auth", json={"login": "alice", "password": "wrong", "rememberMe": False})

    assert response.status_code == 400
    assert response.json()["detail"] == {"login": ["The password is incorrect. Did you forget to switch the keyboard?"]}


def test_auth_forbidden_returns_403() -> None:
    client, service = _client_with_fake_service()
    service.login.side_effect = ForbiddenError("User is inactive. Address the technical support for more details")

    response = client.post("/auth/auth", json={"login": "alice", "password": "x", "rememberMe": False})

    assert response.status_code == 403
    assert response.json()["detail"] == "User is inactive. Address the technical support for more details"


def test_logout_success_returns_204() -> None:
    client, service = _client_with_fake_service()
    service.logout.return_value = None

    # This route's historical, frozen contract reads the auth token off a header literally
    # named `token`, NOT `X-Dm-Auth-Token` like the dm-surface's routes.
    response = client.delete("/auth/logout", headers={"token": "valid"})

    assert response.status_code == 204
    service.logout.assert_awaited_once_with("valid")


def test_logout_unauthenticated_returns_401() -> None:
    client, service = _client_with_fake_service()
    service.logout.side_effect = UnauthenticatedError()

    response = client.delete("/auth/logout", headers={"token": "garbage"})

    assert response.status_code == 401


def test_logout_all_success_returns_204() -> None:
    client, service = _client_with_fake_service()
    service.logout_all.return_value = None

    response = client.delete("/auth/logout/all", headers={"token": "valid"})

    assert response.status_code == 204
    service.logout_all.assert_awaited_once_with("valid")


def test_logout_all_unauthenticated_returns_401() -> None:
    client, service = _client_with_fake_service()
    service.logout_all.side_effect = UnauthenticatedError()

    response = client.delete("/auth/logout/all", headers={"token": "garbage"})

    assert response.status_code == 401
