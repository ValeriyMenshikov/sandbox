import asyncio
import uuid
from collections.abc import Coroutine
from datetime import datetime, timedelta, timezone
from typing import Any

from application.clients.db.mongo.access import MongoClient
from application.services.account.repository.session_repository import SessionRepository


def _run(coro: Coroutine[Any, Any, None]) -> None:
    asyncio.run(coro)


def test_add_and_find_session() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            user_id, session_id = str(uuid.uuid4()), str(uuid.uuid4())
            expiration = datetime.now(timezone.utc) + timedelta(days=1)

            await repo.add_session(user_id, session_id, expiration, persistent=False)
            found = await repo.find_session(user_id, session_id)

            assert found is not None
            assert found["id"] == session_id
            assert found["persistent"] is False
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())


def test_remove_session_removes_only_that_one() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            user_id = str(uuid.uuid4())
            keep_id, drop_id = str(uuid.uuid4()), str(uuid.uuid4())
            expiration = datetime.now(timezone.utc) + timedelta(days=1)
            await repo.add_session(user_id, keep_id, expiration, persistent=True)
            await repo.add_session(user_id, drop_id, expiration, persistent=True)

            await repo.remove_session(user_id, drop_id)

            assert await repo.find_session(user_id, drop_id) is None
            assert await repo.find_session(user_id, keep_id) is not None
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())


def test_remove_sessions_except_keeps_only_the_named_one() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            user_id = str(uuid.uuid4())
            keep_id = str(uuid.uuid4())
            other_ids = [str(uuid.uuid4()) for _ in range(2)]
            expiration = datetime.now(timezone.utc) + timedelta(days=1)
            for sid in [keep_id, *other_ids]:
                await repo.add_session(user_id, sid, expiration, persistent=False)

            await repo.remove_sessions_except(user_id, keep_id)

            assert await repo.find_session(user_id, keep_id) is not None
            for sid in other_ids:
                assert await repo.find_session(user_id, sid) is None
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())


def test_refresh_session_if_near_expiry_only_refreshes_non_persistent_within_window() -> None:
    async def _body() -> None:
        client = MongoClient()
        await client.connect()
        try:
            repo = SessionRepository(mongo_client=client)
            # BSON datetimes only carry millisecond precision, so round `now` down to a
            # whole millisecond before deriving anything from it. Without this, the
            # microsecond remainder (e.g. .455475) gets silently truncated by Mongo on
            # write (to .455000) and the `untouched["expiration_date"] == near_expiry`
            # assertion below would deterministically fail even though nothing was wrong
            # -- the persisted value legitimately can't round-trip finer than 1ms.
            now = datetime.now(timezone.utc)
            now = now.replace(microsecond=(now.microsecond // 1000) * 1000)

            non_persistent_id = str(uuid.uuid4())
            user_a = str(uuid.uuid4())
            near_expiry = now + timedelta(minutes=5)  # inside the 20-minute window
            await repo.add_session(user_a, non_persistent_id, near_expiry, persistent=False)
            new_expiry = now + timedelta(minutes=20)
            await repo.refresh_session_if_near_expiry(
                user_a, non_persistent_id, near_expiry_window=timedelta(minutes=20), new_expiration=new_expiry
            )
            refreshed = await repo.find_session(user_a, non_persistent_id)
            assert refreshed is not None
            assert refreshed["expiration_date"] > near_expiry  # Review Focus item 4: must have moved

            persistent_id = str(uuid.uuid4())
            user_b = str(uuid.uuid4())
            await repo.add_session(user_b, persistent_id, near_expiry, persistent=True)
            await repo.refresh_session_if_near_expiry(
                user_b, persistent_id, near_expiry_window=timedelta(minutes=20), new_expiration=new_expiry
            )
            untouched = await repo.find_session(user_b, persistent_id)
            assert untouched is not None
            assert untouched["expiration_date"] == near_expiry  # Review Focus item 4: must NOT have moved
        finally:
            await client.database.user_sessions.delete_many({})  # type: ignore[union-attr]
            await client.disconnect()

    _run(_body())
