"""Register -> activation mail -> activate -> login -> change password -> logout -> login -> logout everywhere.

Needs the stack and `docker compose --profile consumers up -d consumer-mail`.
"""

import base64
import re
import time
import uuid

import httpx
import pytest

pytestmark = pytest.mark.e2e

BASE = "http://localhost:8085"


def _decode_message_body(item: dict) -> str:
    """Mailhog returns the raw MIME body; the HTML mail with Cyrillic text is base64."""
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
    # Unique per run: the stack keeps its database between runs
    login = f"e2e-{uuid.uuid4().hex[:12]}"
    password, email = "e2eFlowPass123", f"{login}@example.invalid"

    # POST /accountV1 is redirected (307) to the mount root /accountV1/
    register_response = httpx.post(
        f"{BASE}/accountV1",
        json={"login": login, "email": email, "password": password},
        timeout=5,
        follow_redirects=True,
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

    activate_response = httpx.put(f"{BASE}/accountV1/{token}", timeout=5)
    assert activate_response.status_code == 200

    login_response = httpx.post(
        f"{BASE}/accountV1/login", json={"login": login, "password": password, "remember_me": False}, timeout=5
    )
    assert login_response.status_code == 200
    auth_token = login_response.headers["X-Dm-Auth-Token"]

    change_password_response = httpx.put(
        f"{BASE}/accountV1/password",
        json={"login": login, "old_password": password, "new_password": "e2eNewPass456"},
        headers={"X-Dm-Auth-Token": auth_token},
        timeout=5,
    )
    assert change_password_response.status_code == 200

    logout_response = httpx.request(
        "DELETE", f"{BASE}/accountV1/login", headers={"X-Dm-Auth-Token": auth_token}, timeout=5
    )
    assert logout_response.status_code == 204

    relogin_response = httpx.post(
        f"{BASE}/accountV1/login", json={"login": login, "password": "e2eNewPass456", "remember_me": False}, timeout=5
    )
    assert relogin_response.status_code == 200

    logout_all_response = httpx.request(
        "DELETE",
        f"{BASE}/accountV1/login/all",
        headers={"X-Dm-Auth-Token": relogin_response.headers["X-Dm-Auth-Token"]},
        timeout=5,
    )
    assert logout_all_response.status_code == 204
