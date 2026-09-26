import sys
from unittest.mock import AsyncMock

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
    register_response = client.post("/account", json=registration_payload)
    assert register_response.status_code == 201

    envelope = UserEnvelope(resource=User(user_id="u1", login="alice", email="a@b.invalid", activated=True))
    fake_service.login.return_value = (envelope, "tok")
    login_response = client.post("/account/login", json={"login": "alice", "password": "x", "remember_me": False})
    assert login_response.status_code == 200
    assert login_response.headers["X-Dm-Auth-Token"] == "tok"
