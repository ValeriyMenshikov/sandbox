import asyncio
import logging
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError

from application.clients.db.pg.dm.orm_models import Comment, Fora, ForumModerator, ForumTopic, Like, Token, User
from application.data_access.pg.access import PgClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 10
RETRY_DELAY_SECONDS = 3.0

TABLES: list[Any] = [User, Token, Fora, ForumModerator, Comment, ForumTopic, Like]

# dm's seeded fora (DM.Services.DataAccess/Migrations/20200120160032_Initial.cs):
# id, title, order, description, ViewPolicy, CreateTopicPolicy
FORA = [
    (
        "00000000-0000-0000-0000-000000000000",
        "Общий",
        0,
        'Обсуждения всех серьезных тем, которые не подходят под остальные форумы. Также тут можно оставить заявку на "сожжение" игры и просмотреть историю банов.',
        64,
        32,
    ),
    (
        "00000000-0000-0000-0000-000000000001",
        "Игровые системы",
        1,
        "Возникли сложности с освоением GURPS или DnD? Ищете подходящую систему правил для своей игры? Здесь можно найти ответ на любой вопрос связанный с игровыми системами.",
        64,
        32,
    ),
    (
        "00000000-0000-0000-0000-000000000002",
        "Набор игроков и поиск мастера",
        2,
        "Здесь можно проверить интерес к собственной задумке, найти и заранее записаться в чужую игру, и оставить анонс к своей готовящейся к выходу игре.",
        64,
        32,
    ),
    (
        "00000000-0000-0000-0000-000000000003",
        "Конкурсы",
        3,
        "Литературные и прочие конкурсы - неотъемлемая часть жизни DMа. Примите участие сами или проголосуйте за понравившегося участника.",
        64,
        32,
    ),
    (
        "00000000-0000-0000-0000-000000000004",
        "Под столом",
        4,
        'Анархия! Беспредел! Здесь можно обсуждать любую чехарду, узнать о мемах DMа, а также следить за анонсами новых "Интервью после полуночи"!',
        64,
        32,
    ),
    (
        "00000000-0000-0000-0000-000000000005",
        "Улучшение сайта",
        5,
        "Вам кажется, что на сайте что-то не так? Что-то можно сделать удобнее? Быстрее? Красивее? Мы рассматриваем все предложенные идеи и реализуем лучшие из них!",
        64,
        32,
    ),
    (
        "00000000-0000-0000-0000-000000000006",
        "Ошибки",
        6,
        "Если обнаружили ошибку - обязательно сообщите о ней нам на этом форуме, и мы всё обязательно исправим.",
        64,
        32,
    ),
    (
        "00000000-0000-0000-0000-000000000007",
        "Для новичков",
        7,
        "Только что зарегистрировались на нашем сайте? Именно здесь вы сможете получить ответы  на любые самые глупые вопросы. Дружелюбие на этом форуме просто зашкаливает!",
        64,
        32,
    ),
    ("00000000-0000-0000-0000-000000000008", "Новости проекта", 8, None, 64, 3),
    ("00000000-0000-0000-0000-000000000009", "Питомник", 10, None, 11, 11),
    ("00000000-0000-0000-0000-00000000000a", "Администрация", 11, None, 15, 15),
    ("00000000-0000-0000-0000-00000000000b", "Сердце подземелья", 12, None, 3, 3),
    ("00000000-0000-0000-0000-00000000000c", "Пещера троллей", 13, None, 1, 1),
]


async def _wait_for_postgres(client: PgClient) -> None:
    """Retry, as for ClickHouse: healthy is not yet ready."""
    last_error: Optional[Exception] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with client.session() as session:
                await session.execute(text("SELECT 1"))
            return
        except OperationalError as exc:
            last_error = exc
            logger.warning("Postgres not ready yet (attempt %s/%s): %s", attempt, MAX_ATTEMPTS, exc)
            await asyncio.sleep(RETRY_DELAY_SECONDS)
    raise RuntimeError(f"Postgres did not become ready after {MAX_ATTEMPTS} attempts") from last_error


async def main() -> None:
    client = PgClient()
    await client.connect()
    try:
        await _wait_for_postgres(client)
        assert client.engine is not None
        async with client.engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: User.metadata.create_all(
                    sync_conn, tables=[table.__table__ for table in TABLES], checkfirst=True
                )
            )
            await conn.execute(
                insert(Fora)
                .values(
                    [
                        {
                            "ForumId": i,
                            "Title": t,
                            "Order": o,
                            "Description": d,
                            "ViewPolicy": v,
                            "CreateTopicPolicy": c,
                        }
                        for i, t, o, d, v, c in FORA
                    ]
                )
                .on_conflict_do_nothing(index_elements=["ForumId"])
            )
        logger.info("Account and forum tables ready, fora seeded.")
    finally:
        await client.disconnect()


asyncio.run(main())
