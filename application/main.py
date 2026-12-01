import contextlib
from typing import AsyncGenerator

from fastapi import FastAPI
from nuke_di import DI
from nuke_di.fastapi import setup

from application import APP_MAP
from application.dependency.fastapi_di import mount
from application.grpc import GrpcServer
from application.services.account.dm_app import dm_router
from application.services.account.graphql import graphql_router
from application.services.community.app import users_router
from application.services.dm import problems
from application.services.forum.app import forum_router
from application.services.notifications.realtime import RealtimeNotificationConsumer
from application.services.search.app import search_router

main_app = FastAPI()
setup(main_app)
problems.install(main_app)
main_app.include_router(dm_router)
main_app.include_router(graphql_router, prefix="/graphql")
main_app.include_router(forum_router)
main_app.include_router(users_router)
main_app.include_router(search_router)

for app_name, app in APP_MAP.items():
    mount(main_app, f"/{app_name}", app)

_start_with_clients = main_app.router.lifespan_context


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # No route takes the gRPC server: resolved before setup()'s startup, it connects with the routes' clients
    DI.resolve(GrpcServer)
    DI.resolve(RealtimeNotificationConsumer)
    async with _start_with_clients(app):
        yield


main_app.router.lifespan_context = _lifespan
