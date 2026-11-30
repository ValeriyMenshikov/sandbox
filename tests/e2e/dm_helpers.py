"""Helpers for e2e tests against the dm API (`/v1/...`) on either surface."""

import base64
import re
import time
import uuid
from dataclasses import dataclass

import httpx

MAILHOG = "http://localhost:5025"
AUTH = "X-Dm-Auth-Token"


@dataclass
class DmUser:
    login: str
    password: str
    email: str
    token: str = ""

    @property
    def headers(self) -> dict[str, str]:
        return {AUTH: self.token}


def _body(item: dict) -> str:
    """Mailhog returns the raw MIME body; the HTML mail with Cyrillic text is base64."""
    body = item["Content"]["Body"]
    encoding = item["Content"]["Headers"].get("Content-Transfer-Encoding", [""])[0].lower()
    return base64.b64decode(body).decode("utf-8") if encoding == "base64" else body


def activation_token(email: str, timeout: float = 10) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for item in httpx.get(f"{MAILHOG}/api/v2/messages", timeout=5).json().get("items", []):
            if email in item["Content"]["Headers"].get("To", [""])[0]:
                match = re.search(r"activate/([0-9a-fA-F-]{36})", _body(item))
                assert match is not None, "activation email did not contain the expected link pattern"
                return match.group(1)
        time.sleep(0.5)
    raise AssertionError(f"activation email to {email} never arrived in mailhog")


def new_user() -> DmUser:
    # Unique per run: the stack keeps its database between runs
    login = f"e2e-{uuid.uuid4().hex[:12]}"
    return DmUser(login=login, password="e2ePass123", email=f"{login}@example.invalid")


def active_user(base: str) -> DmUser:
    """Register, activate through the mail, and log in."""
    user = new_user()
    response = httpx.post(
        f"{base}/v1/account", json={"login": user.login, "email": user.email, "password": user.password}, timeout=5
    )
    assert response.status_code == 201, response.text
    assert httpx.put(f"{base}/v1/account/{activation_token(user.email)}", timeout=5).status_code == 200
    login = httpx.post(f"{base}/v1/account/login", json={"login": user.login, "password": user.password}, timeout=5)
    assert login.status_code == 200, login.text
    user.token = login.headers[AUTH]
    return user
