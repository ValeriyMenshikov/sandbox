"""dm's own `account.AccountService` on :5055 (the port dm's compose publishes), on the live stack."""

import grpc
import pytest

from application.clients.grpc.account import account_pb2 as pb
from application.clients.grpc.account.account_pb2_grpc import AccountServiceStub
from tests.e2e.dm_helpers import active_user

pytestmark = pytest.mark.e2e

DM = "http://localhost:5051"


def test_login_and_current_account(e2e_stack_ready: None) -> None:
    user = active_user(DM)
    with grpc.insecure_channel("localhost:5055") as channel:
        stub = AccountServiceStub(channel)
        login = stub.Login(pb.LoginRequest(login=user.login, password=user.password))
        assert login.user.resource.login == user.login
        current = stub.GetCurrentAccount(pb.GetCurrentAccountRequest(token=login.token))
        assert current.user.resource.login == user.login

        with pytest.raises(grpc.RpcError) as wrong:
            stub.Login(pb.LoginRequest(login=user.login, password="wrong-password"))
        assert wrong.value.code() == grpc.StatusCode.FAILED_PRECONDITION
