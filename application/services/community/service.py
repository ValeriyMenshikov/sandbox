from typing import Any, Optional

from nuke_di import Client

from application.services.community.repository import CommunityRepository
from application.services.community.settings import UserSettingsRepository
from application.services.dm.models import DmModel, Paging
from application.services.dm.paging import page
from application.services.dm.problems import UNAUTHENTICATED, DmError
from application.services.dm.users import PagingSettings, User, UserDetails, UserSettings, to_user, to_user_details


class SettingsUpdate(DmModel):
    color_schema: Optional[str] = None
    nanny_greetings_message: Optional[str] = None
    paging: Optional[PagingSettings] = None


class UserUpdate(DmModel):
    """The fields of `UserDetails` dm lets a user change; the rest of the body is ignored."""

    status: Optional[str] = None
    rating: Optional[dict[str, Any]] = None
    name: Optional[str] = None
    location: Optional[str] = None
    icq: Optional[str] = None
    skype: Optional[str] = None
    info: Optional[str] = None
    settings: Optional[SettingsUpdate] = None


class CommunityService(Client):
    """dm's community users: the list, a user, their details and their profile update."""

    def __init__(self, repository: CommunityRepository, settings: UserSettingsRepository) -> None:
        self._repository = repository
        self._settings = settings

    async def users(
        self, with_inactive: bool, skip: Optional[int], number: Optional[int], size: Optional[int]
    ) -> tuple[list[User], Paging]:
        current = page(await self._repository.count(with_inactive), skip, number, size)
        users = await self._repository.users(with_inactive, current.skip, current.take)
        return [to_user(user) for user in users], current.paging

    async def all_users(self) -> list[User]:
        return [to_user(user) for user in await self._repository.all_by_registration()]

    async def _user(self, login: str) -> Any:
        user = await self._repository.by_login(login)
        if user is None:
            raise DmError(410, f"User {login} not found")
        return user

    async def user(self, login: str) -> User:
        return to_user(await self._user(login))

    async def details(self, login: str) -> UserDetails:
        user = await self._user(login)
        return to_user_details(user, await self._settings.get(user.UserId))

    async def update(self, login: str, request: UserUpdate, current_user: Optional[Any]) -> UserDetails:
        if current_user is None:
            raise DmError(401, UNAUTHENTICATED)
        # dm checks the Edit intention with IsAllowed and ignores the answer: anyone signed in edits any profile
        user = await self._user(login)
        fields = {"Status": request.status, "Name": request.name, "Location": request.location}
        fields |= {"Skype": request.skype, "Icq": request.icq, "Info": request.info}
        values: dict[str, Any] = {key: value.strip() for key, value in fields.items() if value is not None}
        if request.rating is not None and "enabled" in request.rating:
            values["RatingDisabled"] = not request.rating["enabled"]
        await self._repository.update(user.UserId, **values)
        if request.settings is not None:
            settings = await self._settings.get(user.UserId)
            changes = request.settings.model_dump(exclude_none=True)
            await self._settings.save(user.UserId, UserSettings.model_validate({**settings.model_dump(), **changes}))
        return await self.details(login)
