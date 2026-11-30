import uuid
from datetime import datetime, timedelta, timezone

from nuke_di import Client

from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.db.pg.dm.orm_models import User as OrmUser
from application.services.account import mail
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    UnauthenticatedError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.repository.account_repository import AccountRepository
from application.services.account.repository.session_repository import SessionRepository
from application.services.account.schema import (
    ChangePasswordRequest,
    LoginCredentials,
    Registration,
    ResetPasswordRequest,
    UserDetailsEnvelope,
    UserEnvelope,
)
from application.services.account.security import decode_auth_token, encode_auth_token, hash_password, verify_password
from application.services.community.settings import UserSettingsRepository
from application.services.dm.events import Event
from application.services.dm.users import to_user, to_user_details

TOKEN_TYPE_ACTIVATION = 0
TOKEN_TYPE_PASSWORD_CHANGE = 1

_EMPTY = "Empty"
_SHORT = "Short"
_LONG = "Long"
_TAKEN = "Taken"
_INVALID = "Invalid"

PERSISTENT_SESSION_LIFETIME = timedelta(days=30)
NON_PERSISTENT_SESSION_LIFETIME = timedelta(days=1)
SLIDING_REFRESH_WINDOW = timedelta(minutes=20)

ACCESS_POLICY_FULL_BAN = 1 << 2  # dm's AccessPolicy.FullBan: the flags are 1<<0, 1<<2, 1<<3, ..., not sequential


def _is_valid_email(value: str) -> bool:
    # As permissive as dm's FluentValidation `.EmailAddress()`, not RFC 5322
    return "@" in value and "." in value.split("@")[-1] and not value.startswith("@")


def _envelope(user: OrmUser) -> UserEnvelope:
    return UserEnvelope(resource=to_user(user))


def _crop_middle(part: str) -> str:
    first = part[:2]
    last = part[-1] if part else ""
    return f"{first}..{last}"


def _obfuscate_email(email: str) -> str:
    # dm's `Obfuscate()`: crops the domain too, "a@b.com" -> "a..a@b..m"
    return "@".join(_crop_middle(part) for part in email.split("@"))


class AccountService(Client):
    def __init__(
        self,
        account_repository: AccountRepository,
        rabbit_client: RabbitClient,
        session_repository: SessionRepository,
        settings_repository: UserSettingsRepository,
    ) -> None:
        self._account_repository = account_repository
        self._rabbit_client = rabbit_client
        self._session_repository = session_repository
        self._settings_repository = settings_repository

    async def register(self, registration: Registration) -> str:
        """Register the user and return their id."""
        errors: dict[str, list[str]] = {}

        if not registration.login:
            errors["Login"] = [_EMPTY]
        elif len(registration.login) < 2:
            errors["Login"] = [_SHORT]
        elif len(registration.login) > 60:
            errors["Login"] = [_LONG]
        elif await self._account_repository.login_taken(registration.login):
            errors["Login"] = [_TAKEN]

        if not registration.email:
            errors.setdefault("Email", []).append(_EMPTY)
        elif len(registration.email) > 100:
            errors.setdefault("Email", []).append(_LONG)
        elif not _is_valid_email(registration.email):
            errors.setdefault("Email", []).append(_INVALID)
        elif await self._account_repository.email_taken(registration.email):
            errors.setdefault("Email", []).append(_TAKEN)

        if not registration.password:
            errors.setdefault("Password", []).append(_EMPTY)
        elif len(registration.password) < 6:
            errors.setdefault("Password", []).append(_SHORT)

        if errors:
            raise ValidationFailedError(errors)
        assert registration.login and registration.email and registration.password

        user = await self._account_repository.create_user(
            login=registration.login,
            email=registration.email,
            password_hash=hash_password(registration.password),
        )
        token = await self._account_repository.create_token(
            user.UserId,  # type: ignore[arg-type]
            token_type=TOKEN_TYPE_ACTIVATION,
        )

        await self._rabbit_client.publish(
            "dm.mail.sending",
            "",
            mail.build_activation_email(registration.login, registration.email, str(token.TokenId)),
        )
        await self._rabbit_client.publish_event(Event.NEW_USER.routing_key, Event.NEW_USER.type, str(user.UserId))
        return str(user.UserId)

    async def activate(self, token: str) -> UserEnvelope:
        try:
            token_uuid = uuid.UUID(token)
        except ValueError as exc:
            raise ActivationTokenInvalidError() from exc

        found = await self._account_repository.find_valid_token(
            token_uuid,
            token_type=TOKEN_TYPE_ACTIVATION,
            created_since=datetime.now(timezone.utc) - timedelta(days=2),
        )
        if found is None:
            raise ActivationTokenInvalidError()

        await self._account_repository.mark_activated(found.UserId)  # type: ignore[arg-type]
        await self._account_repository.mark_token_removed(found.TokenId)  # type: ignore[arg-type]
        await self._rabbit_client.publish_event(
            Event.ACTIVATED_USER.routing_key, Event.ACTIVATED_USER.type, str(found.UserId)
        )

        user = await self._account_repository.get_by_id(found.UserId)  # type: ignore[arg-type]
        assert user is not None
        return _envelope(user)

    async def login_credentials_check(self, login: str, password: str) -> OrmUser:
        """Check in dm's order: not found -> inactive -> removed -> banned -> wrong password."""
        user = await self._account_repository.get_by_login(login)
        if user is None:
            raise WrongCredentialsError(
                field="login",
                message="There are no users found with this login. Maybe there was a typo?",
            )
        if not user.Activated:
            raise ForbiddenError("User is inactive. Address the technical support for more details")
        if user.IsRemoved:
            raise ForbiddenError("User is removed. Address the technical support for more details")
        if user.AccessPolicy & ACCESS_POLICY_FULL_BAN:
            raise ForbiddenError("User is banned. Address the technical support for more details")
        if not verify_password(password, user.PasswordHash):  # type: ignore[arg-type]
            raise WrongCredentialsError(
                field="login",
                message="The password is incorrect. Did you forget to switch the keyboard?",
            )
        return user

    async def login(self, credentials: LoginCredentials) -> tuple[UserEnvelope, str]:
        user = await self.login_credentials_check(credentials.login or "", credentials.password or "")

        session_id = str(uuid.uuid4())
        lifetime = PERSISTENT_SESSION_LIFETIME if credentials.remember_me else NON_PERSISTENT_SESSION_LIFETIME
        expiration = datetime.now(timezone.utc) + lifetime
        await self._session_repository.add_session(
            str(user.UserId), session_id, expiration, persistent=credentials.remember_me
        )

        await self._account_repository.touch(user.UserId)  # type: ignore[arg-type]
        token = encode_auth_token(str(user.UserId), session_id)
        envelope = _envelope(user)
        return envelope, token

    async def _require_session(self, auth_token: str) -> tuple[str, str]:
        decoded = decode_auth_token(auth_token)
        if decoded is None:
            raise UnauthenticatedError()
        user_id, session_id = decoded
        session = await self._session_repository.find_session(user_id, session_id)
        if session is None:
            raise UnauthenticatedError()

        if not session["persistent"] and session["expiration_date"] < datetime.now(timezone.utc):
            # An expired non-persistent session is removed, as in dm
            await self._session_repository.remove_session(user_id, session_id)
            raise UnauthenticatedError()

        await self._session_repository.refresh_session_if_near_expiry(
            user_id,
            session_id,
            near_expiry_window=SLIDING_REFRESH_WINDOW,
            # dm extends from the session's own expiration, not from now
            new_expiration=session["expiration_date"] + SLIDING_REFRESH_WINDOW,
        )
        return user_id, session_id

    async def logout(self, auth_token: str) -> None:
        decoded = decode_auth_token(auth_token)
        if decoded is None:
            raise UnauthenticatedError()
        user_id, session_id = decoded
        await self._session_repository.remove_session(user_id, session_id)

    async def logout_all(self, auth_token: str) -> None:
        user_id, session_id = await self._require_session(auth_token)
        await self._session_repository.remove_sessions_except(user_id, session_id)

    async def get_current(self, auth_token: str) -> UserDetailsEnvelope:
        user = await self.authenticate(auth_token)
        if user is None:
            raise UnauthenticatedError()
        return UserDetailsEnvelope(resource=to_user_details(user, await self._settings_repository.get(user.UserId)))

    async def authenticate(self, auth_token: str | None) -> OrmUser | None:
        """The user of a valid session, or None: dm treats a bad token as a guest."""
        if not auth_token:
            return None
        try:
            user_id, _ = await self._require_session(auth_token)
        except UnauthenticatedError:
            return None
        await self._account_repository.touch(uuid.UUID(user_id))
        return await self._account_repository.get_by_id(uuid.UUID(user_id))

    async def reset_password(self, request: ResetPasswordRequest) -> UserEnvelope:
        if not request.login:
            raise ValidationFailedError({"Login": ["Empty"]})
        user = await self._account_repository.get_by_login(request.login)
        if user is None:
            raise ValidationFailedError({"Login": ["Invalid"]})
        if not request.email:
            raise ValidationFailedError({"Email": ["Empty"]})
        if request.email.lower() != user.Email.lower():  # type: ignore[union-attr]
            raise ValidationFailedError({"Email": ["Invalid"]})

        token = await self._account_repository.create_token(user.UserId, token_type=TOKEN_TYPE_PASSWORD_CHANGE)  # type: ignore[arg-type]
        await self._rabbit_client.publish(
            "dm.mail.sending",
            "",
            mail.build_reset_email(user.Login, user.Email, str(token.TokenId)),  # type: ignore[arg-type]
        )
        return UserEnvelope(resource=to_user(user), metadata={"email": _obfuscate_email(user.Email)})  # type: ignore[arg-type]

    async def change_password_by_token(self, request: ChangePasswordRequest) -> UserEnvelope:
        # Unlike the authenticated change, a reset by token keeps the user's sessions, as in dm
        if not request.token:
            raise ValidationFailedError({"Token": ["Empty"]})
        try:
            token_uuid = uuid.UUID(request.token)
        except ValueError:
            raise ValidationFailedError({"Token": ["Invalid"]}) from None
        if not request.new_password or len(request.new_password) < 6:
            raise ValidationFailedError({"NewPassword": ["Empty" if not request.new_password else "Short"]})

        found = await self._account_repository.find_valid_token(
            token_uuid,
            token_type=TOKEN_TYPE_PASSWORD_CHANGE,
            created_since=datetime.now(timezone.utc) - timedelta(days=1),
        )
        if found is None:
            raise ValidationFailedError({"Token": ["Invalid"]})

        await self._account_repository.set_password(found.UserId, hash_password(request.new_password))  # type: ignore[arg-type]
        await self._account_repository.mark_token_removed(found.TokenId)  # type: ignore[arg-type]

        user = await self._account_repository.get_by_id(found.UserId)  # type: ignore[arg-type]
        assert user is not None
        return _envelope(user)

    async def change_password_authenticated(self, auth_token: str, request: ChangePasswordRequest) -> UserEnvelope:
        # `request.login` is ignored: the user comes from the session
        if not request.old_password:
            raise ValidationFailedError({"OldPassword": ["Empty"]})
        if not request.new_password or len(request.new_password) < 6:
            raise ValidationFailedError({"NewPassword": ["Empty" if not request.new_password else "Short"]})

        user_id, session_id = await self._require_session(auth_token)
        user = await self._account_repository.get_by_id(uuid.UUID(user_id))
        assert user is not None
        if not verify_password(request.old_password, user.PasswordHash):  # type: ignore[arg-type]
            raise ValidationFailedError({"OldPassword": ["Invalid"]})

        await self._account_repository.set_password(user.UserId, hash_password(request.new_password))  # type: ignore[arg-type]
        # dm logs the user out everywhere but the current session
        await self._session_repository.remove_sessions_except(user_id, session_id)
        return _envelope(user)

    async def change_email(self, login: str | None, password: str | None, new_email: str | None) -> UserEnvelope:
        if not login:
            raise ValidationFailedError({"Login": ["Empty"]})
        user = await self._account_repository.get_by_login(login)
        if user is None:
            raise ValidationFailedError({"Login": ["Invalid"]})
        if not password:
            raise ValidationFailedError({"Password": ["Empty"]})
        if not verify_password(password, user.PasswordHash):  # type: ignore[arg-type]
            raise ValidationFailedError({"Password": ["Invalid"]})
        if not new_email:
            raise ValidationFailedError({"Email": ["Empty"]})
        if not _is_valid_email(new_email):
            raise ValidationFailedError({"Email": ["Invalid"]})

        await self._account_repository.set_email_and_deactivate(user.UserId, new_email)  # type: ignore[arg-type]
        token = await self._account_repository.create_token(user.UserId, token_type=TOKEN_TYPE_ACTIVATION)  # type: ignore[arg-type]
        await self._rabbit_client.publish(
            "dm.mail.sending",
            "",
            mail.build_activation_email(user.Login, new_email, str(token.TokenId)),  # type: ignore[arg-type]
        )

        refreshed = await self._account_repository.get_by_id(user.UserId)  # type: ignore[arg-type]
        assert refreshed is not None
        return _envelope(refreshed)
