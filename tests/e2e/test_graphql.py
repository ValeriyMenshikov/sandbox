"""dm's GraphQL API (`/graphql`, port 5051) on the live stack.

Needs `docker compose --profile consumers up -d consumer-mail`: users are activated through the mail.
"""

from typing import Any

import httpx
import pytest

from tests.e2e.dm_helpers import activation_token, new_user

pytestmark = pytest.mark.e2e

GRAPHQL = "http://localhost:5051/graphql"


def run(query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
    response = httpx.post(GRAPHQL, json={"query": query, "variables": variables or {}}, timeout=5)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_register_activate_login_and_read_the_account(e2e_stack_ready: None) -> None:
    user = new_user()

    registered = run(
        "mutation($r: RegistrationInput) { registerAccount(registration: $r) { id login } }",
        {"r": {"login": user.login, "email": user.email, "password": user.password}},
    )
    assert registered["data"]["registerAccount"]["login"] == user.login

    activated = run(
        "mutation($t: UUID!) { activateAccount(activationToken: $t) { resource { login roles } } }",
        {"t": activation_token(user.email)},
    )
    assert activated["data"]["activateAccount"]["resource"]["login"] == user.login

    login = run(
        "mutation($l: LoginCredentialsInput) { loginAccount(login: $l) { token user { resource { login } } } }",
        {"l": {"login": user.login, "password": user.password, "rememberMe": False}},
    )["data"]["loginAccount"]
    assert login["user"]["resource"]["login"] == user.login

    current = run(
        "query($t: String) { accountCurrent(accessToken: $t) { resource { login settings { colorSchema } } } }",
        {"t": login["token"]},
    )
    assert current["data"]["accountCurrent"]["resource"]["login"] == user.login

    assert run("mutation($t: String) { logoutAccount(accessToken: $t) }", {"t": login["token"]})["data"] == {
        "logoutAccount": "OK"
    }
    after = run("query($t: String) { accountCurrent(accessToken: $t) { resource { login } } }", {"t": login["token"]})
    assert after["data"] == {"accountCurrent": None}
    assert after["errors"]


def test_validation_failure_is_a_graphql_error(e2e_stack_ready: None) -> None:
    body = run('mutation { registerAccount(registration: {login: "", email: "bad", password: "x"}) { id } }')

    assert body["data"] == {"registerAccount": None}
    assert body["errors"][0]["message"].startswith("Validation failed")
    assert body["errors"][0]["path"] == ["registerAccount"]
