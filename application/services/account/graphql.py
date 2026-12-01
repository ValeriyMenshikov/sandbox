"""dm's GraphQL API (HotChocolate, `/graphql`): the account queries, mutations and the login subscription.

The access token is an `accessToken` argument, as in dm: GraphQL does not read the `X-Dm-Auth-Token` header.
Types are named the way HotChocolate names dm's C# types; the SDL is in `docs/contracts/graphql-schema.graphql`.
"""

import asyncio
import enum
import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any, NewType, Optional, TypeVar

import strawberry
from nuke_di.fastapi import ClientRoute
from strawberry.extensions import SchemaExtension
from strawberry.fastapi import BaseContext, GraphQLRouter
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from application.services.account.exceptions import UnauthenticatedError
from application.services.account.schema import (
    ChangePasswordRequest,
    LoginCredentials,
    Registration,
    ResetPasswordRequest,
)
from application.services.account.service import AccountService
from application.services.community.service import CommunityService, SettingsUpdate, UserUpdate
from application.services.dm import users as dm_users
from application.services.dm.models import Envelope as DmEnvelope
from application.services.dm.problems import DmError, DmValidationError

T = TypeVar("T")

# HotChocolate maps C# `object` to the `Any` scalar
AnyValue = NewType("AnyValue", object)


@strawberry.enum
class UserRole(enum.Enum):
    GUEST = "Guest"
    PLAYER = "Player"
    ADMINISTRATOR = "Administrator"
    NANNY_MODERATOR = "NannyModerator"
    REGULAR_MODERATOR = "RegularModerator"
    SENIOR_MODERATOR = "SeniorModerator"


@strawberry.enum
class ColorSchema(enum.Enum):
    MODERN = "Modern"
    PALE = "Pale"
    CLASSIC = "Classic"
    CLASSIC_PALE = "ClassicPale"
    NIGHT = "Night"


@strawberry.enum
class BbParseMode(enum.Enum):
    COMMON = "Common"
    INFO = "Info"
    POST = "Post"
    CHAT = "Chat"


@strawberry.enum
class MutationResult(enum.Enum):
    OK = "Ok"


@strawberry.type
class Rating:
    enabled: bool
    quality: int
    quantity: int


@strawberry.type
class InfoBbText:
    value: Optional[str]
    parse_mode: BbParseMode


@strawberry.type
class PagingSettings:
    posts_per_page: int
    comments_per_page: int
    topics_per_page: int
    messages_per_page: int
    entities_per_page: int


@strawberry.type
class UserSettings:
    color_schema: ColorSchema
    nanny_greetings_message: Optional[str]
    paging: Optional[PagingSettings]


@strawberry.type
class User:
    login: Optional[str]
    roles: Optional[list[UserRole]]
    medium_picture_url: Optional[str]
    small_picture_url: Optional[str]
    status: Optional[str]
    rating: Optional[Rating]
    online: Optional[datetime]
    name: Optional[str]
    location: Optional[str]
    registration: Optional[datetime]


@strawberry.type
class UserDetails(User):
    icq: Optional[str]
    skype: Optional[str]
    original_picture_url: Optional[str]
    info: Optional[InfoBbText]
    settings: Optional[UserSettings]


# HotChocolate names `Envelope<User>` after its argument
@strawberry.type
class UserEnvelope:
    resource: Optional[User]
    metadata: Optional[AnyValue]


@strawberry.type
class UserDetailsEnvelope:
    resource: Optional[UserDetails]
    metadata: Optional[AnyValue]


@strawberry.type
class PagingResult:
    total_pages_count: int
    total_entities_count: int
    current_page: int
    page_size: int
    entity_number: int


@strawberry.type
class AccountsResponse:
    users: Optional[list[User]]
    paging: Optional[PagingResult]


@strawberry.type
class AccountRegisterResponse:
    id: uuid.UUID
    login: Optional[str]


@strawberry.type
class AccountLoginResponse:
    token: Optional[str]
    user: Optional[UserEnvelope]


@strawberry.type
class LoginEvent:
    login: Optional[str]
    timestamp: datetime


# Nullable fields default to UNSET: an omitted field is not an error in GraphQL, and UNSET prints no default
@strawberry.input
class RegistrationInput:
    login: Optional[str] = strawberry.UNSET
    email: Optional[str] = strawberry.UNSET
    password: Optional[str] = strawberry.UNSET


@strawberry.input
class LoginCredentialsInput:
    login: Optional[str] = strawberry.UNSET
    password: Optional[str] = strawberry.UNSET
    remember_me: bool = strawberry.UNSET  # required in the schema; the default only keeps the field order


@strawberry.input
class ChangeEmailInput:
    login: Optional[str] = strawberry.UNSET
    password: Optional[str] = strawberry.UNSET
    email: Optional[str] = strawberry.UNSET


@strawberry.input
class ResetPasswordInput:
    login: Optional[str] = strawberry.UNSET
    email: Optional[str] = strawberry.UNSET


@strawberry.input
class ChangePasswordInput:
    login: Optional[str] = strawberry.UNSET
    token: Optional[uuid.UUID] = strawberry.UNSET
    old_password: Optional[str] = strawberry.UNSET
    new_password: Optional[str] = strawberry.UNSET


@strawberry.input
class PagingQueryInput:
    skip: Optional[int] = strawberry.UNSET
    number: Optional[int] = strawberry.UNSET
    size: Optional[int] = strawberry.UNSET


@strawberry.input
class PagingSettingsInput:
    posts_per_page: int
    comments_per_page: int
    topics_per_page: int
    messages_per_page: int
    entities_per_page: int


@strawberry.input
class UserSettingsInput:
    color_schema: ColorSchema
    nanny_greetings_message: Optional[str] = strawberry.UNSET
    paging: Optional[PagingSettingsInput] = strawberry.UNSET


@strawberry.input
class UpdateUserInput:
    login: Optional[str] = strawberry.UNSET
    status: Optional[str] = strawberry.UNSET
    rating_disabled: Optional[bool] = strawberry.UNSET
    name: Optional[str] = strawberry.UNSET
    location: Optional[str] = strawberry.UNSET
    icq: Optional[str] = strawberry.UNSET
    skype: Optional[str] = strawberry.UNSET
    info: Optional[str] = strawberry.UNSET
    settings: Optional[UserSettingsInput] = strawberry.UNSET


def _set(value: T) -> Optional[T]:
    """None for an omitted (UNSET) nullable argument."""
    return None if value is strawberry.UNSET else value


class LoginEvents:
    """HotChocolate's in-memory topic `UserLogin`: every subscriber of this process gets every event."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[LoginEvent]] = set()

    def publish(self, event: LoginEvent) -> None:
        for queue in self._subscribers:
            queue.put_nowait(event)

    async def subscribe(self) -> AsyncGenerator[LoginEvent, None]:
        queue: asyncio.Queue[LoginEvent] = asyncio.Queue()
        self._subscribers.add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self._subscribers.discard(queue)


login_events = LoginEvents()


class Context(BaseContext):
    def __init__(self, accounts: AccountService, community: CommunityService) -> None:
        super().__init__()
        self.accounts = accounts
        self.community = community


def get_context(accounts: AccountService, community: CommunityService) -> Context:
    # A dependency of the router: its route class (nuke-di's ClientRoute) fills the clients by type hint
    return Context(accounts, community)


Ctx = Info[Context, Any]


class DmErrorMessages(SchemaExtension):
    """dm's ExceptionFilter: the error message is the exception message; a validation one lists the failures."""

    def on_execute(self) -> Any:
        yield
        result = self.execution_context.result
        for error in (result.errors or []) if result is not None else []:
            exc = error.original_error
            if isinstance(exc, DmValidationError):
                failures = "".join(f"\n -- {key}: {m}" for key, messages in exc.errors.items() for m in messages)
                error.message = f"Validation failed: {failures}"
            elif isinstance(exc, DmError):
                error.message = exc.title


def _token(access_token: Optional[str]) -> str:
    if not access_token or access_token is strawberry.UNSET:
        raise UnauthenticatedError()
    return access_token


def _user_fields(user: dm_users.User) -> dict[str, Any]:
    return {
        "login": user.login,
        "roles": [UserRole(role) for role in user.roles],
        "medium_picture_url": user.medium_picture_url,
        "small_picture_url": user.small_picture_url,
        "status": user.status,
        "rating": Rating(enabled=user.rating.enabled, quality=user.rating.quality, quantity=user.rating.quantity),
        "online": user.online,
        "name": user.name,
        "location": user.location,
        "registration": user.registration,
    }


def _user(user: dm_users.User) -> User:
    return User(**_user_fields(user))


def _details(user: dm_users.UserDetails) -> UserDetails:
    paging = user.settings.paging
    return UserDetails(
        **_user_fields(user),
        icq=user.icq,
        skype=user.skype,
        original_picture_url=user.original_picture_url,
        info=None if user.info is None else InfoBbText(value=user.info, parse_mode=BbParseMode.INFO),
        settings=UserSettings(
            color_schema=ColorSchema(user.settings.color_schema),
            nanny_greetings_message=user.settings.nanny_greetings_message,
            paging=PagingSettings(
                posts_per_page=paging.posts_per_page,
                comments_per_page=paging.comments_per_page,
                topics_per_page=paging.topics_per_page,
                messages_per_page=paging.messages_per_page,
                entities_per_page=paging.entities_per_page,
            ),
        ),
    )


def _envelope(envelope: DmEnvelope[dm_users.User]) -> UserEnvelope:
    return UserEnvelope(resource=_user(envelope.resource), metadata=envelope.metadata)


def _details_envelope(envelope: DmEnvelope[dm_users.UserDetails]) -> UserDetailsEnvelope:
    return UserDetailsEnvelope(resource=_details(envelope.resource), metadata=envelope.metadata)


def _update(data: Optional[UpdateUserInput]) -> UserUpdate:
    if data is None:
        return UserUpdate()
    settings = None
    if (given := _set(data.settings)) is not None:
        paging = _set(given.paging)
        settings = SettingsUpdate(
            color_schema=given.color_schema.value,
            nanny_greetings_message=_set(given.nanny_greetings_message),
            paging=None
            if paging is None
            else dm_users.PagingSettings(
                posts_per_page=paging.posts_per_page,
                comments_per_page=paging.comments_per_page,
                topics_per_page=paging.topics_per_page,
                messages_per_page=paging.messages_per_page,
                entities_per_page=paging.entities_per_page,
            ),
        )
    rating_disabled = _set(data.rating_disabled)
    return UserUpdate(
        status=_set(data.status),
        rating=None if rating_disabled is None else {"enabled": not rating_disabled},
        name=_set(data.name),
        location=_set(data.location),
        icq=_set(data.icq),
        skype=_set(data.skype),
        info=_set(data.info),
        settings=settings,
    )


@strawberry.type
class Query:
    @strawberry.field
    async def account_current(
        self, info: Ctx, access_token: Optional[str] = strawberry.UNSET
    ) -> Optional[UserDetailsEnvelope]:
        return _details_envelope(await info.context.accounts.get_current(_token(access_token)))

    @strawberry.field
    async def accounts(
        self, info: Ctx, with_inactive: bool, paging: Optional[PagingQueryInput] = strawberry.UNSET
    ) -> Optional[AccountsResponse]:
        query = _set(paging) or PagingQueryInput()
        users, result = await info.context.community.users(
            with_inactive, _set(query.skip), _set(query.number), _set(query.size)
        )
        return AccountsResponse(
            users=[_user(user) for user in users],
            paging=PagingResult(
                total_pages_count=result.pages,
                total_entities_count=result.total,
                current_page=result.current,
                page_size=result.size,
                entity_number=result.number,
            ),
        )


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def register_account(
        self, info: Ctx, registration: Optional[RegistrationInput] = strawberry.UNSET
    ) -> Optional[AccountRegisterResponse]:
        given = _set(registration) or RegistrationInput()
        request = Registration(login=_set(given.login), email=_set(given.email), password=_set(given.password))
        user_id = await info.context.accounts.register(request)
        return AccountRegisterResponse(id=uuid.UUID(user_id), login=request.login)

    @strawberry.mutation
    async def activate_account(self, info: Ctx, activation_token: uuid.UUID) -> Optional[UserEnvelope]:
        return _envelope(await info.context.accounts.activate(str(activation_token)))

    @strawberry.mutation
    async def change_account_email(
        self, info: Ctx, change_email: Optional[ChangeEmailInput] = strawberry.UNSET
    ) -> Optional[UserEnvelope]:
        given = _set(change_email) or ChangeEmailInput()
        envelope = await info.context.accounts.change_email(_set(given.login), _set(given.password), _set(given.email))
        return _envelope(envelope)

    @strawberry.mutation
    async def reset_account_password(
        self, info: Ctx, reset_password: Optional[ResetPasswordInput] = strawberry.UNSET
    ) -> Optional[UserEnvelope]:
        given = _set(reset_password) or ResetPasswordInput()
        request = ResetPasswordRequest(login=_set(given.login), email=_set(given.email))
        return _envelope(await info.context.accounts.reset_password(request))

    @strawberry.mutation
    async def change_account_password(
        self, info: Ctx, change_password: Optional[ChangePasswordInput] = strawberry.UNSET
    ) -> Optional[UserEnvelope]:
        given = _set(change_password) or ChangePasswordInput()
        token = _set(given.token)
        request = ChangePasswordRequest(
            login=_set(given.login),
            token=None if token is None else str(token),
            old_password=_set(given.old_password),
            new_password=_set(given.new_password),
        )
        return _envelope(await info.context.accounts.change_password_by_token(request))

    @strawberry.mutation
    async def update_account(
        self,
        info: Ctx,
        access_token: Optional[str] = strawberry.UNSET,
        user_data: Optional[UpdateUserInput] = strawberry.UNSET,
    ) -> Optional[UserDetailsEnvelope]:
        current = await info.context.accounts.authenticate(_set(access_token))
        if current is None:
            raise UnauthenticatedError()
        details = await info.context.community.update(str(current.Login), _update(_set(user_data)), current)
        return _details_envelope(DmEnvelope[dm_users.UserDetails](resource=details))

    @strawberry.mutation
    async def login_account(
        self, info: Ctx, login: Optional[LoginCredentialsInput] = strawberry.UNSET
    ) -> Optional[AccountLoginResponse]:
        given = _set(login) or LoginCredentialsInput(remember_me=False)
        credentials = LoginCredentials(
            login=_set(given.login), password=_set(given.password), remember_me=given.remember_me
        )
        envelope, token = await info.context.accounts.login(credentials)
        login_events.publish(LoginEvent(login=envelope.resource.login, timestamp=datetime.now(timezone.utc)))
        return AccountLoginResponse(token=token, user=_envelope(envelope))

    @strawberry.mutation
    async def logout_account(self, info: Ctx, access_token: Optional[str] = strawberry.UNSET) -> MutationResult:
        await info.context.accounts.logout(_token(access_token))
        return MutationResult.OK

    @strawberry.mutation
    async def logout_all_account(self, info: Ctx, access_token: Optional[str] = strawberry.UNSET) -> MutationResult:
        await info.context.accounts.logout_all(_token(access_token))
        return MutationResult.OK


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def user_login(self) -> AsyncGenerator[Optional[LoginEvent], None]:
        async for event in login_events.subscribe():
            yield event


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
    extensions=[DmErrorMessages],
    config=StrawberryConfig(
        scalar_map={AnyValue: strawberry.scalar(name="Any", serialize=lambda v: v, parse_value=lambda v: v)}
    ),
)

# `/graphql` with GraphiQL; the ClientRoute route class fills the clients of `get_context`
graphql_router = GraphQLRouter(schema, context_getter=get_context, graphql_ide="graphiql", route_class=ClientRoute)
