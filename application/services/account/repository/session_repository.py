from datetime import datetime, timedelta, timezone
from typing import Optional, TypedDict

from application.clients.db.mongo.access import MongoClient
from application.di.types import NotSingletonClient

COLLECTION_NAME = "user_sessions"


class SessionDocument(TypedDict):
    id: str
    expiration_date: datetime
    persistent: bool
    invisible: bool


class SessionRepository(NotSingletonClient):
    """Mongo-backed session storage.

    One document per user (`_id` = user_id string), an array of session sub-documents --
    mirrors dm's `UserSessions` collection shape, using snake_case field names since this
    is a fresh collection with no legacy readers.
    """

    def __init__(self, mongo_client: MongoClient) -> None:
        self._mongo_client = mongo_client

    @property
    def _collection(self):  # type: ignore[no-untyped-def]
        assert self._mongo_client.database is not None, "MongoClient is not connected"
        return self._mongo_client.database[COLLECTION_NAME]

    async def add_session(
        self,
        user_id: str,
        session_id: str,
        expiration_date: datetime,
        persistent: bool,
        invisible: bool = False,
    ) -> None:
        doc: SessionDocument = {
            "id": session_id,
            "expiration_date": expiration_date,
            "persistent": persistent,
            "invisible": invisible,
        }
        await self._collection.update_one(
            {"_id": user_id},
            {"$push": {"sessions": doc}},
            upsert=True,
        )

    async def find_session(self, user_id: str, session_id: str) -> Optional[SessionDocument]:
        user_doc = await self._collection.find_one(
            {"_id": user_id, "sessions.id": session_id},
            {"sessions.$": 1},
        )
        if user_doc is None or not user_doc.get("sessions"):
            return None
        session = user_doc["sessions"][0]
        # motor/pymongo decode BSON datetimes as naive by default (CodecOptions.tz_aware is
        # False), even though every datetime this app ever writes here is a UTC instant.
        # Normalize on the way out: without this, comparing the returned value against a
        # `datetime.now(timezone.utc)`-built value either raises `TypeError: can't compare
        # offset-naive and offset-aware datetimes` (for `<`/`>`) or silently always evaluates
        # to False (for `==`) -- neither is what any caller wants.
        if session["expiration_date"].tzinfo is None:
            session["expiration_date"] = session["expiration_date"].replace(tzinfo=timezone.utc)
        return session

    async def remove_session(self, user_id: str, session_id: str) -> None:
        await self._collection.update_one(
            {"_id": user_id},
            {"$pull": {"sessions": {"id": session_id}}},
        )

    async def remove_sessions_except(self, user_id: str, keep_session_id: str) -> None:
        await self._collection.update_one(
            {"_id": user_id},
            {"$pull": {"sessions": {"id": {"$ne": keep_session_id}}}},
        )

    async def refresh_session_if_near_expiry(
        self,
        user_id: str,
        session_id: str,
        near_expiry_window: timedelta,
        new_expiration: datetime,
    ) -> None:
        session = await self.find_session(user_id, session_id)
        if session is None or session["persistent"]:
            return  # Review Focus item 4: persistent sessions are never refreshed early
        if session["expiration_date"] - datetime.now(timezone.utc) > near_expiry_window:
            return  # not near expiry yet
        await self._collection.update_one(
            {"_id": user_id, "sessions.id": session_id},
            {"$set": {"sessions.$.expiration_date": new_expiration}},
        )
