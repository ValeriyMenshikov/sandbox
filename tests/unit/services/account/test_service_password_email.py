import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from application.services.account.exceptions import ValidationFailedError
from application.services.account.schema import ChangePasswordRequest, ResetPasswordRequest
from application.services.account.service import AccountService
from tests.unit.orm_users import orm_user


def _service(account_repository: AsyncMock | None = None) -> AccountService:
    return AccountService(
        account_repository=account_repository or AsyncMock(),
        rabbit_client=AsyncMock(),
        settings_repository=AsyncMock(),
        session_repository=AsyncMock(),
    )


def test_reset_password_with_unknown_login_fails_invalid() -> None:
    repo = AsyncMock()
    repo.get_by_login.return_value = None
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.reset_password(ResetPasswordRequest(login="nouser", email="a@b.invalid")))

    assert excinfo.value.errors == {"Login": ["Invalid"]}


def test_reset_password_with_mismatched_email_fails_invalid_on_email_field() -> None:
    repo = AsyncMock()
    user = orm_user()
    user.Email = "real@example.invalid"
    repo.get_by_login.return_value = user
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.reset_password(ResetPasswordRequest(login="realuser", email="wrong@example.invalid")))

    assert excinfo.value.errors == {"Email": ["Invalid"]}


def test_reset_password_success_returns_obfuscated_email_in_metadata() -> None:
    # dm's `Obfuscate()` crops the domain too
    repo = AsyncMock()
    user = orm_user()
    user.UserId = uuid.uuid4()
    user.Login = "realuser"
    user.Email = "realuser@example.invalid"
    user.Activated = True
    repo.get_by_login.return_value = user
    token = AsyncMock()
    token.TokenId = uuid.uuid4()
    repo.create_token.return_value = token
    service = _service(repo)

    envelope = asyncio.run(
        service.reset_password(ResetPasswordRequest(login="realuser", email="realuser@example.invalid"))
    )

    assert envelope.metadata == {"email": "re..r@ex..d"}


def test_change_password_ignores_login_field_entirely() -> None:
    """The `login` field is ignored, and every other session is logged out, as in dm."""
    user_id = str(uuid.uuid4())
    session_id = str(uuid.uuid4())
    repo = AsyncMock()
    user = orm_user()
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_id.return_value = user
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) + timedelta(hours=1),
        "persistent": False,
        "invisible": False,
    }
    service = AccountService(
        account_repository=repo, rabbit_client=AsyncMock(), settings_repository=AsyncMock(), session_repository=sessions
    )

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        with patch("application.services.account.service.verify_password", return_value=True):
            asyncio.run(
                service.change_password_authenticated(
                    auth_token="some-token",
                    request=ChangePasswordRequest(
                        login="totally-wrong-login-value", old_password="correct", new_password="newlongpass"
                    ),
                )
            )
    sessions.remove_sessions_except.assert_awaited_once_with(user_id, session_id)


def test_change_password_token_flow_requires_a_live_password_reset_token() -> None:
    repo = AsyncMock()
    repo.find_valid_token.return_value = None
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(
            service.change_password_by_token(
                ChangePasswordRequest(login="x", token=str(uuid.uuid4()), new_password="newlongpass")
            )
        )

    assert excinfo.value.errors == {"Token": ["Invalid"]}


def test_change_password_by_token_does_not_touch_sessions() -> None:
    # A reset by token has no current session, so dm logs nothing out
    repo = AsyncMock()
    token = AsyncMock()
    token.UserId = uuid.uuid4()
    token.TokenId = uuid.uuid4()
    repo.find_valid_token.return_value = token
    user = orm_user()
    user.UserId = token.UserId
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    repo.get_by_id.return_value = user
    sessions = AsyncMock()
    service = AccountService(
        account_repository=repo, rabbit_client=AsyncMock(), settings_repository=AsyncMock(), session_repository=sessions
    )

    asyncio.run(
        service.change_password_by_token(
            ChangePasswordRequest(login="x", token=str(uuid.uuid4()), new_password="newlongpass")
        )
    )

    sessions.remove_sessions_except.assert_not_awaited()


def test_change_email_with_unknown_login_fails_invalid() -> None:
    repo = AsyncMock()
    repo.get_by_login.return_value = None
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.change_email(login="nouser", password="whatever", new_email="a@b.invalid"))

    assert excinfo.value.errors == {"Login": ["Invalid"]}


def test_change_email_with_wrong_password_fails_invalid_on_password_field() -> None:
    repo = AsyncMock()
    user = orm_user()
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_login.return_value = user
    service = _service(repo)

    with patch("application.services.account.service.verify_password", return_value=False):
        with pytest.raises(ValidationFailedError) as excinfo:
            asyncio.run(service.change_email(login="realuser", password="wrongpass", new_email="a@b.invalid"))

    assert excinfo.value.errors == {"Password": ["Invalid"]}


def test_change_email_with_invalid_new_email_format_fails_invalid() -> None:
    repo = AsyncMock()
    user = orm_user()
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_login.return_value = user
    service = _service(repo)

    with patch("application.services.account.service.verify_password", return_value=True):
        with pytest.raises(ValidationFailedError) as excinfo:
            asyncio.run(service.change_email(login="realuser", password="correct", new_email="not-an-email"))

    assert excinfo.value.errors == {"Email": ["Invalid"]}


def test_change_email_success_deactivates_and_publishes_activation_email() -> None:
    repo = AsyncMock()
    user = orm_user()
    user.UserId = uuid.uuid4()
    user.Login = "alice"
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_login.return_value = user
    token = AsyncMock()
    token.TokenId = uuid.uuid4()
    repo.create_token.return_value = token
    refreshed = orm_user()
    refreshed.UserId = user.UserId
    refreshed.Login = "alice"
    refreshed.Email = "new@example.invalid"
    refreshed.Activated = False
    repo.get_by_id.return_value = refreshed
    rabbit = AsyncMock()
    service = AccountService(
        account_repository=repo, rabbit_client=rabbit, settings_repository=AsyncMock(), session_repository=AsyncMock()
    )

    with patch("application.services.account.service.verify_password", return_value=True):
        envelope = asyncio.run(service.change_email(login="alice", password="correct", new_email="new@example.invalid"))

    repo.set_email_and_deactivate.assert_awaited_once_with(user.UserId, "new@example.invalid")
    repo.create_token.assert_awaited_once_with(user.UserId, token_type=0)
    rabbit.publish.assert_awaited_once()
    exchange_name, routing_key, body = rabbit.publish.call_args.args
    assert exchange_name == "dm.mail.sending"
    assert f"activate/{token.TokenId}" in body["body"]
    assert envelope.resource.login == "alice"
