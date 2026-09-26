import asyncio
import logging

from application.dependency.dependency import (
    get_kafka_register_consumer,
    get_kafka_retry_register_consumer,
)
from application.di import DI

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    # SAFETY NOTE (disclosed, not fixed here): `get_kafka_register_consumer()`/
    # `get_kafka_retry_register_consumer()` wire up `RegisterService`, which calls
    # `account_api`/`login_api` -- the `dm_api_account` HTTP proxy pointed at
    # `settings.HTTP_API_ACCOUNT`/`HTTP_API_LOGIN` (application/settings.py), which default
    # to a live, non-project external server (`BASE_HOST`). If this container is ever
    # actually started (`docker compose --profile consumers up -d consumer-kafka-register`)
    # with those settings unchanged, any message landing on `register-events`/
    # `register-events-errors` still triggers a real outbound HTTP call. Moving this
    # consumer out of the `api` service's lifespan (this file's whole point) only makes the
    # *default* `docker compose up` safe, since nothing starts this consumer unless someone
    # explicitly opts in with `--profile consumers`. Full elimination of the external-call
    # risk is scoped to a later task in this same phase ("Task 16: Delete the
    # dm_api_account proxy"), which removes this HTTP-forwarding pathway entirely.
    await DI.connect()

    kafka_register_consumer = await get_kafka_register_consumer()
    kafka_retry_register_consumer = await get_kafka_retry_register_consumer()

    register = asyncio.create_task(kafka_register_consumer.registration_consume())
    retry = asyncio.create_task(kafka_retry_register_consumer.retry_registration_consume())

    try:
        await asyncio.gather(register, retry)
    finally:
        register.cancel()
        retry.cancel()
        await kafka_register_consumer.close_connection()
        await kafka_retry_register_consumer.close_connection()
        await DI.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
