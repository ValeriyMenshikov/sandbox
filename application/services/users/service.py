from dataclasses import dataclass

from application.di.types import NotSingletonClient
from application.services.users.repository.users_cache import UsersCache
from application.services.users.repository.users_repository import UsersRepository
from application.services.users.schema import UsersSchema


@dataclass
class UsersService(NotSingletonClient):
    """`NotSingletonClient` so `DI.resolve`/`DI.inject` can build this from route type hints.

    `@dataclass` composes cleanly with `NotSingletonClient`: the base class declares no
    dataclass fields of its own (`_logger_obj` is a plain class attribute on a non-dataclass
    base, so `@dataclass` never sees it), so `users_repository`/`users_cache` remain the only
    fields the generated `__init__` takes -- exactly what `DI.resolve` needs to walk via
    `get_type_hints`.
    """

    users_repository: UsersRepository
    users_cache: UsersCache

    async def get_users(self, limit: int, offset: int) -> UsersSchema:
        users = await self.users_cache.get_users()
        if not users.users:
            users = await self.users_repository.get_users(limit=limit, offset=offset)
            await self.users_cache.set_users(users)
        return users

    async def search_users(self, search: str, limit: int, offset: int) -> UsersSchema:
        users = await self.users_cache.get_users_by_query_params(search=search, limit=limit, offset=offset)
        if not users.users:
            users = await self.users_repository.search_users(search=search, limit=limit, offset=offset)
            await self.users_cache.set_users_by_search(search=search, limit=limit, offset=offset, users_cache=users)
        return users
