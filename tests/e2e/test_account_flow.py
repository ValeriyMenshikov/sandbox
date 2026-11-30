"""Register -> activation mail -> activate -> login -> change password -> logout -> login -> logout everywhere.

On both surfaces: dm (:5051) and `accountV1` (:8085). Needs `docker compose --profile consumers up -d consumer-mail`.
"""

import httpx
import pytest

from tests.e2e.dm_helpers import AUTH, activation_token, new_user

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("base", ["http://localhost:5051", "http://localhost:8085/accountV1"])
def test_full_account_flow(e2e_stack_ready: None, base: str) -> None:
    user = new_user()
    registration = {"login": user.login, "email": user.email, "password": user.password}
    register_response = httpx.post(f"{base}/v1/account", json=registration, timeout=5)
    assert register_response.status_code == 201
    assert register_response.content == b""

    taken = httpx.post(f"{base}/v1/account", json=registration, timeout=5)
    assert taken.status_code == 400
    assert taken.json()["title"] == "Validation failed"
    assert taken.json()["errors"] == {"Login": ["Taken"], "Email": ["Taken"]}

    activate_response = httpx.put(f"{base}/v1/account/{activation_token(user.email)}", timeout=5)
    assert activate_response.status_code == 200
    assert activate_response.json()["resource"]["roles"] == ["Guest", "Player"]

    login_response = httpx.post(
        f"{base}/v1/account/login", json={"login": user.login, "password": user.password}, timeout=5
    )
    assert login_response.status_code == 200
    auth_token = login_response.headers[AUTH]

    current = httpx.get(f"{base}/v1/account", headers={AUTH: auth_token}, timeout=5)
    assert current.status_code == 200
    assert current.json()["resource"]["login"] == user.login
    assert "registration" in current.json()["resource"]

    change_password_response = httpx.put(
        f"{base}/v1/account/password",
        json={"login": user.login, "oldPassword": user.password, "newPassword": "e2eNewPass456"},
        headers={AUTH: auth_token},
        timeout=5,
    )
    assert change_password_response.status_code == 200

    logout_response = httpx.request("DELETE", f"{base}/v1/account/login", headers={AUTH: auth_token}, timeout=5)
    assert logout_response.status_code == 204
    assert httpx.get(f"{base}/v1/account", headers={AUTH: auth_token}, timeout=5).status_code == 401

    relogin_response = httpx.post(
        f"{base}/v1/account/login", json={"login": user.login, "password": "e2eNewPass456"}, timeout=5
    )
    assert relogin_response.status_code == 200

    logout_all_response = httpx.request(
        "DELETE", f"{base}/v1/account/login/all", headers={AUTH: relogin_response.headers[AUTH]}, timeout=5
    )
    assert logout_all_response.status_code == 204
