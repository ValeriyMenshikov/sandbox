import json
from typing import Annotated

from aiochclient import ChClient
from aiokafka import AIOKafkaConsumer
from fastapi import Depends
from redis.asyncio.client import Redis

from application.clients.brokers.kafka.consumer import KafkaRegisterConsumer, KafkaRetryRegisterConsumer
from application.clients.brokers.kafka.producer import KafkaProducer, kafka_producer
from application.clients.http.base import Configuration
from application.clients.http.dm_api_account.apis.account_api import AccountApi
from application.clients.http.dm_api_account.apis.login_api import LoginApi
from application.clients.http.dm_api_forum.apis.comment_api import CommentApi
from application.clients.http.dm_api_forum.apis.forum_api import ForumApi
from application.clients.http.dm_api_forum.apis.topic_api import TopicApi
from application.clients.smtp.client import MailClient, mail_client
from application.data_access.ch.access import get_ch_client, get_ch_connection
from application.data_access.pg.access import get_repository
from application.data_access.redis.access import get_redis_connection
from application.di import DI
from application.services.account.service import AccountService as NativeAccountService
from application.services.accountv2.repository.account_cache import AccountCache
from application.services.accountv2.repository.account_repository import AccountRepository
from application.services.accountv2.service import AccountService
from application.services.register.repository.register_analytics import RegisterAnalytics
from application.services.register.service import RegisterService
from application.settings import Settings


def get_settings() -> Settings:
    return Settings()


async def get_http_account_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AccountApi:
    return AccountApi(Configuration(host=settings.HTTP_API_ACCOUNT, disable_log=settings.DISABLE_LOG))


async def get_http_login_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> LoginApi:
    return LoginApi(Configuration(host=settings.HTTP_API_LOGIN, disable_log=settings.DISABLE_LOG))


# Алиасы для старого API
get_account_api = get_http_account_api
get_login_api = get_http_login_api


async def get_http_forum_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ForumApi:
    return ForumApi(Configuration(host=settings.HTTP_API_FORUM, disable_log=settings.DISABLE_LOG))


async def get_http_comment_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> CommentApi:
    return CommentApi(Configuration(host=settings.HTTP_API_FORUM, disable_log=settings.DISABLE_LOG))


async def get_http_topic_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> TopicApi:
    return TopicApi(Configuration(host=settings.HTTP_API_FORUM, disable_log=settings.DISABLE_LOG))


async def account_cache_repository(
    redis_session: Annotated[Redis, Depends(get_redis_connection)],  # noqa: B008
) -> AccountCache:
    return AccountCache(redis=redis_session)


async def get_mail_client(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> MailClient:
    """Return the DI-managed `MailClient` singleton.

    `settings` is kept in the signature so every existing call site (and
    FastAPI's `Depends` resolution) keeps working unchanged; the client now
    builds its own `Settings()` internally (required so `DI.resolve` can
    construct it with no arguments), so the parameter is unused here.
    """
    return mail_client


async def get_account_service(
    account_api: AccountApi = Depends(get_http_account_api),  # noqa: B008
    account_cache: AccountCache = Depends(account_cache_repository),  # noqa: B008
    mail_client: MailClient = Depends(get_mail_client),  # noqa: B008
    account_repository: AccountRepository = Depends(get_repository(AccountRepository)),  # noqa: B008
) -> AccountService:
    return AccountService(
        account_api=account_api,
        account_cache=account_cache,
        mail_client=mail_client,
        account_repository=account_repository,
    )


async def register_analytics_repository(
    ch_connection: Annotated[ChClient, Depends(get_ch_connection)],  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> RegisterAnalytics:
    return RegisterAnalytics(ch_client=ch_connection, settings=settings)


async def get_kafka_producer(settings: Annotated[Settings, Depends(get_settings)]) -> KafkaProducer:
    """Return the DI-managed `KafkaProducer` singleton.

    `settings` is kept in the signature so every existing call site keeps
    working unchanged (including the positional `settings=settings` calls in
    `get_kafka_register_consumer`/`get_kafka_retry_register_consumer` below);
    the client now builds its own `Settings()` internally, so the parameter
    is unused here.
    """
    return kafka_producer


# Resolved once, here, at import time -- same pattern as `kafka_producer`/`mail_client`/
# `redis_client`/etc. above (each resolved once in its own defining module and then imported
# already-built). `DI.resolve()` raises `ConnectError` once `DI.connect()` has run
# (`application/main.py`'s lifespan calls it at startup, before any request is served), so it
# cannot be called from inside `get_account_service_for_register()`'s body: that function is
# reached via `Depends()` on every live `POST /user/register` request, i.e. always *after*
# `DI.connect()` has already run. Resolving here, at module import (which happens while
# `application/main.py` is still building `APP_MAP`, well before the lifespan's `DI.connect()`
# call), avoids that -- exactly mirroring how `application/services/account/app.py`'s own
# `@fastapi_inject`-decorated routes resolve their `AccountService` once at decoration time
# instead of per-request.
_native_account_service_for_register = DI.resolve(NativeAccountService)


async def get_account_service_for_register() -> NativeAccountService:
    """Return the `AccountService` instance for the `register`/`auth`/Kafka-consumer call sites.

    `AccountService` is a `NotSingletonClient` DI type, normally resolved via `fastapi_inject`/
    `DI.inject` inside the account app's own router -- this factory exists so the OLD
    `Depends()`-based `register`/`auth` services (not yet migrated, Task 17) and the plain
    async factory functions below can obtain one too. Returns the single instance resolved at
    import time above (see that comment for why this can't call `DI.resolve()` itself).
    """
    return _native_account_service_for_register


async def get_register_service(
    kafka_producer: Annotated[KafkaProducer, Depends(get_kafka_producer)],
    account_service: NativeAccountService = Depends(get_account_service_for_register),  # noqa: B008
    register_analytics: RegisterAnalytics = Depends(register_analytics_repository),  # noqa: B008
) -> RegisterService:
    return RegisterService(
        account_service=account_service, register_analytics=register_analytics, kafka_producer=kafka_producer
    )


async def get_kafka_register_consumer() -> KafkaRegisterConsumer:
    settings = get_settings()
    ch = await get_ch_client()
    kafka_producer = await get_kafka_producer(settings=settings)
    account_service = await get_account_service_for_register()
    register_analitycs = await register_analytics_repository(ch_connection=ch, settings=settings)
    register_service = await get_register_service(
        account_service=account_service, register_analytics=register_analitycs, kafka_producer=kafka_producer
    )
    return KafkaRegisterConsumer(
        register_service=register_service,
        consumer=AIOKafkaConsumer(
            settings.KAFKA_REGISTER_TOPIC,
            bootstrap_servers=settings.KAFKA_URL,
            value_deserializer=lambda message: json.loads(message.decode("utf-8")),
            group_id="register-events-job",
        ),
    )


async def get_kafka_retry_register_consumer() -> KafkaRetryRegisterConsumer:
    settings = get_settings()
    ch = await get_ch_client()
    kafka_producer = await get_kafka_producer(settings=settings)
    account_service = await get_account_service_for_register()
    register_analitycs = await register_analytics_repository(ch_connection=ch, settings=settings)
    register_service = await get_register_service(
        account_service=account_service, register_analytics=register_analitycs, kafka_producer=kafka_producer
    )
    return KafkaRetryRegisterConsumer(
        register_service=register_service,
        consumer=AIOKafkaConsumer(
            settings.KAFKA_REGISTER_TOPIC_ERROR,
            bootstrap_servers=settings.KAFKA_URL,
            value_deserializer=lambda message: json.loads(message.decode("utf-8")),
            group_id="register-events-error-job",
        ),
    )
