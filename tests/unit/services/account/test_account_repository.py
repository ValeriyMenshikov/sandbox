"""`AccountRepository`: Postgres-backed Users/Tokens CRUD used across the account/login domain.

Each test opens its own connected `PgClient` via `_repo()` (an `@asynccontextmanager`, not the
brief's plain `PgClient()` call) and disconnects it in a `finally` -- `PgClient.session()` raises
`RuntimeError` until `connect()` has run (see `application/data_access/pg/access.py` and
`tests/unit/clients/test_pg_client.py::test_session_raises_before_di_connects`), so a bare
`PgClient()` construction with no `connect()` would fail every test here before it got anywhere
near a query. This mirrors Task 4's `test_session_repository.py` precedent for `MongoClient`
(construct the real client, `connect()`, use it, `disconnect()` in `finally`) rather than the
brief's literal (uncallable) snippet.

Requires a live Postgres reachable via `Settings().db_url` with the `Users`/`Tokens` tables
already created (`poetry run python migrations/pg/01_create_account_tables.py`) -- see
`docker-compose.yml`'s `postgres` service. `Settings.DB_HOST` defaults to a remote `BASE_HOST`,
not `localhost`; running against a local `docker compose up -d postgres` requires
`DB_HOST=localhost` in the environment (the `postgres` service's compose hostname does not
resolve from the host machine -- same friction Task 4 documented for `MONGO_HOST`).
"""

import asyncio
import uuid
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from application.data_access.pg.access import PgClient
from application.services.account.repository.account_repository import AccountRepository

# `User.UserId`/`Token.TokenId` are mapped via plain `Column(...)` (not `Mapped[T]`), so mypy
# sees instance access as `Column[UUID]`, not `UUID` -- see account_repository.py's class
# docstring for the full explanation. `cast()` right after each `create_user`/`create_token`
# documents the real runtime type once per test instead of an `# type: ignore[arg-type]` at
# every one of `AccountRepository`'s uuid.UUID-typed call sites below.

TokenType_ACTIVATION = 0
TokenType_PASSWORD_CHANGE = 1


def _run(coro: Coroutine[Any, Any, None]) -> None:
    asyncio.run(coro)


@asynccontextmanager
async def _repo() -> AsyncIterator[AccountRepository]:
    client = PgClient()
    await client.connect()
    try:
        yield AccountRepository(pg_client=client)
    finally:
        await client.disconnect()


def test_create_and_get_user_by_login_and_email() -> None:
    async def _body() -> None:
        async with _repo() as repo:
            login, email = f"user-{uuid.uuid4()}", f"{uuid.uuid4()}@example.invalid"
            created = await repo.create_user(login=login, email=email, password_hash="hashed")

            assert created.UserId is not None
            by_login = await repo.get_by_login(login)
            by_email = await repo.get_by_email(email)
            assert by_login is not None and by_login.UserId == created.UserId
            assert by_email is not None and by_email.UserId == created.UserId

    _run(_body())


def test_login_and_email_taken_are_case_insensitive() -> None:
    async def _body() -> None:
        async with _repo() as repo:
            login, email = f"CaseUser-{uuid.uuid4()}", f"Case-{uuid.uuid4()}@Example.invalid"
            await repo.create_user(login=login, email=email, password_hash="hashed")

            assert await repo.login_taken(login.lower()) is True
            assert await repo.login_taken(login.upper()) is True
            assert await repo.email_taken(email.lower()) is True
            assert await repo.login_taken(f"free-{uuid.uuid4()}") is False

    _run(_body())


def test_mark_activated_flips_the_flag() -> None:
    async def _body() -> None:
        async with _repo() as repo:
            user = await repo.create_user(
                login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
            )
            assert user.Activated is False
            user_id = cast(uuid.UUID, user.UserId)

            await repo.mark_activated(user_id)

            refreshed = await repo.get_by_id(user_id)
            assert refreshed is not None and refreshed.Activated is True

    _run(_body())


def test_set_email_and_deactivate() -> None:
    async def _body() -> None:
        async with _repo() as repo:
            user = await repo.create_user(
                login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
            )
            user_id = cast(uuid.UUID, user.UserId)
            await repo.mark_activated(user_id)
            new_email = f"new-{uuid.uuid4()}@example.invalid"

            await repo.set_email_and_deactivate(user_id, new_email)

            refreshed = await repo.get_by_id(user_id)
            assert refreshed is not None
            assert refreshed.Email == new_email
            assert refreshed.Activated is False  # matches dm: email change forces re-activation

    _run(_body())


def test_create_token_and_find_valid_token_respects_type_and_expiry() -> None:
    async def _body() -> None:
        async with _repo() as repo:
            user = await repo.create_user(
                login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
            )
            user_id = cast(uuid.UUID, user.UserId)

            token = await repo.create_token(user_id, token_type=TokenType_ACTIVATION)
            token_id = cast(uuid.UUID, token.TokenId)
            found = await repo.find_valid_token(
                token_id,
                token_type=TokenType_ACTIVATION,
                created_since=datetime.now(timezone.utc) - timedelta(days=2),
            )
            assert found is not None and found.TokenId == token.TokenId

            wrong_type = await repo.find_valid_token(
                token_id,
                token_type=TokenType_PASSWORD_CHANGE,
                created_since=datetime.now(timezone.utc) - timedelta(days=2),
            )
            assert wrong_type is None

            too_old = await repo.find_valid_token(
                token_id,
                token_type=TokenType_ACTIVATION,
                created_since=datetime.now(timezone.utc) + timedelta(days=1),
            )
            assert too_old is None

    _run(_body())


def test_mark_token_removed_excludes_it_from_find_valid_token() -> None:
    async def _body() -> None:
        async with _repo() as repo:
            user = await repo.create_user(
                login=f"user-{uuid.uuid4()}", email=f"{uuid.uuid4()}@example.invalid", password_hash="hashed"
            )
            user_id = cast(uuid.UUID, user.UserId)
            token = await repo.create_token(user_id, token_type=TokenType_ACTIVATION)
            token_id = cast(uuid.UUID, token.TokenId)

            await repo.mark_token_removed(token_id)

            found = await repo.find_valid_token(
                token_id,
                token_type=TokenType_ACTIVATION,
                created_since=datetime.now(timezone.utc) - timedelta(days=2),
            )
            assert found is None  # deliberate improvement over dm's activation flow -- see Task 9

    _run(_body())
