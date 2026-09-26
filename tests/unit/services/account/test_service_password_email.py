import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from application.services.account.exceptions import ValidationFailedError
from application.services.account.schema import ChangePasswordRequest, ResetPasswordRequest
from application.services.account.service import AccountService


def _service(account_repository: AsyncMock | None = None) -> AccountService:
    return AccountService(
        account_repository=account_repository or AsyncMock(),
        rabbit_client=AsyncMock(),
        kafka_producer=AsyncMock(),
        session_repository=AsyncMock(),
    )


def test_reset_password_with_unknown_login_fails_invalid() -> None:
    repo = AsyncMock()
    repo.get_by_login.return_value = None
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.reset_password(ResetPasswordRequest(login="nouser", email="a@b.invalid")))

    assert excinfo.value.errors == {"login": ["Invalid"]}


def test_reset_password_with_mismatched_email_fails_invalid_on_email_field() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.Email = "real@example.invalid"
    repo.get_by_login.return_value = user
    service = _service(repo)

    with pytest.raises(ValidationFailedError) as excinfo:
        asyncio.run(service.reset_password(ResetPasswordRequest(login="realuser", email="wrong@example.invalid")))

    assert excinfo.value.errors == {"email": ["Invalid"]}


def test_reset_password_success_returns_obfuscated_email_in_metadata() -> None:
    # Exact expected value cross-checked against dm's real `Obfuscate()` extension method
    # (Services/DM.Services.Mail.Sender/AddressObfuscationExtensions.cs): it crops EACH `@`-part
    # (not just the local part) to `firstTwoChars + ".." + lastChar`, then rejoins with `@`.
    # "realuser@example.invalid" -> "re..r@ex..d". A naive asterisk-based scheme that only masks
    # the local part (leaving the domain fully visible) does NOT match this.
    repo = AsyncMock()
    user = AsyncMock()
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
    """Review Focus item 3: a wrong `login` field must not affect which user gets changed.

    `login` is dead weight inherited from dm. Also verifies the authenticated flow logs out
    every OTHER session (dm's PasswordChangeService.Change() always calls
    `authenticationService.LogoutElsewhere()`, which for an authenticated request keeps only the
    current session -- see AuthenticationService.cs:153-163).
    """
    user_id = str(uuid.uuid4())
    session_id = str(uuid.uuid4())
    repo = AsyncMock()
    user = AsyncMock()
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
        account_repository=repo, rabbit_client=AsyncMock(), kafka_producer=AsyncMock(), session_repository=sessions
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
    # no exception raised despite the bogus `login` field -- that alone proves it was ignored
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

    assert excinfo.value.errors == {"token": ["Invalid"]}


def test_change_password_by_token_does_not_touch_sessions() -> None:
    # Matches dm exactly: PasswordChangeService.Change()'s `LogoutElsewhere()` call is a no-op
    # for the token flow, because that request has no authenticated `identityProvider.Current`
    # session to speak of (AuthenticationService.cs:153-163 -- `identity.User is null` for an
    # unauthenticated request, so the method returns without calling `RemoveSessionsExcept`).
    # Only the authenticated old-password flow (tested above) actually has a "current session" to
    # keep, so only that flow may call `remove_sessions_except`.
    repo = AsyncMock()
    token = AsyncMock()
    token.UserId = uuid.uuid4()
    token.TokenId = uuid.uuid4()
    repo.find_valid_token.return_value = token
    user = AsyncMock()
    user.UserId = token.UserId
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    repo.get_by_id.return_value = user
    sessions = AsyncMock()
    service = AccountService(
        account_repository=repo, rabbit_client=AsyncMock(), kafka_producer=AsyncMock(), session_repository=sessions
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

    assert excinfo.value.errors == {"login": ["Invalid"]}


def test_change_email_with_wrong_password_fails_invalid_on_password_field() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_login.return_value = user
    service = _service(repo)

    with patch("application.services.account.service.verify_password", return_value=False):
        with pytest.raises(ValidationFailedError) as excinfo:
            asyncio.run(service.change_email(login="realuser", password="wrongpass", new_email="a@b.invalid"))

    assert excinfo.value.errors == {"password": ["Invalid"]}


def test_change_email_with_invalid_new_email_format_fails_invalid() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_login.return_value = user
    service = _service(repo)

    with patch("application.services.account.service.verify_password", return_value=True):
        with pytest.raises(ValidationFailedError) as excinfo:
            asyncio.run(service.change_email(login="realuser", password="correct", new_email="not-an-email"))

    assert excinfo.value.errors == {"email": ["Invalid"]}


def test_change_email_success_deactivates_and_publishes_activation_email() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = uuid.uuid4()
    user.Login = "alice"
    user.PasswordHash = "irrelevant-for-this-test"
    repo.get_by_login.return_value = user
    token = AsyncMock()
    token.TokenId = uuid.uuid4()
    repo.create_token.return_value = token
    refreshed = AsyncMock()
    refreshed.UserId = user.UserId
    refreshed.Login = "alice"
    refreshed.Email = "new@example.invalid"
    refreshed.Activated = False
    repo.get_by_id.return_value = refreshed
    rabbit = AsyncMock()
    service = AccountService(
        account_repository=repo, rabbit_client=rabbit, kafka_producer=AsyncMock(), session_repository=AsyncMock()
    )

    with patch("application.services.account.service.verify_password", return_value=True):
        envelope = asyncio.run(service.change_email(login="alice", password="correct", new_email="new@example.invalid"))

    repo.set_email_and_deactivate.assert_awaited_once_with(user.UserId, "new@example.invalid")
    repo.create_token.assert_awaited_once_with(user.UserId, token_type=0)
    rabbit.publish.assert_awaited_once()
    exchange_name, routing_key, body = rabbit.publish.call_args.args
    assert exchange_name == "dm.mail.sending"
    assert f"activate/{token.TokenId}" in body["body"]
    assert envelope.resource.activated is False
