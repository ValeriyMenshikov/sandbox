import contextlib
from typing import AsyncGenerator

from fastapi import FastAPI

from application import APP_MAP
from application.di import DI
from application.grpc import grpc_server
from application.services.account.dm_app import dm_router


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    # Connects every infra client resolved through DI while importing `application`
    # above (Postgres, Redis, ClickHouse, the Kafka producer, SMTP) via their
    # `connect()`/`disconnect()` protocol. This is what actually starts the Kafka
    # producer connection that used to leak: previously nothing ever called
    # `connect()` on it, and the one shutdown line that tried to close it
    # (`await kafka_producer.disconnect()`) referenced a variable that did not
    # exist and was commented out.
    await DI.connect()

    # `register-events`/`register-events-errors` consumption used to run as an in-process
    # asyncio task right here, with zero gating -- the moment a message landed on either
    # topic, this app made a real outbound HTTP call to the live external dm proxy, whether
    # or not that was wanted (incident record: .superpowers/sdd/2026-09-25-unified-sandbox-
    # master-plan/progress.md, "P1-6 ... INCIDENT"). That consumer now runs only in the
    # separately-started, profile-gated `consumer-kafka-register` compose service
    # (`application/consumers/kafka_register.py`), matching `consumer-mail`'s established
    # pattern: nothing here starts it, so a plain `docker compose up`/running this app under
    # test no longer triggers it. See `kafka_register.py` for the (still open) caveat about
    # that container's own default settings.
    interceptors: list = []
    async with (
        grpc_server(_app, interceptors),
    ):
        try:
            yield
        finally:
            await DI.disconnect()


main_app = FastAPI(lifespan=lifespan)
main_app.include_router(dm_router)


for app_name, app in APP_MAP.items():
    main_app.mount(f"/{app_name}", app)
