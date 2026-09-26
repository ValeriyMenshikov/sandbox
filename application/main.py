import asyncio
import contextlib
from typing import AsyncGenerator

from fastapi import FastAPI

from application import APP_MAP
from application.dependency.dependency import (
    get_kafka_register_consumer,
    get_kafka_retry_register_consumer,
)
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

    # WARNING: these consumers call the live external dm HTTP proxy (application/settings.py's
    # HTTP_API_ACCOUNT, currently pointed at a real, non-local server) with ZERO gating, the moment a
    # message lands on `register-events`/`register-events-errors` -- regardless of whether the
    # `profiles`-gated standalone `consumer-kafka-register` compose service is running. This is why: a
    # test that only produces to `register-events` (e.g. to prove Kafka wiring) is NOT safe by itself --
    # this in-process consumer will pick it up and call the real external server. To test registration
    # safely, mock `account_api`/`login_api` at the RegisterService/AccountService boundary; never rely on
    # "nothing is listening on that topic" as a safety argument while this app is running.
    # (Incident record: .superpowers/sdd/2026-09-25-unified-sandbox-master-plan/progress.md, "P1-6 ... INCIDENT")
    kafka_register_consumer = await get_kafka_register_consumer()
    kafka_retry_register_consumer = await get_kafka_retry_register_consumer()
    register = asyncio.create_task(kafka_register_consumer.registration_consume())
    retry = asyncio.create_task(kafka_retry_register_consumer.retry_registration_consume())

    interceptors: list = []
    async with (
        grpc_server(_app, interceptors),
    ):
        try:
            yield
        finally:
            register.cancel()
            retry.cancel()
            await kafka_register_consumer.close_connection()
            await kafka_retry_register_consumer.close_connection()
            await DI.disconnect()


main_app = FastAPI(lifespan=lifespan)
main_app.include_router(dm_router)


for app_name, app in APP_MAP.items():
    main_app.mount(f"/{app_name}", app)
