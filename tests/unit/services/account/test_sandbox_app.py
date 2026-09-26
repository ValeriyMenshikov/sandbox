import sys
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.di import DI
from application.services.account.schema import User, UserEnvelope
from application.services.account.service import AccountService


def test_sandbox_surface_register_and_login_are_reachable() -> None:
    # `application/__init__.py` imports `application.services.account.app` while building
    # `APP_MAP`, and that happens the moment anything imports the `application` package (e.g.
    # this file's own `from application.di import DI` above, at collection time) -- well before
    # `DI.mock` below runs. `@fastapi_inject` (application/dependency/fastapi_di.py) resolves
    # `AccountService` via `DI.inject` at that first-import/decoration time and bakes the
    # resolved instance into each handler's `functools.partial`, so without forcing a re-import
    # here the routes below would stay wired to whatever `AccountService` DI resolved at
    # package-import time (the real, Postgres-backed service) instead of `fake_service`. Popping
    # the module from `sys.modules` forces its body -- and therefore its `@fastapi_inject`
    # decorators -- to re-run against the mock just registered, same fix as
    # `tests/unit/services/account/test_dm_app.py`'s `_client_with_fake_service()` uses for the
    # sibling `dm_app` module.
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    sys.modules.pop("application.services.account.app", None)
    from application.services.account.app import app as account_app

    client = TestClient(account_app)

    fake_service.register.return_value = None
    registration_payload = {"login": "alice", "email": "a@b.invalid", "password": "longenough"}
    register_response = client.post("/", json=registration_payload)
    assert register_response.status_code == 201

    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    fake_service.login.return_value = (envelope, "tok")
    login_response = client.post("/login", json={"login": "alice", "password": "x", "remember_me": False})
    assert login_response.status_code == 200
    assert login_response.headers["X-Dm-Auth-Token"] == "tok"


def test_change_password_route_is_not_shadowed_by_activate_token_route() -> None:
    # Regression test: `PUT /account/{token}` (activate) was registered BEFORE the literal
    # `PUT /account/password` route. Starlette matches routes in registration order with no
    # specificity-based ranking (unlike ASP.NET Core), so `PUT /account/password` was silently
    # swallowed by `activate(token="password")` instead of reaching `change_password`. See
    # application/services/account/app.py's comment above the `activate` route, and
    # tests/unit/services/account/test_dm_app.py's sibling `dm_app` bug for the original discovery.
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    sys.modules.pop("application.services.account.app", None)
    from application.services.account.app import app as account_app

    client = TestClient(account_app)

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


def test_change_email_route_is_not_shadowed_by_activate_token_route() -> None:
    # Same route-shadowing bug as above, but for the other literal `PUT /account/...` route:
    # `PUT /account/email` was previously swallowed by `activate(token="email")`.
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    sys.modules.pop("application.services.account.app", None)
    from application.services.account.app import app as account_app

    client = TestClient(account_app)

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


def test_mounted_under_main_app_style_composition_is_reachable_at_plain_account_path() -> None:
    """Regression test for account_app's mount-point path handling.

    account_app's routes must be relative to its own mount point, not repeat "/account" --
    main.py mounts it via `main_app.mount("/account", account_app)`, so a route that ALSO
    hardcodes "/account" internally becomes unreachable at the real, intended plain "/account"
    path (this bug shipped in Task 13 and was only caught by a live e2e run, precisely because
    every other test in this file talks to `account_app` directly, bypassing the mount).
    """
    fake_service = AsyncMock(spec=AccountService)
    DI.mock(AccountService, fake_service)
    sys.modules.pop("application.services.account.app", None)
    from application.services.account.app import app as account_app

    composed = FastAPI()
    composed.mount("/account", account_app)
    client = TestClient(composed)

    fake_service.register.return_value = None
    response = client.post("/account", json={"login": "alice", "email": "a@b.invalid", "password": "longenough"})
    assert response.status_code == 201
