"""`users/app.py`: both routes off `Depends(get_users_service)`, onto `fastapi_inject`.

Same strategy as `tests/unit/services/admin/test_admin_app.py`: `UsersService` is a
`NotSingletonClient`, so the instance `fastapi_inject` baked into each route at import time
cannot be grabbed directly -- class-level monkeypatches on `UsersCache` (the first thing
`UsersService.get_users`/`search_users` call) apply to whatever instance is inside it, with no
live Redis/Postgres involved.
"""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from application.services.users.app import app
from application.services.users.repository.users_cache import UsersCache
from application.services.users.schema import UserSchema, UsersSchema


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def test_get_users_serves_from_the_di_resolved_cache(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    cached = UsersSchema(
        users=[UserSchema(login="alice", name="Alice", location=None, icq=None, skype=None, info=None)]
    )
    monkeypatch.setattr(UsersCache, "get_users", AsyncMock(return_value=cached))

    response = client.get("/users/users")

    assert response.status_code == 200, response.text
    assert response.json()["users"][0]["login"] == "alice"


def test_search_users_serves_from_the_di_resolved_cache(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    cached = UsersSchema(users=[UserSchema(login="bob", name="Bob", location=None, icq=None, skype=None, info=None)])
    monkeypatch.setattr(UsersCache, "get_users_by_query_params", AsyncMock(return_value=cached))

    response = client.get("/users/users/search", params={"search": "bo"})

    assert response.status_code == 200, response.text
    assert response.json()["users"][0]["login"] == "bob"


def test_users_routes_no_longer_expose_users_service_to_fastapi_introspection() -> None:
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/users/users"]["get"]
    param_names = {p["name"] for p in operation.get("parameters", [])}

    assert param_names == {"limit", "offset"}
