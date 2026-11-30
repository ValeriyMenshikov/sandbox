import contextlib
from typing import AsyncGenerator

from fastapi import FastAPI
from nuke_di.fastapi import setup

from application import APP_MAP
from application.dependency.fastapi_di import mount
from application.grpc import grpc_server
from application.services.account.dm_app import dm_router
from application.services.dm import problems
from application.services.forum.app import forum_router


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    # Runs with the clients connected by `setup()` below
    interceptors: list = []
    async with grpc_server(_app, interceptors):
        yield


main_app = FastAPI(lifespan=lifespan)
setup(main_app)
problems.install(main_app)
main_app.include_router(dm_router)
main_app.include_router(forum_router)


for app_name, app in APP_MAP.items():
    mount(main_app, f"/{app_name}", app)
