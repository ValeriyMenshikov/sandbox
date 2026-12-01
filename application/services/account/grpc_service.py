"""dm's account.proto service over the emulation.

One implementation serves two generated services of the same proto: `account_proxy.AccountServiceProxy` (:50051)
and dm's own `account.AccountService` (:5055). Their messages are structurally identical but distinct classes, so
the logic takes the generated module as `pb`.
"""

import functools
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import Any, Optional, TypeVar

import grpc
from google.protobuf import empty_pb2, timestamp_pb2, wrappers_pb2
from nuke_di import Client

from application.clients.grpc.account import account_pb2, account_pb2_grpc
from application.clients.grpc.account_proxy import account_proxy_pb2
from application.clients.grpc.account_proxy.account_proxy_pb2_grpc import AccountServiceProxyServicer
from application.services.account.schema import (
    ChangePasswordRequest,
    LoginCredentials,
    Registration,
    ResetPasswordRequest,
)
from application.services.account.service import AccountService
from application.services.community.service import CommunityService, SettingsUpdate, UserUpdate
from application.services.dm.models import Envelope
from application.services.dm.problems import DmError, DmValidationError
from application.services.dm.users import PagingSettings, User, UserDetails

T = TypeVar("T")

# dm's ErrorInterceptor
_CODES = {
    400: grpc.StatusCode.FAILED_PRECONDITION,
    401: grpc.StatusCode.UNAUTHENTICATED,
    403: grpc.StatusCode.UNAUTHENTICATED,
    404: grpc.StatusCode.NOT_FOUND,
    408: grpc.StatusCode.DEADLINE_EXCEEDED,
}


def _rpc_error(exc: DmError) -> tuple[grpc.StatusCode, str]:
    if isinstance(exc, DmValidationError):
        failures = "".join(f"\n -- {key}: {message}" for key, messages in exc.errors.items() for message in messages)
        return grpc.StatusCode.INVALID_ARGUMENT, f"Validation failed: {failures}"
    return _CODES.get(exc.status, grpc.StatusCode.INTERNAL), exc.title


def _translated(method: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
    @functools.wraps(method)
    async def wrapper(self: Any, request: Any, context: grpc.aio.ServicerContext) -> T:
        try:
            return await method(self, request, context)
        except DmError as exc:
            await context.abort(*_rpc_error(exc))
            raise

    return wrapper


def _string(value: Optional[str]) -> Optional[wrappers_pb2.StringValue]:
    return wrappers_pb2.StringValue(value=value) if value is not None else None


def _moment(pb: Any, value: Optional[datetime]) -> Optional[Any]:
    if value is None:
        return None
    stamp = timestamp_pb2.Timestamp()
    stamp.FromDatetime(value)
    return pb.TimestampValue(value=stamp)


def _rating(pb: Any, user: User) -> Any:
    return pb.UserRating(enabled=user.rating.enabled, quality=user.rating.quality, quantity=user.rating.quantity)


def _role(user: User) -> list[Any]:
    # dm maps the whole [Flags] value to one enum entry: Player|Administrator (3) becomes NannyModerator
    flags = {"Player": 1, "Administrator": 2, "NannyModerator": 4, "RegularModerator": 8, "SeniorModerator": 16}
    return [sum(flags.get(role, 0) for role in user.roles)]


def _user(pb: Any, user: User) -> Any:
    return pb.User(
        login=user.login,
        roles=_role(user),
        medium_picture_url=_string(user.medium_picture_url),
        small_picture_url=_string(user.small_picture_url),
        status=_string(user.status),
        rating=_rating(pb, user),
        online=_moment(pb, user.online),
        name=_string(user.name),
        location=_string(user.location),
    )


def _details(pb: Any, user: UserDetails) -> Any:
    return pb.UserDetails(
        login=user.login,
        roles=_role(user),
        original_picture_url=_string(user.original_picture_url),
        medium_picture_url=_string(user.medium_picture_url),
        small_picture_url=_string(user.small_picture_url),
        status=_string(user.status),
        rating=_rating(pb, user),
        online=_moment(pb, user.online),
        name=_string(user.name),
        location=_string(user.location),
        registration=_moment(pb, user.registration),
        icq=_string(user.icq),
        skype=_string(user.skype),
        info=_string(user.info),
    )


def _metadata(envelope: Envelope[Any]) -> Optional[wrappers_pb2.StringValue]:
    return _string(None if envelope.metadata is None else json.dumps(envelope.metadata))


def _envelope(pb: Any, envelope: Envelope[User]) -> Any:
    return pb.UserEnvelope(resource=_user(pb, envelope.resource), metadata=_metadata(envelope))


def _details_envelope(pb: Any, envelope: Envelope[UserDetails]) -> Any:
    return pb.UserDetailsEnvelope(resource=_details(pb, envelope.resource), metadata=_metadata(envelope))


class _AccountGrpc(Client):
    pb: Any  # the generated module of the served proto

    def __init__(self, accounts: AccountService, community: CommunityService) -> None:
        self._accounts = accounts
        self._community = community

    @_translated
    async def Login(self, request: Any, context: Any) -> Any:  # noqa: N802
        credentials = LoginCredentials(login=request.login, password=request.password, remember_me=request.remember_me)
        envelope, token = await self._accounts.login(credentials)
        return self.pb.LoginResponse(user=_envelope(self.pb, envelope), token=token)

    @_translated
    async def Logout(self, request: Any, context: Any) -> empty_pb2.Empty:  # noqa: N802
        await self._accounts.logout(request.token)
        return empty_pb2.Empty()

    @_translated
    async def LogoutAll(self, request: Any, context: Any) -> empty_pb2.Empty:  # noqa: N802
        await self._accounts.logout_all(request.token)
        return empty_pb2.Empty()

    @_translated
    async def GetCurrentAccount(self, request: Any, context: Any) -> Any:  # noqa: N802
        return self.pb.GetCurrentAccountResponse(
            user=_details_envelope(self.pb, await self._accounts.get_current(request.token))
        )

    @_translated
    async def GetAccounts(self, request: Any, context: Any) -> Any:  # noqa: N802
        query = request.paging
        size = query.size.value if query.HasField("size") else None
        number = query.number.value if query.HasField("number") else None
        skip = query.skip.value if query.HasField("skip") else None
        users, result = await self._community.users(request.with_inactive, skip, number, size)
        paging = self.pb.PagingResult(
            total_pages_count=result.pages,
            total_entities_count=result.total,
            current_page=result.current,
            page_size=result.size,
            entity_number=result.number,
        )
        return self.pb.GetAccountsResponse(accounts=[_user(self.pb, user) for user in users], paging=paging)

    @_translated
    async def RegisterAccount(self, request: Any, context: Any) -> Any:  # noqa: N802
        registration = Registration(login=request.login, email=request.email, password=request.password)
        return self.pb.RegisterAccountResponse(id=await self._accounts.register(registration), login=request.login)

    @_translated
    async def ActivateAccount(self, request: Any, context: Any) -> Any:  # noqa: N802
        return self.pb.ActivateAccountResponse(
            user=_envelope(self.pb, await self._accounts.activate(request.activation_token))
        )

    @_translated
    async def ChangeAccountEmail(self, request: Any, context: Any) -> Any:  # noqa: N802
        envelope = await self._accounts.change_email(request.login, request.password, request.email)
        return self.pb.ChangeAccountEmailResponse(user=_envelope(self.pb, envelope))

    @_translated
    async def ResetAccountPassword(self, request: Any, context: Any) -> Any:  # noqa: N802
        envelope = await self._accounts.reset_password(ResetPasswordRequest(login=request.login, email=request.email))
        return self.pb.ResetAccountPasswordResponse(user=_envelope(self.pb, envelope))

    @_translated
    async def ChangeAccountPassword(self, request: Any, context: Any) -> Any:  # noqa: N802
        change = ChangePasswordRequest(
            login=request.login,
            token=request.token.value if request.HasField("token") else None,
            old_password=request.old_password,
            new_password=request.new_password,
        )
        return self.pb.ChangeAccountPasswordResponse(
            user=_envelope(self.pb, await self._accounts.change_password_by_token(change))
        )

    @_translated
    async def UpdateAccount(self, request: Any, context: Any) -> Any:  # noqa: N802
        current = await self._accounts.authenticate(request.token)
        if current is None:
            raise DmError(401, "User must be authenticated")
        data = request.user_data

        def value(field: str) -> Optional[Any]:
            return getattr(data, field).value if data.HasField(field) else None

        rating_disabled = value("rating_disabled")
        settings = None
        if data.HasField("user_settings"):
            paging = data.user_settings.paging_settings
            settings = SettingsUpdate(
                color_schema=self.pb.ColorSchema.Name(data.user_settings.color_schema),
                nanny_greetings_message=data.user_settings.nanny_greetings_message or None,
                paging=PagingSettings(
                    posts_per_page=paging.posts_per_page,
                    comments_per_page=paging.comments_per_page,
                    topics_per_page=paging.topics_per_page,
                    messages_per_page=paging.messages_per_page,
                    entities_per_page=paging.entities_per_page,
                )
                if data.user_settings.HasField("paging_settings")
                else None,
            )
        update = UserUpdate(
            status=value("status"),
            rating=None if rating_disabled is None else {"enabled": not rating_disabled},
            name=value("name"),
            location=value("location"),
            icq=value("icq"),
            skype=value("skype"),
            info=value("info"),
            settings=settings,
        )
        details = await self._community.update(str(current.Login), update, current)
        return self.pb.UpdateAccountResponse(user=_details_envelope(self.pb, Envelope[UserDetails](resource=details)))

    async def RegisterAccountClientStream(  # noqa: N802
        self, request_iterator: AsyncIterator[Any], context: Any
    ) -> Any:
        results = []
        async for request in request_iterator:
            registration = Registration(login=request.login, email=request.email, password=request.password)
            try:
                results.append(
                    self.pb.RegisterAccountClientStreamResponse.Result(
                        login=request.login, id=await self._accounts.register(registration)
                    )
                )
            except Exception as exc:  # noqa: BLE001 - dm reports every failure in the stream
                results.append(self.pb.RegisterAccountClientStreamResponse.Result(login=request.login, error=str(exc)))
        return self.pb.RegisterAccountClientStreamResponse(results=results)

    async def GetAccountsServerStream(self, request: Any, context: Any) -> AsyncIterator[Any]:  # noqa: N802
        for user in await self._community.all_users():
            yield _user(self.pb, user)

    async def GetAccountsByLoginDuplexStream(  # noqa: N802
        self, request_iterator: AsyncIterator[Any], context: Any
    ) -> AsyncIterator[Any]:
        async for request in request_iterator:
            try:
                user = await self._community.user(request.login)
                yield self.pb.GetAccountsByLoginResponse(login=request.login, user=_user(self.pb, user))
            except Exception as exc:  # noqa: BLE001 - dm reports every failure in the stream
                yield self.pb.GetAccountsByLoginResponse(login=request.login, error=str(exc))


class AccountGrpcService(_AccountGrpc, AccountServiceProxyServicer):  # type: ignore[misc]
    """`account_proxy.AccountServiceProxy` on the sandbox gRPC port."""

    pb = account_proxy_pb2


class DmAccountGrpcService(_AccountGrpc, account_pb2_grpc.AccountServiceServicer):  # type: ignore[misc]
    """dm's own `account.AccountService`, on the port dm's compose publishes as 5055."""

    pb = account_pb2
