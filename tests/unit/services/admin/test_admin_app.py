"""The real AdminService -> AdminRepository -> PgClient tree (lazy engine) with AdminRepository methods patched."""

import uuid
from datetime import datetime
from typing import Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from application.services.admin.app import app
from application.services.admin.repository.admin_repository import AdminRepository
from tests.unit.di_app import serve


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(serve(app)) as client:
        yield client


def test_create_readonly_user_calls_through_the_di_resolved_admin_service(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(AdminRepository, "check_user_exists", AsyncMock(return_value=False))
    create_mock = AsyncMock()
    monkeypatch.setattr(AdminRepository, "create_readonly_user", create_mock)

    response = client.post(
        "/admin/postgres/users/readonly",
        json={"username": "reader", "password": "s3cret", "expiration_days": 7},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["username"] == "reader"
    create_mock.assert_awaited_once()
    await_args = create_mock.await_args
    assert await_args is not None
    assert await_args.kwargs["username"] == "reader"
    assert await_args.kwargs["password"] == "s3cret"


def test_get_user_expiration_date_calls_through_the_di_resolved_admin_service(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    expiration = datetime(2026, 12, 25, 0, 0, 0)
    monkeypatch.setattr(AdminRepository, "get_user_expiration_date", AsyncMock(return_value=expiration))

    response = client.get("/admin/postgres/users/reader/expiration")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["username"] == "reader"


def test_get_forum_moderator_not_found_reaches_the_route_handlers_404_branch(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """500, not 404: `service_error_handler` wraps the route's own HTTPException (a known bug)."""
    mock_get_forum_moderator = AsyncMock(return_value=None)
    monkeypatch.setattr(AdminRepository, "get_forum_moderator", mock_get_forum_moderator)

    response = client.get(f"/admin/forum/moderators/{uuid.uuid4()}")

    assert response.status_code == 500
    mock_get_forum_moderator.assert_awaited_once()


def test_admin_routes_no_longer_expose_admin_service_to_fastapi_introspection() -> None:
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/admin/postgres/users/readonly"]["post"]
    assert "requestBody" in operation
    body_schema_ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    assert body_schema_ref.endswith("CreateReadOnlyUserRequest")
