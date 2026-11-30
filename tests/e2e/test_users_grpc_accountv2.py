"""dm's community users, the sandbox gRPC account service (:50051) and accountV2, on the live stack.

Needs `docker compose --profile consumers up -d consumer-mail`: users are activated through the mail.
"""

import grpc
import httpx
import pytest

from application.clients.grpc.account_proxy import account_proxy_pb2 as pb
from application.clients.grpc.account_proxy.account_proxy_pb2_grpc import AccountServiceProxyStub
from tests.e2e.dm_helpers import active_user, new_user

pytestmark = pytest.mark.e2e

DM = "http://localhost:5051"


def test_users_are_listed_read_and_updated(e2e_stack_ready: None) -> None:
    user = active_user(DM)

    listed = httpx.get(f"{DM}/v1/users", params={"size": 1000}, timeout=5).json()
    assert user.login in {u["login"] for u in listed["resources"]}
    assert httpx.get(f"{DM}/v1/users/{user.login}", timeout=5).json()["resource"]["login"] == user.login
    assert httpx.get(f"{DM}/v1/users/nobody-{user.login}", timeout=5).status_code == 410

    body = {"name": "Alice", "location": "Moscow", "settings": {"colorSchema": "Night"}}
    updated = httpx.patch(f"{DM}/v1/users/{user.login}/details", json=body, headers=user.headers, timeout=5)
    assert updated.status_code == 200, updated.text
    details = updated.json()["resource"]
    assert (details["name"], details["location"], details["settings"]["colorSchema"]) == ("Alice", "Moscow", "Night")
    assert httpx.get(f"{DM}/v1/account", headers=user.headers, timeout=5).json()["resource"]["name"] == "Alice"


def test_grpc_account_service(e2e_stack_ready: None) -> None:
    user = active_user(DM)
    with grpc.insecure_channel("localhost:50051") as channel:
        stub = AccountServiceProxyStub(channel)
        login = stub.Login(pb.LoginRequest(login=user.login, password=user.password))
        assert login.user.resource.login == user.login
        current = stub.GetCurrentAccount(pb.GetCurrentAccountRequest(token=login.token))
        assert current.user.resource.login == user.login

        accounts = stub.GetAccounts(pb.GetAccountsRequest(with_inactive=True))
        assert accounts.paging.total_entities_count >= 1

        fresh = new_user()
        registered = stub.RegisterAccount(
            pb.RegisterAccountRequest(login=fresh.login, email=fresh.email, password="pass1234")
        )
        assert registered.login == fresh.login
        with pytest.raises(grpc.RpcError) as taken:
            stub.RegisterAccount(pb.RegisterAccountRequest(login=fresh.login, email=fresh.email, password="pass1234"))
        assert taken.value.code() == grpc.StatusCode.INVALID_ARGUMENT

        with pytest.raises(grpc.RpcError) as wrong:
            stub.Login(pb.LoginRequest(login=user.login, password="wrong-password"))
        assert wrong.value.code() == grpc.StatusCode.FAILED_PRECONDITION


def test_account_v2_info_comes_from_the_emulation(e2e_stack_ready: None) -> None:
    user = active_user(DM)
    for _ in range(2):  # the second read comes from the Redis cache
        info = httpx.get("http://localhost:8085/accountV2/account/info", headers={"token": user.token}, timeout=5)
        assert info.status_code == 200, info.text
        assert info.json()["resource"]["login"] == user.login
    assert (
        httpx.get("http://localhost:8085/accountV2/account/info", headers={"token": "bad"}, timeout=5).status_code
        == 400
    )
