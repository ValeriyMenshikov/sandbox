import asyncio
from unittest.mock import AsyncMock

import pytest

from application.services.account.exceptions import ValidationFailedError
from application.services.account.repository.account_repository import AccountRepository
from application.services.account.schema import Registration
from application.services.account.service import AccountService


def _service(account_repository: AsyncMock, rabbit_client: AsyncMock, kafka_producer: AsyncMock) -> AccountService:
    return AccountService(
        account_repository=account_repository,
        rabbit_client=rabbit_client,
        kafka_producer=kafka_producer,
        session_repository=AsyncMock(),
    )


def test_register_rejects_too_short_login() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.email_taken.return_value = False
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="a", email="a@b.invalid", password="longenough")))

    assert excinfo.value.errors == {"login": ["Short"]}


def test_register_rejects_too_short_password() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = False
    repo.email_taken.return_value = False
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="validlogin", email="a@b.invalid", password="short")))

    assert excinfo.value.errors == {"password": ["Short"]}


def test_register_rejects_taken_login() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = True
    repo.email_taken.return_value = False
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="takenlogin", email="a@b.invalid", password="longenough")))

    assert excinfo.value.errors == {"login": ["Taken"]}


def test_register_rejects_invalid_email_format() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = False
    service = _service(repo, AsyncMock(), AsyncMock())

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.register(Registration(login="validlogin", email="not-an-email", password="longenough")))

    assert excinfo.value.errors == {"email": ["Invalid"]}


def test_register_success_creates_user_publishes_mail_and_kafka_event() -> None:
    repo = AsyncMock(spec=AccountRepository)
    repo.login_taken.return_value = False
    repo.email_taken.return_value = False
    created_user = AsyncMock()
    created_user.UserId = "11111111-1111-1111-1111-111111111111"
    repo.create_user.return_value = created_user
    token = AsyncMock()
    token.TokenId = "22222222-2222-2222-2222-222222222222"
    repo.create_token.return_value = token
    rabbit = AsyncMock()
    kafka = AsyncMock()
    service = _service(repo, rabbit, kafka)

    asyncio.run(
        service.register(Registration(login="validlogin", email="valid@example.invalid", password="longenough"))
    )

    repo.create_user.assert_awaited_once()
    repo.create_token.assert_awaited_once()
    rabbit.publish.assert_awaited_once()
    exchange_name, routing_key, body = rabbit.publish.call_args.args
    assert exchange_name == "dm.mail.sending"
    assert body["address"] == "valid@example.invalid"
    assert "activate/22222222-2222-2222-2222-222222222222" in body["body"]
    kafka.send.assert_awaited_once()
