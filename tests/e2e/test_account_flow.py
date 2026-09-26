"""E2E: full account lifecycle through the sandbox HTTP surface.

Register -> read the real activation email from mailhog -> activate -> log in -> change
password -> log out -> log back in with the new password -> log out of all sessions.

This is an integration property, not a unit-testable one -- it needs the live compose stack
(api, mailhog, and the actual `consumer-mail` container forwarding the activation email).
Run explicitly::

    docker compose up -d --build
    docker compose --profile consumers up -d consumer-mail
    poetry run pytest tests/e2e/test_account_flow.py -m e2e -v
"""

import base64
import re
import time

import httpx
import pytest

pytestmark = pytest.mark.e2e

BASE = "http://localhost:8085"


def _decode_message_body(item: dict) -> str:
    """Decode a mailhog message body per its actual Content-Transfer-Encoding.

    The real activation email template is HTML with Cyrillic text, so the mail
    library that sends it (correctly) picks `Content-Transfer-Encoding: base64` --
    mailhog's API returns the raw MIME body, not the decoded text. Assuming a
    plain-text body here would be a test bug, not an application one.
    """
    body = item["Content"]["Body"]
    encoding = item["Content"]["Headers"].get("Content-Transfer-Encoding", [""])[0].lower()
    if encoding == "base64":
        return base64.b64decode(body).decode("utf-8")
    return body


def _parse_activation_token(email_body: str) -> str:
    match = re.search(r"activate/([0-9a-fA-F-]{36})", email_body)
    assert match is not None, "activation email did not contain the expected link pattern"
    return match.group(1)


def test_full_account_flow(e2e_stack_ready: None) -> None:
    login, password, email = "e2e-flow-user", "e2eFlowPass123", "e2e-flow-user@example.invalid"

    # `follow_redirects=True`: this is the sandbox surface's mount root (main.py mounts
    # account_app at "/account" via Starlette's Mount, which always requires a trailing slash
    # to match past the mount prefix) -- a bare POST /account takes one 307 hop to /account/
    # before reaching the real handler. The redirect preserves method and body (HTTP spec for
    # 307), so this is safe; every other call in this flow targets a sub-path (/account/login,
    # /account/password, ...) and never hits this.
    register_response = httpx.post(
        f"{BASE}/account", json={"login": login, "email": email, "password": password}, timeout=5, follow_redirects=True
    )
    assert register_response.status_code == 201

    deadline = time.monotonic() + 10
    token = None
    while time.monotonic() < deadline and token is None:
        messages = httpx.get("http://localhost:5025/api/v2/messages", timeout=5).json()
        for item in messages.get("items", []):
            if email in item["Content"]["Headers"].get("To", [""])[0]:
                token = _parse_activation_token(_decode_message_body(item))
                break
        if token is None:
            time.sleep(0.5)
    assert token is not None, "activation email never arrived in mailhog"

    activate_response = httpx.put(f"{BASE}/account/{token}", timeout=5)
    assert activate_response.status_code == 200

    login_response = httpx.post(
        f"{BASE}/account/login", json={"login": login, "password": password, "remember_me": False}, timeout=5
    )
    assert login_response.status_code == 200
    auth_token = login_response.headers["X-Dm-Auth-Token"]

    change_password_response = httpx.put(
        f"{BASE}/account/password",
        json={"login": login, "old_password": password, "new_password": "e2eNewPass456"},
        headers={"X-Dm-Auth-Token": auth_token},
        timeout=5,
    )
    assert change_password_response.status_code == 200

    logout_response = httpx.request(
        "DELETE", f"{BASE}/account/login", headers={"X-Dm-Auth-Token": auth_token}, timeout=5
    )
    assert logout_response.status_code == 204

    relogin_response = httpx.post(
        f"{BASE}/account/login", json={"login": login, "password": "e2eNewPass456", "remember_me": False}, timeout=5
    )
    assert relogin_response.status_code == 200

    logout_all_response = httpx.request(
        "DELETE",
        f"{BASE}/account/login/all",
        headers={"X-Dm-Auth-Token": relogin_response.headers["X-Dm-Auth-Token"]},
        timeout=5,
    )
    assert logout_all_response.status_code == 204
