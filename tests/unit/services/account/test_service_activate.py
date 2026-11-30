import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest

from application.services.account.exceptions import ActivationTokenInvalidError
from application.services.account.service import AccountService
from tests.unit.orm_users import orm_user


def _service(account_repository: AsyncMock) -> AccountService:
    return AccountService(
        account_repository=account_repository,
        rabbit_client=AsyncMock(),
        settings_repository=AsyncMock(),
        session_repository=AsyncMock(),
    )


def test_activate_with_nonexistent_token_raises_gone_equivalent() -> None:
    repo = AsyncMock()
    repo.find_valid_token.return_value = None
    service = _service(repo)

    with pytest.raises(ActivationTokenInvalidError):
        asyncio.run(service.activate(str(uuid.uuid4())))


def test_activate_with_garbage_token_string_raises_gone_equivalent() -> None:
    service = _service(AsyncMock())

    with pytest.raises(ActivationTokenInvalidError):
        asyncio.run(service.activate("not-a-guid-at-all"))


def test_activate_success_marks_user_activated_and_token_removed() -> None:
    repo = AsyncMock()
    token = AsyncMock()
    token.TokenId = uuid.uuid4()
    token.UserId = uuid.uuid4()
    repo.find_valid_token.return_value = token
    activated_user = orm_user()
    activated_user.UserId = token.UserId
    activated_user.Login = "alice"
    activated_user.Email = "alice@example.invalid"
    activated_user.Activated = True
    repo.get_by_id.return_value = activated_user
    service = _service(repo)

    envelope = asyncio.run(service.activate(str(uuid.uuid4())))

    repo.mark_activated.assert_awaited_once_with(token.UserId)
    repo.mark_token_removed.assert_awaited_once_with(token.TokenId)
    assert envelope.resource.login == "alice"
    assert envelope.resource.roles == ["Guest", "Player"]
