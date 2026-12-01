import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock

import grpc
import pytest

from application.clients.grpc.account import account_pb2, account_pb2_grpc
from application.clients.grpc.account_proxy import account_proxy_pb2, account_proxy_pb2_grpc
from application.services.account.exceptions import UnauthenticatedError, ValidationFailedError
from application.services.account.grpc_service import AccountGrpcService, DmAccountGrpcService
from application.services.account.schema import UserDetailsEnvelope, UserEnvelope
from application.services.account.service import AccountService
from application.services.dm.users import to_user, to_user_details
from tests.unit.orm_users import orm_user

# The same proto under two packages: the logic is shared, the generated classes are not
SERVICES: list[tuple[Any, Any, Callable[[Any], Any], Any]] = [
    (AccountGrpcService, account_proxy_pb2, account_proxy_pb2_grpc.AccountServiceProxyStub, account_proxy_pb2_grpc),
    (DmAccountGrpcService, account_pb2, account_pb2_grpc.AccountServiceStub, account_pb2_grpc),
]


def _add(servicer_grpc: Any, servicer: Any, server: grpc.aio.Server) -> None:
    add = next(getattr(servicer_grpc, name) for name in dir(servicer_grpc) if name.startswith("add_"))
    add(servicer, server)


async def _serve(service_class: Any, grpc_module: Any, accounts: AsyncMock) -> tuple[grpc.aio.Server, int]:
    server = grpc.aio.server()
    _add(grpc_module, service_class(accounts, AsyncMock()), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    return server, port


@pytest.mark.parametrize(("service_class", "pb", "stub_class", "grpc_module"), SERVICES)
def test_login_and_current_account_over_the_wire(
    service_class: Any, pb: Any, stub_class: Any, grpc_module: Any
) -> None:
    accounts = AsyncMock(spec=AccountService)
    accounts.login.return_value = (UserEnvelope(resource=to_user(orm_user())), "tok")
    accounts.get_current.return_value = UserDetailsEnvelope(resource=to_user_details(orm_user(Icq="123")))

    async def scenario() -> tuple[Any, Any]:
        server, port = await _serve(service_class, grpc_module, accounts)
        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                stub = stub_class(channel)
                login = await stub.Login(pb.LoginRequest(login="alice", password="pw"))
                current = await stub.GetCurrentAccount(pb.GetCurrentAccountRequest(token=login.token))
                return login, current
        finally:
            await server.stop(None)

    login, current = asyncio.run(scenario())

    assert (login.user.resource.login, login.token) == ("alice", "tok")
    assert current.user.resource.icq.value == "123"
    accounts.get_current.assert_awaited_once_with("tok")


@pytest.mark.parametrize(("service_class", "pb", "stub_class", "grpc_module"), SERVICES)
def test_dm_errors_become_grpc_status_codes(service_class: Any, pb: Any, stub_class: Any, grpc_module: Any) -> None:
    accounts = AsyncMock(spec=AccountService)
    accounts.logout.side_effect = UnauthenticatedError()
    accounts.register.side_effect = ValidationFailedError({"Login": ["Taken"]})

    async def scenario() -> tuple[grpc.StatusCode, grpc.StatusCode]:
        server, port = await _serve(service_class, grpc_module, accounts)
        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                stub = stub_class(channel)
                codes = []
                for call in (
                    stub.Logout(pb.LogoutRequest(token="x")),
                    stub.RegisterAccount(pb.RegisterAccountRequest()),
                ):
                    with pytest.raises(grpc.aio.AioRpcError) as error:
                        await call
                    codes.append(error.value.code())
                return codes[0], codes[1]
        finally:
            await server.stop(None)

    assert asyncio.run(scenario()) == (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.INVALID_ARGUMENT)
