import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from application.services.account.exceptions import ForbiddenError, UnauthenticatedError, WrongCredentialsError
from application.services.account.service import AccountService


def _service(
    account_repository: AsyncMock | None = None, session_repository: AsyncMock | None = None
) -> AccountService:
    return AccountService(
        account_repository=account_repository or AsyncMock(),
        rabbit_client=AsyncMock(),
        kafka_producer=AsyncMock(),
        session_repository=session_repository or AsyncMock(),
    )


def test_login_with_unknown_login_raises_wrong_credentials_keyed_under_login() -> None:
    repo = AsyncMock()
    repo.get_by_login.return_value = None
    service = _service(account_repository=repo)

    with pytest.raises(WrongCredentialsError) as excinfo:
        asyncio.run(service.login_credentials_check("nouser", "whatever"))

    assert excinfo.value.field == "login"  # Review Focus item 1: NOT "password", even conceptually


def test_login_with_wrong_password_also_keys_error_under_login() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.PasswordHash = "$2b$fakevalidbcrypthashshapexxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    user.Activated = True
    user.IsRemoved = False
    user.AccessPolicy = 0
    repo.get_by_login.return_value = user
    service = _service(account_repository=repo)

    with patch("application.services.account.service.verify_password", return_value=False):
        with pytest.raises(WrongCredentialsError) as excinfo:
            asyncio.run(service.login_credentials_check("realuser", "wrongpass"))

    assert excinfo.value.field == "login"  # Review Focus item 1


def test_login_inactive_user_raises_forbidden_not_wrong_credentials() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.Activated = False
    user.IsRemoved = False
    user.AccessPolicy = 0
    repo.get_by_login.return_value = user
    service = _service(account_repository=repo)

    with pytest.raises(ForbiddenError) as excinfo:
        asyncio.run(service.login_credentials_check("inactiveuser", "whatever"))

    assert "inactive" in excinfo.value.detail.lower()


def test_login_banned_user_raises_forbidden_not_wrong_credentials() -> None:
    # dm's AccessPolicy is a [Flags] enum; FullBan = 1 << 2 = 4, NOT 1 -- verified against the
    # real C# source (Services/DM.Services.Core/Dto/Enums/AccessPolicy.cs) before dispatch,
    # since a wrong bit value here would silently let banned users log in.
    repo = AsyncMock()
    user = AsyncMock()
    user.Activated = True
    user.IsRemoved = False
    user.AccessPolicy = 4
    repo.get_by_login.return_value = user
    service = _service(account_repository=repo)

    with pytest.raises(ForbiddenError) as excinfo:
        asyncio.run(service.login_credentials_check("banneduser", "whatever"))

    assert "banned" in excinfo.value.detail.lower()


def test_login_success_creates_persistent_session_when_remember_me() -> None:
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = "11111111-1111-1111-1111-111111111111"
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    user.IsRemoved = False
    user.AccessPolicy = 0
    repo.get_by_login.return_value = user
    sessions = AsyncMock()
    from application.services.account.schema import LoginCredentials

    service = _service(account_repository=repo, session_repository=sessions)

    with patch("application.services.account.service.verify_password", return_value=True):
        envelope, token = asyncio.run(
            service.login(LoginCredentials(login="alice", password="correct", remember_me=True))
        )

    sessions.add_session.assert_awaited_once()
    _, kwargs = sessions.add_session.call_args
    assert kwargs.get("persistent") is True or sessions.add_session.call_args.args[3] is True
    assert token  # a non-empty auth token was returned to become the response header


def test_logout_removes_only_current_session() -> None:
    sessions = AsyncMock()
    service = _service(session_repository=sessions)

    with patch(
        "application.services.account.service.decode_auth_token",
        return_value=("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"),
    ):
        asyncio.run(service.logout("some-token"))

    sessions.remove_session.assert_awaited_once_with(
        "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
    )


def test_logout_with_undecodable_token_raises_unauthenticated() -> None:
    service = _service()

    with patch("application.services.account.service.decode_auth_token", return_value=None):
        with pytest.raises(UnauthenticatedError):
            asyncio.run(service.logout("garbage"))


def test_get_current_returns_envelope_for_valid_session() -> None:
    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) + timedelta(hours=1),
        "persistent": False,
        "invisible": False,
    }
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = user_id
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    repo.get_by_id.return_value = user
    service = _service(account_repository=repo, session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        envelope = asyncio.run(service.get_current("some-token"))

    assert envelope.resource.login == "alice"
    sessions.find_session.assert_awaited_once_with(user_id, session_id)


def test_logout_all_removes_every_session_except_current() -> None:
    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) + timedelta(hours=1),
        "persistent": False,
        "invisible": False,
    }
    service = _service(session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        asyncio.run(service.logout_all("some-token"))

    sessions.remove_sessions_except.assert_awaited_once_with(user_id, session_id)


def test_require_session_rejects_and_removes_expired_non_persistent_session() -> None:
    # Matches dm's AuthenticationService.Authenticate(authToken): a non-persistent session past
    # its ExpirationDate is dead, not merely "not found yet" -- it must be rejected AND cleaned
    # up, not left to rot in Mongo forever.
    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": datetime.now(timezone.utc) - timedelta(minutes=1),
        "persistent": False,
        "invisible": False,
    }
    service = _service(session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        with pytest.raises(UnauthenticatedError):
            asyncio.run(service.get_current("some-token"))

    sessions.remove_session.assert_awaited_once_with(user_id, session_id)
    sessions.refresh_session_if_near_expiry.assert_not_awaited()


def test_require_session_refresh_extends_from_session_expiration_not_now() -> None:
    # dm's sliding refresh is `session.ExpirationDate + sessionRefreshDelta` (extend the
    # existing expiry by 20 minutes), NOT "now + a fresh 1-day window" -- verified against
    # AuthenticationService.cs:116-120. Getting this wrong would grant every near-expiry
    # request a full new day instead of a modest 20-minute nudge.
    from application.services.account.service import SLIDING_REFRESH_WINDOW

    user_id = "11111111-1111-1111-1111-111111111111"
    session_id = "22222222-2222-2222-2222-222222222222"
    old_expiration = datetime.now(timezone.utc) + timedelta(minutes=5)  # inside the 20-min window
    sessions = AsyncMock()
    sessions.find_session.return_value = {
        "id": session_id,
        "expiration_date": old_expiration,
        "persistent": False,
        "invisible": False,
    }
    repo = AsyncMock()
    user = AsyncMock()
    user.UserId = user_id
    user.Login = "alice"
    user.Email = "alice@example.invalid"
    user.Activated = True
    repo.get_by_id.return_value = user
    service = _service(account_repository=repo, session_repository=sessions)

    with patch("application.services.account.service.decode_auth_token", return_value=(user_id, session_id)):
        asyncio.run(service.get_current("some-token"))

    sessions.refresh_session_if_near_expiry.assert_awaited_once_with(
        user_id,
        session_id,
        near_expiry_window=SLIDING_REFRESH_WINDOW,
        new_expiration=old_expiration + SLIDING_REFRESH_WINDOW,
    )
