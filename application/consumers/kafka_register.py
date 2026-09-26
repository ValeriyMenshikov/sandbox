import asyncio
import logging

from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.brokers.rabbit.producer import RabbitClient
from application.data_access.ch.access import ClickHouseClient
from application.data_access.pg.access import PgClient
from application.dependency.dependency import (
    get_kafka_register_consumer,
    get_kafka_retry_register_consumer,
)
from application.di import DI

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    # `RegisterService` (wired up by `get_kafka_register_consumer()`/
    # `get_kafka_retry_register_consumer()` below) no longer calls the `dm_api_account` HTTP
    # proxy at all: as of Task 16, `RegisterService.register()` calls the native
    # `AccountService.register()` (application/services/account/service.py) instead of
    # `AccountApi`/`LoginApi`. That HTTP-forwarding pathway to the external dm server is gone
    # from this call chain entirely, so the external-call risk this note used to disclose no
    # longer applies here -- there is nothing left in `RegisterService`'s dependency chain
    # that makes an outbound HTTP call to a non-project server.
    #
    # `AccountService.register()` instead needs: `AccountRepository` (Postgres, via
    # `PgClient`), `RabbitClient` (publishes the activation email to `dm.mail.sending`), and
    # `KafkaProducer` (publishes to `register-events` on success). `RegisterAnalytics` (via
    # `RegisterService`) needs `ClickHouseClient`. `AccountService.register()` does NOT touch
    # `SessionRepository`/Mongo -- that's only used by `login()`/session-related methods, not
    # `register()` -- so Mongo/Redis/Mailhog-HTTP genuinely aren't needed here.
    #
    # Deliberately still NOT `await DI.connect()`: that connects every `Client` singleton the
    # `Dependencies` container has EVER resolved anywhere in the process, and importing
    # `application.dependency.dependency` above transitively imports `application/__init__.py`'s
    # top-level cascade of every service's `app.py`, each of which resolves its own DI clients
    # (Postgres, Redis, Mongo, RabbitMQ, Mailhog HTTP...) at import time. This consumer chain
    # only actually needs `KafkaProducer`, `ClickHouseClient`, `PgClient`, and `RabbitClient` --
    # resolving/connecting exactly those four (and nothing else) avoids reintroducing the
    # over-connection problem the original fix here deliberately avoided. Mirrors the same
    # already-established pattern in `application/consumers/mail.py`, which connects only its
    # one `RabbitClient` instance instead of calling `DI.connect()`.
    kafka_producer = DI.resolve(KafkaProducer)
    ch_client = DI.resolve(ClickHouseClient)
    pg_client = DI.resolve(PgClient)
    rabbit_client = DI.resolve(RabbitClient)
    await kafka_producer.connect()
    await ch_client.connect()
    await pg_client.connect()
    await rabbit_client.connect()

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
        await rabbit_client.disconnect()
        await pg_client.disconnect()
        await ch_client.disconnect()
        await kafka_producer.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
