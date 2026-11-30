"""The real UsersService tree (lazy clients) with UsersCache methods patched."""

from typing import Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from application.services.users.app import app
from application.services.users.repository.users_cache import UsersCache
from application.services.users.schema import UserSchema, UsersSchema
from tests.unit.di_app import serve


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(serve(app)) as client:
        yield client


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
