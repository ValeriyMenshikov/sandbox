import asyncio
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.services.account.exceptions import UnauthenticatedError, ValidationFailedError
from application.services.account.graphql import LoginEvent, LoginEvents, graphql_router, login_events, schema
from application.services.account.schema import UserDetailsEnvelope, UserEnvelope
from application.services.account.service import AccountService
from application.services.community.service import CommunityService
from application.services.dm.models import Paging
from application.services.dm.users import to_user, to_user_details
from tests.unit.di_app import serve
from tests.unit.orm_users import orm_user

SDL = Path(__file__).parents[4] / "docs" / "contracts" / "graphql-schema.graphql"


class Fakes:
    def __init__(self, client: TestClient, accounts: AsyncMock, community: AsyncMock) -> None:
        self.client = client
        self.accounts = accounts
        self.community = community

    def run(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        response = self.client.post("/graphql", json={"query": query, "variables": variables or {}})
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body


@pytest.fixture
def fakes() -> Iterator[Fakes]:
    accounts = AsyncMock(spec=AccountService)
    community = AsyncMock(spec=CommunityService)
    DI.mock(AccountService, accounts)
    DI.mock(CommunityService, community)
    with TestClient(serve(graphql_router, "/graphql")) as client:
        yield Fakes(client, accounts, community)


def test_schema_matches_the_committed_sdl() -> None:
    assert schema.as_str() + "\n" == SDL.read_text()


def test_login_returns_the_token_and_user(fakes: Fakes) -> None:
    fakes.accounts.login.return_value = (UserEnvelope(resource=to_user(orm_user())), "tok")

    body = fakes.run(
        "mutation($l: LoginCredentialsInput) { loginAccount(login: $l) { token user { resource { login roles } } } }",
        {"l": {"login": "alice", "password": "pw", "rememberMe": True}},
    )

    assert body["data"]["loginAccount"] == {
        "token": "tok",
        "user": {"resource": {"login": "alice", "roles": ["GUEST", "PLAYER"]}},
    }
    credentials = fakes.accounts.login.await_args.args[0]
    assert (credentials.login, credentials.password, credentials.remember_me) == ("alice", "pw", True)


def test_account_current_authenticates_with_the_access_token_argument(fakes: Fakes) -> None:
    fakes.accounts.get_current.return_value = UserDetailsEnvelope(resource=to_user_details(orm_user(Icq="123")))

    body = fakes.run('{ accountCurrent(accessToken: "tok") { resource { login icq settings { colorSchema } } } }')

    assert body["data"]["accountCurrent"]["resource"] == {
        "login": "alice",
        "icq": "123",
        "settings": {"colorSchema": "MODERN"},
    }
    fakes.accounts.get_current.assert_awaited_once_with("tok")


def test_account_current_without_a_token_is_an_error_with_a_null_field(fakes: Fakes) -> None:
    body = fakes.run("{ accountCurrent { resource { login } } }")

    assert body["data"] == {"accountCurrent": None}
    assert body["errors"][0]["message"] == "User must be authenticated"
    fakes.accounts.get_current.assert_not_awaited()


def test_an_unauthenticated_token_is_reported_with_the_dm_message(fakes: Fakes) -> None:
    fakes.accounts.logout.side_effect = UnauthenticatedError()

    body = fakes.run('mutation { logoutAccount(accessToken: "bad") }')

    assert body["data"] is None
    assert body["errors"][0]["message"] == "User must be authenticated"


def test_validation_failure_lists_the_failures_in_the_message(fakes: Fakes) -> None:
    fakes.accounts.register.side_effect = ValidationFailedError({"Login": ["Taken"], "Email": ["Invalid"]})

    body = fakes.run('mutation { registerAccount(registration: {login: "a"}) { id login } }')

    assert body["data"] == {"registerAccount": None}
    assert body["errors"][0]["message"] == "Validation failed: \n -- Login: Taken\n -- Email: Invalid"
    assert body["errors"][0]["path"] == ["registerAccount"]


def test_register_returns_the_id_and_login(fakes: Fakes) -> None:
    fakes.accounts.register.return_value = "6f1f1f0e-3c3c-4f4f-8f8f-0a0a0a0a0a0a"

    body = fakes.run(
        "mutation($r: RegistrationInput) { registerAccount(registration: $r) { id login } }",
        {"r": {"login": "bob", "email": "bob@example.invalid", "password": "pw123456"}},
    )

    assert body["data"]["registerAccount"] == {"id": "6f1f1f0e-3c3c-4f4f-8f8f-0a0a0a0a0a0a", "login": "bob"}


def test_logout_returns_ok(fakes: Fakes) -> None:
    body = fakes.run('mutation { a: logoutAccount(accessToken: "t") b: logoutAllAccount(accessToken: "t") }')

    assert body["data"] == {"a": "OK", "b": "OK"}
    fakes.accounts.logout.assert_awaited_once_with("t")
    fakes.accounts.logout_all.assert_awaited_once_with("t")


def test_accounts_pages_the_users(fakes: Fakes) -> None:
    fakes.community.users.return_value = (
        [to_user(orm_user())],
        Paging(pages=3, current=2, size=1, number=2, total=3),
    )

    body = fakes.run(
        "query($p: PagingQueryInput) { accounts(withInactive: true, paging: $p) { users { login } "
        "paging { currentPage totalPagesCount totalEntitiesCount pageSize entityNumber } } }",
        {"p": {"size": 1, "number": 2}},
    )

    assert body["data"]["accounts"] == {
        "users": [{"login": "alice"}],
        "paging": {"currentPage": 2, "totalPagesCount": 3, "totalEntitiesCount": 3, "pageSize": 1, "entityNumber": 2},
    }
    fakes.community.users.assert_awaited_once_with(True, None, 2, 1)


def test_update_account_maps_the_user_data(fakes: Fakes) -> None:
    user = orm_user()
    fakes.accounts.authenticate.return_value = user
    fakes.community.update.return_value = to_user_details(user)

    body = fakes.run(
        'mutation($d: UpdateUserInput) { updateAccount(accessToken: "t", userData: $d) { resource { login } } }',
        {"d": {"name": "Alice", "ratingDisabled": True, "settings": {"colorSchema": "CLASSIC_PALE"}}},
    )

    assert body["data"]["updateAccount"]["resource"]["login"] == "alice"
    login, update, current = fakes.community.update.await_args.args
    assert login == "alice" and current is user
    assert update.name == "Alice" and update.rating == {"enabled": False}
    assert update.settings.color_schema == "ClassicPale"


def test_graphiql_is_served(fakes: Fakes) -> None:
    response = fakes.client.get("/graphql", headers={"accept": "text/html"})

    assert response.status_code == 200
    assert "graphiql" in response.text.lower()


def test_login_events_reach_a_subscriber_and_it_unsubscribes() -> None:
    async def scenario() -> str | None:
        events = LoginEvents()
        stream = events.subscribe()
        pending = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0)
        events.publish(LoginEvent(login="alice", timestamp=datetime.now(timezone.utc)))
        received = await pending
        await stream.aclose()
        assert not events._subscribers
        return received.login

    assert asyncio.run(scenario()) == "alice"


def test_subscription_over_websocket_receives_a_login(fakes: Fakes) -> None:
    fakes.accounts.login.return_value = (UserEnvelope(resource=to_user(orm_user())), "tok")

    with fakes.client.websocket_connect("/graphql", subprotocols=["graphql-transport-ws"]) as ws:
        ws.send_json({"type": "connection_init"})
        assert ws.receive_json()["type"] == "connection_ack"
        ws.send_json({"id": "1", "type": "subscribe", "payload": {"query": "subscription { userLogin { login } }"}})
        for _ in range(200):  # the subscription starts asynchronously
            if login_events._subscribers:
                break
            time.sleep(0.01)
        fakes.run('mutation { loginAccount(login: {login: "alice", password: "pw", rememberMe: false}) { token } }')
        message = ws.receive_json()

    assert message["type"] == "next"
    assert message["payload"]["data"] == {"userLogin": {"login": "alice"}}
