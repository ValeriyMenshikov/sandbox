from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.clients.http.mailhog.apis.mailhog_api import MailhogApi
from application.clients.http.mailhog.models.models import Messages
from application.services.mail.app import app
from application.services.mail.exceptions import MailNotFoundError
from tests.unit.di_app import serve


@pytest.fixture()
def mail_api() -> Any:
    return DI.mock(MailhogApi)


@pytest.fixture()
def client(mail_api: Any) -> Iterator[TestClient]:
    with TestClient(serve(app)) as client:
        yield client


def test_get_messages_calls_through_the_di_resolved_mailhog_client(client: TestClient, mail_api: Any) -> None:
    mail_api.get_api_v2_messages.return_value = Messages(total=0, count=0, start=0, items=[])

    response = client.get("/mail/messages", params={"limit": 5})

    assert response.status_code == 200, response.text
    mail_api.get_api_v2_messages.assert_awaited_once_with(limit=5)


def test_delete_message_not_found_maps_to_404(client: TestClient, mail_api: Any) -> None:
    mail_api.delete_api_v1_message.side_effect = MailNotFoundError()

    response = client.delete("/mail/message/does-not-exist")

    assert response.status_code == 404
    mail_api.delete_api_v1_message.assert_awaited_once_with(message_id="does-not-exist")


def test_mail_routes_no_longer_expose_mailhog_api_to_fastapi_introspection() -> None:
    schema = TestClient(app).get("/openapi.json").json()
    operation = schema["paths"]["/mail/messages"]["get"]
    param_names = {p["name"] for p in operation.get("parameters", [])}

    assert param_names == {"limit"}
