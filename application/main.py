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


for app_name, app in APP_MAP.items():
    main_app.mount(f"/{app_name}", app)
