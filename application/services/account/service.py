import uuid
from datetime import datetime, timedelta, timezone

from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.brokers.rabbit.producer import RabbitClient
from application.clients.db.pg.dm.orm_models import User as OrmUser
from application.di.types import NotSingletonClient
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
    User,
    UserEnvelope,
)
from application.services.account.security import decode_auth_token, encode_auth_token, hash_password, verify_password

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

ACCESS_POLICY_FULL_BAN = 1 << 2  # matches dm's AccessPolicy.FullBan flag value exactly (verified
# against Services/DM.Services.Core/Dto/Enums/AccessPolicy.cs: NotSpecified=0, DemocraticBan=1<<0,
# FullBan=1<<2, ChatBan=1<<3, RestrictContentEditing=1<<4 -- NOT a sequential 1,2,3,4 assignment)


def _is_valid_email(value: str) -> bool:
    # Deliberately simple: dm's own validator is FluentValidation's built-in `.EmailAddress()`,
    # which is itself just a permissive regex, not a full RFC-5322 parser. Matching "permissive"
    # matters more here than matching exactly which edge cases it accepts.
    return "@" in value and "." in value.split("@")[-1] and not value.startswith("@")


def _crop_middle(part: str) -> str:
    first = part[:2]
    last = part[-1] if part else ""
    return f"{first}..{last}"


def _obfuscate_email(email: str) -> str:
    # Byte-for-byte port of dm's `Obfuscate()` extension method
    # (Services/DM.Services.Mail.Sender/AddressObfuscationExtensions.cs): crops EACH `@`-part
    # (local AND domain) to `firstTwoChars + ".." + lastChar`. "a@b.com" -> "a..a@b..m". This is
    # NOT the same as only masking the local part -- the domain gets cropped too.
    return "@".join(_crop_middle(part) for part in email.split("@"))


class AccountService(NotSingletonClient):
    def __init__(
        self,
        account_repository: AccountRepository,
        rabbit_client: RabbitClient,
        kafka_producer: KafkaProducer,
        session_repository: SessionRepository,
    ) -> None:
        self._account_repository = account_repository
        self._rabbit_client = rabbit_client
        self._kafka_producer = kafka_producer
        self._session_repository = session_repository

    async def register(self, registration: Registration) -> None:
        errors: dict[str, list[str]] = {}

        if not registration.login:
            errors["login"] = [_EMPTY]
        elif len(registration.login) < 2:
            errors["login"] = [_SHORT]
        elif len(registration.login) > 60:
            errors["login"] = [_LONG]
        elif await self._account_repository.login_taken(registration.login):
            errors["login"] = [_TAKEN]

        if not registration.email:
            errors.setdefault("email", []).append(_EMPTY)
        elif len(registration.email) > 100:
            errors.setdefault("email", []).append(_LONG)
        elif not _is_valid_email(registration.email):
            errors.setdefault("email", []).append(_INVALID)
        elif await self._account_repository.email_taken(registration.email):
            errors.setdefault("email", []).append(_TAKEN)

        if not registration.password:
            errors.setdefault("password", []).append(_EMPTY)
        elif len(registration.password) < 6:
            errors.setdefault("password", []).append(_SHORT)

        if errors:
            raise ValidationFailedError(errors)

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
        await self._kafka_producer.send(
            topic="register-events",
            message={"login": registration.login, "email": registration.email},
        )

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

        user = await self._account_repository.get_by_id(found.UserId)  # type: ignore[arg-type]
        assert user is not None
        return UserEnvelope(
            resource=User(
                user_id=str(user.UserId),
                login=user.Login,  # type: ignore[arg-type]
                email=user.Email,  # type: ignore[arg-type]
                activated=user.Activated,  # type: ignore[arg-type]
            )
        )

    async def login_credentials_check(self, login: str, password: str) -> OrmUser:
        """Raises WrongCredentialsError/ForbiddenError; returns the matched user on success.

        Split out from `login()` so it's independently testable against the exact dm error
        ordering: not-found -> inactive -> removed -> banned -> wrong-password.
        """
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
        user = await self.login_credentials_check(credentials.login, credentials.password)

        session_id = str(uuid.uuid4())
        lifetime = PERSISTENT_SESSION_LIFETIME if credentials.remember_me else NON_PERSISTENT_SESSION_LIFETIME
        expiration = datetime.now(timezone.utc) + lifetime
        await self._session_repository.add_session(
            str(user.UserId), session_id, expiration, persistent=credentials.remember_me
        )

        token = encode_auth_token(str(user.UserId), session_id)
        envelope = UserEnvelope(
            resource=User(
                user_id=str(user.UserId),
                login=user.Login,  # type: ignore[arg-type]
                email=user.Email,  # type: ignore[arg-type]
                activated=user.Activated,  # type: ignore[arg-type]
            )
        )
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
            # Matches dm's AuthenticationService.Authenticate(authToken): a non-persistent
            # session past its ExpirationDate is dead, not just "not found yet" -- reject it
            # AND clean it up rather than leaving it to rot in Mongo forever.
            await self._session_repository.remove_session(user_id, session_id)
            raise UnauthenticatedError()

        await self._session_repository.refresh_session_if_near_expiry(
            user_id,
            session_id,
            near_expiry_window=SLIDING_REFRESH_WINDOW,
            # Extend from the session's OWN expiration, not from "now" -- dm's sliding refresh
            # is `session.ExpirationDate + sessionRefreshDelta` (AuthenticationService.cs:120),
            # a 20-minute nudge, not a fresh full-length window.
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

    async def get_current(self, auth_token: str) -> UserEnvelope:
        user_id, _ = await self._require_session(auth_token)
        user = await self._account_repository.get_by_id(uuid.UUID(user_id))
        assert user is not None
        return UserEnvelope(
            resource=User(
                user_id=str(user.UserId),
                login=user.Login,  # type: ignore[arg-type]
                email=user.Email,  # type: ignore[arg-type]
                activated=user.Activated,  # type: ignore[arg-type]
            )
        )

    async def reset_password(self, request: ResetPasswordRequest) -> UserEnvelope:
        if not request.login:
            raise ValidationFailedError({"login": ["Empty"]})
        user = await self._account_repository.get_by_login(request.login)
        if user is None:
            raise ValidationFailedError({"login": ["Invalid"]})
        if not request.email:
            raise ValidationFailedError({"email": ["Empty"]})
        if request.email.lower() != user.Email.lower():  # type: ignore[union-attr]
            raise ValidationFailedError({"email": ["Invalid"]})

        token = await self._account_repository.create_token(user.UserId, token_type=TOKEN_TYPE_PASSWORD_CHANGE)  # type: ignore[arg-type]
        await self._rabbit_client.publish(
            "dm.mail.sending",
            "",
            mail.build_reset_email(user.Login, user.Email, str(token.TokenId)),  # type: ignore[arg-type]
        )
        return UserEnvelope(
            resource=User(
                user_id=str(user.UserId),
                login=user.Login,  # type: ignore[arg-type]
                email=user.Email,  # type: ignore[arg-type]
                activated=user.Activated,  # type: ignore[arg-type]
            ),
            metadata={"email": _obfuscate_email(user.Email)},  # type: ignore[arg-type]
        )

    async def change_password_by_token(self, request: ChangePasswordRequest) -> UserEnvelope:
        # Deliberately does NOT touch `self._session_repository` -- see Review Focus note below.
        if not request.token:
            raise ValidationFailedError({"token": ["Empty"]})
        try:
            token_uuid = uuid.UUID(request.token)
        except ValueError:
            raise ValidationFailedError({"token": ["Invalid"]}) from None
        if not request.new_password or len(request.new_password) < 6:
            raise ValidationFailedError({"new_password": ["Empty" if not request.new_password else "Short"]})

        found = await self._account_repository.find_valid_token(
            token_uuid,
            token_type=TOKEN_TYPE_PASSWORD_CHANGE,
            created_since=datetime.now(timezone.utc) - timedelta(days=1),
        )
        if found is None:
            raise ValidationFailedError({"token": ["Invalid"]})

        await self._account_repository.set_password(found.UserId, hash_password(request.new_password))  # type: ignore[arg-type]
        await self._account_repository.mark_token_removed(found.TokenId)  # type: ignore[arg-type]

        user = await self._account_repository.get_by_id(found.UserId)  # type: ignore[arg-type]
        assert user is not None
        return UserEnvelope(
            resource=User(
                user_id=str(user.UserId),
                login=user.Login,  # type: ignore[arg-type]
                email=user.Email,  # type: ignore[arg-type]
                activated=user.Activated,  # type: ignore[arg-type]
            )
        )

    async def change_password_authenticated(self, auth_token: str, request: ChangePasswordRequest) -> UserEnvelope:
        # `request.login` is intentionally never read -- Review Focus item 3.
        if not request.old_password:
            raise ValidationFailedError({"old_password": ["Empty"]})
        if not request.new_password or len(request.new_password) < 6:
            raise ValidationFailedError({"new_password": ["Empty" if not request.new_password else "Short"]})

        user_id, session_id = await self._require_session(auth_token)
        user = await self._account_repository.get_by_id(uuid.UUID(user_id))
        assert user is not None
        if not verify_password(request.old_password, user.PasswordHash):  # type: ignore[arg-type]
            raise ValidationFailedError({"old_password": ["Invalid"]})

        await self._account_repository.set_password(user.UserId, hash_password(request.new_password))  # type: ignore[arg-type]
        # Matches dm: PasswordChangeService.Change() always calls
        # `authenticationService.LogoutElsewhere()` -- for an AUTHENTICATED request this keeps
        # only the current session and removes every other one (AuthenticationService.cs:153-163).
        # The unauthenticated token-reset flow above deliberately does NOT do this (see its note).
        await self._session_repository.remove_sessions_except(user_id, session_id)
        return UserEnvelope(
            resource=User(
                user_id=str(user.UserId),
                login=str(user.Login),  # type: ignore[arg-type]
                email=str(user.Email),  # type: ignore[arg-type]
                activated=bool(user.Activated),  # type: ignore[arg-type]
            )
        )

    async def change_email(self, login: str, password: str, new_email: str) -> UserEnvelope:
        if not login:
            raise ValidationFailedError({"login": ["Empty"]})
        user = await self._account_repository.get_by_login(login)
        if user is None:
            raise ValidationFailedError({"login": ["Invalid"]})
        if not password:
            raise ValidationFailedError({"password": ["Empty"]})
        if not verify_password(password, user.PasswordHash):  # type: ignore[arg-type]
            raise ValidationFailedError({"password": ["Invalid"]})
        if not new_email:
            raise ValidationFailedError({"email": ["Empty"]})
        if not _is_valid_email(new_email):
            raise ValidationFailedError({"email": ["Invalid"]})

        await self._account_repository.set_email_and_deactivate(user.UserId, new_email)  # type: ignore[arg-type]
        token = await self._account_repository.create_token(user.UserId, token_type=TOKEN_TYPE_ACTIVATION)  # type: ignore[arg-type]
        await self._rabbit_client.publish(
            "dm.mail.sending",
            "",
            mail.build_activation_email(user.Login, new_email, str(token.TokenId)),  # type: ignore[arg-type]
        )

        refreshed = await self._account_repository.get_by_id(user.UserId)  # type: ignore[arg-type]
        assert refreshed is not None
        return UserEnvelope(
            resource=User(
                user_id=str(refreshed.UserId),
                login=refreshed.Login,  # type: ignore[arg-type]
                email=refreshed.Email,  # type: ignore[arg-type]
                activated=refreshed.Activated,  # type: ignore[arg-type]
            )
        )
