import sys
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.exceptions import ActivationTokenInvalidError
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService


def _client_with_fake_service() -> tuple[TestClient, AsyncMock]:
    # `@fastapi_inject` resolves `AccountService` via `DI.inject` at DECORATION time -- i.e.
    # once, whenever `register.app`'s module body first runs -- and bakes the resolved instance
    # into the route handler's `functools.partial`. Python only executes a module's body on its
    # FIRST import, so `sys.modules` must be popped before each import to force the module body
    # (and therefore its `@fastapi_inject` decorator) to re-run against the fresh mock this test
    # just registered. Same pattern as `tests/unit/services/account/test_dm_app.py`.
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    sys.modules.pop("application.services.register.app", None)
    from application.services.register.app import app

    return TestClient(app), fake_service


def test_activate_success_returns_native_user_envelope() -> None:
    client, service = _client_with_fake_service()
    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    service.activate.return_value = envelope

    response = client.put("/user/activate", params={"token": "00000000-0000-0000-0000-000000000000"})

    assert response.status_code == 200
    assert response.json()["resource"]["userId"] == "u1"


def test_activate_invalid_token_returns_410() -> None:
    client, service = _client_with_fake_service()
    service.activate.side_effect = ActivationTokenInvalidError()

    response = client.put("/user/activate", params={"token": "garbage"})

    assert response.status_code == 410
    assert "Activation token is invalid" in response.json()["detail"]
