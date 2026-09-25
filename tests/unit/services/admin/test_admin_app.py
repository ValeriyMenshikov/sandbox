"""`admin/app.py`: every route off `Depends(get_admin_service)`, onto `fastapi_inject`.

`AdminService` is a `NotSingletonClient` (fresh instance per resolution, see
`application/services/admin/service.py`), so unlike the singleton `KafkaProducer`/`MailhogApi`
there is no single shared instance to grab a handle on after the fact -- `fastapi_inject`
already resolved (and baked in) one particular `AdminService` at import time, built from a real
(never-connected) `AdminRepository` wired to the real (never-connected) `PgClient`. These tests
control that graph at its lowest boundary -- class-level monkeypatches on `AdminRepository`,
which apply to whatever instance is inside the baked-in `AdminService` -- so no live Postgres is
ever touched, while still proving the whole route -> service -> repository chain FastAPI calls
actually wires together through `fastapi_inject`.
"""

import uuid
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from application.services.admin.app import app
from application.services.admin.repository.admin_repository import AdminRepository


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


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
    """Prove the DI-resolved `admin_service.get_forum_moderator(...)` call gets reached.

    It returns `None` as mocked, driving the handler into its `HTTPException(404, ...)` branch.

    Pre-existing (not introduced by this migration): `get_forum_moderator`'s `raise
    HTTPException(...)` happens *inside* `async with service_error_handler():`
    (`application/utils.py`), whose `except Exception` re-wraps any exception -- including
    `HTTPException` itself -- into a 500. The response is therefore 500, not 404; this is an
    existing latent bug in `service_error_handler`'s scope, unrelated to the `Depends` ->
    `DI.inject` migration, and out of this task's scope to fix. What this test asserts is the
    part that *is* in scope: the DI-resolved service method got called with a mocked
    repository and no live Postgres.
    """
    mock_get_forum_moderator = AsyncMock(return_value=None)
    monkeypatch.setattr(AdminRepository, "get_forum_moderator", mock_get_forum_moderator)

    response = client.get(f"/admin/forum/moderators/{uuid.uuid4()}")

    assert response.status_code == 500
    mock_get_forum_moderator.assert_awaited_once()


def test_admin_routes_no_longer_expose_admin_service_to_fastapi_introspection() -> None:
    """`admin_service` is bound at import time by `fastapi_inject`.

    FastAPI's OpenAPI generation (which walks the visible signature per route) must not see it
    as a request field -- this is exactly the failure mode `fastapi_inject` exists to prevent
    (see `tests/unit/di/test_fastapi_inject.py`).
    """
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/admin/postgres/users/readonly"]["post"]
    assert "requestBody" in operation
    body_schema_ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    assert body_schema_ref.endswith("CreateReadOnlyUserRequest")
