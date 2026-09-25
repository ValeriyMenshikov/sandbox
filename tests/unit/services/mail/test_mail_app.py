"""`mail/app.py`: every route off `Depends(get_mailhog_api)`, onto `fastapi_inject`.

`MailhogApi` is a singleton `Client` (this task's conversion, see
`application/clients/http/mailhog/apis/mailhog_api.py`); the module-level `mailhog_client`
variable is the exact object every route's partial was bound to at import time, so
monkeypatching its methods controls what the real, already-mounted `mail_app` calls -- no live
Mailhog server involved.
"""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from application.clients.http.mailhog.apis.mailhog_api import mailhog_client
from application.clients.http.mailhog.models.models import Messages
from application.services.mail.app import app
from application.services.mail.exceptions import MailNotFoundError


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def test_get_messages_calls_through_the_di_resolved_mailhog_client(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_messages = Messages(total=0, count=0, start=0, items=[])
    fake_get = AsyncMock(return_value=fake_messages)
    monkeypatch.setattr(mailhog_client, "get_api_v2_messages", fake_get)

    response = client.get("/mail/messages", params={"limit": 5})

    assert response.status_code == 200, response.text
    fake_get.assert_awaited_once_with(limit=5)


def test_delete_message_not_found_maps_to_404(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_delete = AsyncMock(side_effect=MailNotFoundError())
    monkeypatch.setattr(mailhog_client, "delete_api_v1_message", fake_delete)

    response = client.delete("/mail/message/does-not-exist")

    assert response.status_code == 404
    fake_delete.assert_awaited_once_with(message_id="does-not-exist")


def test_mail_routes_no_longer_expose_mailhog_api_to_fastapi_introspection() -> None:
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/mail/messages"]["get"]
    param_names = {p["name"] for p in operation.get("parameters", [])}

    assert param_names == {"limit"}
