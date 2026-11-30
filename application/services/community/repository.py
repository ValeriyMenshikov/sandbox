from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select, update
from sqlalchemy.sql import Select

from application.clients.db.pg.dm.orm_models import User
from application.data_access.pg.base_repositoty import BaseRepository

# dm lists only users seen within this range, unless asked for inactive ones too
ACTIVITY_RANGE = timedelta(days=30)


class CommunityRepository(BaseRepository):
    """Activated, not removed users, as dm's UserReadingRepository reads them."""

    def _query(self, with_inactive: bool) -> Select[Any]:
        query = select(User).where(User.IsRemoved.is_(False), User.Activated.is_(True))
        if not with_inactive:
            query = query.where(User.LastVisitDate > datetime.now(timezone.utc) - ACTIVITY_RANGE)
        return query

    async def count(self, with_inactive: bool) -> int:
        query = select(func.count()).select_from(self._query(with_inactive).subquery())
        return int((await self.execute(query, autocommit=False)).scalar_one())

    async def users(self, with_inactive: bool, skip: int, take: int) -> list[Any]:
        query = (
            self._query(with_inactive)
            .order_by(User.RatingDisabled, User.QualityRating.desc(), User.QuantityRating)
            .offset(skip)
            .limit(take)
        )
        return list((await self.execute(query, autocommit=False)).scalars())

    async def all_by_registration(self) -> list[Any]:
        query = self._query(True).order_by(User.RegistrationDate)
        return list((await self.execute(query, autocommit=False)).scalars())

    async def by_login(self, login: str) -> Optional[Any]:
        query = self._query(True).where(func.lower(User.Login) == login.lower())
        return (await self.execute(query, autocommit=False)).scalar_one_or_none()

    async def update(self, user_id: Any, **values: Any) -> None:
        if values:
            await self.execute(update(User).where(User.UserId == user_id).values(**values))
