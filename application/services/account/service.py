import uuid
from datetime import datetime, timedelta, timezone

from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.brokers.rabbit.producer import RabbitClient
from application.di.types import NotSingletonClient
from application.services.account import mail
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ValidationFailedError,
)
from application.services.account.repository.account_repository import AccountRepository
from application.services.account.schema import Registration, User, UserEnvelope
from application.services.account.security import hash_password

TOKEN_TYPE_ACTIVATION = 0
TOKEN_TYPE_PASSWORD_CHANGE = 1

_EMPTY = "Empty"
_SHORT = "Short"
_LONG = "Long"
_TAKEN = "Taken"
_INVALID = "Invalid"


def _is_valid_email(value: str) -> bool:
    # Deliberately simple: dm's own validator is FluentValidation's built-in `.EmailAddress()`,
    # which is itself just a permissive regex, not a full RFC-5322 parser. Matching "permissive"
    # matters more here than matching exactly which edge cases it accepts.
    return "@" in value and "." in value.split("@")[-1] and not value.startswith("@")


class AccountService(NotSingletonClient):
    def __init__(
        self,
        account_repository: AccountRepository,
        rabbit_client: RabbitClient,
        kafka_producer: KafkaProducer,
    ) -> None:
        self._account_repository = account_repository
        self._rabbit_client = rabbit_client
        self._kafka_producer = kafka_producer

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
