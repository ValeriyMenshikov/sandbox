"""The dm forum on both surfaces: fora, topics, comments, likes, permissions, unread counters, `dm.events`.

Needs the stack and `docker compose --profile consumers up -d consumer-mail` (users are activated through the mail).
"""

import asyncio
import json
import time
from collections.abc import Callable, Iterator

import aio_pika
import httpx
import pytest

from tests.e2e.dm_helpers import active_user

pytestmark = pytest.mark.e2e

FORUM = "Общий"


@pytest.fixture(params=["http://localhost:5051", "http://localhost:8085/forum"])
def base(request: pytest.FixtureRequest, e2e_stack_ready: None) -> str:
    return str(request.param)


@pytest.fixture
def events() -> Iterator[Callable[[], list[dict]]]:
    """Call it to get the messages published to `dm.events` with a `forum.#` routing key so far."""
    received: list[dict] = []

    async def _bind() -> tuple[aio_pika.abc.AbstractRobustConnection, aio_pika.abc.AbstractQueue]:
        connection = await aio_pika.connect_robust("amqp://guest:guest@localhost:5672/")
        channel = await connection.channel()
        queue = await channel.declare_queue(exclusive=True)
        await queue.bind(await channel.get_exchange("dm.events"), routing_key="forum.#")
        return connection, queue

    loop = asyncio.new_event_loop()
    connection, queue = loop.run_until_complete(_bind())

    async def _drain() -> None:
        while (message := await queue.get(no_ack=True, fail=False)) is not None:
            received.append({"key": message.routing_key, **json.loads(message.body)})

    def collect() -> list[dict]:
        loop.run_until_complete(_drain())
        return received

    yield collect
    loop.run_until_complete(connection.close())
    loop.close()


def test_fora_are_seeded_and_visible_to_guests(base: str) -> None:
    fora = httpx.get(f"{base}/v1/fora", timeout=5).json()["resources"]
    assert [forum["id"] for forum in fora][:3] == ["Общий", "Игровые системы", "Набор игроков и поиск мастера"]
    assert "Администрация" not in {forum["id"] for forum in fora}

    missing = httpx.get(f"{base}/v1/fora/Нет такого", timeout=5)
    assert missing.status_code == 410
    assert missing.json()["title"] == "Forum Нет такого not found"


def test_topic_comment_and_like_flow(base: str) -> None:
    author, reader = (
        active_user(base.replace("/forum", "/accountV1")),
        active_user(base.replace("/forum", "/accountV1")),
    )

    assert httpx.post(f"{base}/v1/fora/{FORUM}/topics", json={"title": "x"}, timeout=5).status_code == 401
    empty = httpx.post(f"{base}/v1/fora/{FORUM}/topics", json={"title": ""}, headers=author.headers, timeout=5)
    assert empty.status_code == 400
    assert empty.json()["errors"] == {"Title": ["Empty"]}

    created = httpx.post(
        f"{base}/v1/fora/{FORUM}/topics",
        json={"title": "e2e topic", "description": "[b]bold[/b]"},
        headers=author.headers,
        timeout=5,
    )
    assert created.status_code == 201, created.text
    topic = created.json()["resource"]
    assert created.headers["Location"] == f"/v1/topics/{topic['id']}"
    assert topic["author"]["login"] == author.login
    assert topic["description"] == "<b>bold</b>"
    assert topic["forum"] == {"id": FORUM, "unreadTopicsCount": 0}
    topic_url = f"{base}/v1/topics/{topic['id']}"

    as_bb = httpx.get(topic_url, headers={"X-Dm-Bb-Render-Mode": "Bb"}, timeout=5).json()["resource"]
    assert as_bb["description"] == "[b]bold[/b]"
    listed = httpx.get(f"{base}/v1/fora/{FORUM}/topics", params={"size": 100}, timeout=5).json()
    assert topic["id"] in {t["id"] for t in listed["resources"]}
    assert listed["paging"]["size"] == 100

    comment = httpx.post(f"{topic_url}/comments", json={"text": "hello"}, headers=reader.headers, timeout=5)
    assert comment.status_code == 201, comment.text
    comment_url = f"{base}/v1/forum/comments/{comment.json()['resource']['id']}"
    assert httpx.get(topic_url, timeout=5).json()["resource"]["commentsCount"] == 1
    as_author = httpx.get(topic_url, headers=author.headers, timeout=5).json()["resource"]
    assert as_author["unreadCommentsCount"] == 1
    assert as_author["lastComment"]["author"]["login"] == reader.login
    assert httpx.delete(f"{topic_url}/comments/unread", headers=author.headers, timeout=5).status_code == 204
    assert httpx.get(topic_url, headers=author.headers, timeout=5).json()["resource"]["unreadCommentsCount"] == 0

    assert httpx.post(f"{topic_url}/likes", headers=author.headers, timeout=5).status_code == 403
    like = httpx.post(f"{topic_url}/likes", headers=reader.headers, timeout=5)
    assert like.status_code == 201
    assert like.json()["resource"]["login"] == reader.login
    assert httpx.post(f"{topic_url}/likes", headers=reader.headers, timeout=5).status_code == 409
    assert [u["login"] for u in httpx.get(topic_url, timeout=5).json()["resource"]["likes"]] == [reader.login]
    assert httpx.delete(f"{topic_url}/likes", headers=reader.headers, timeout=5).status_code == 204

    assert httpx.post(f"{comment_url}/likes", headers=author.headers, timeout=5).status_code == 201
    edited = httpx.patch(comment_url, json={"text": "edited"}, headers=reader.headers, timeout=5)
    assert edited.status_code == 200
    assert edited.json()["resource"]["text"] == "edited"
    assert "updated" in edited.json()["resource"]
    assert httpx.patch(comment_url, json={"text": "x"}, headers=author.headers, timeout=5).status_code == 403
    assert httpx.delete(comment_url, headers=reader.headers, timeout=5).status_code == 204
    assert httpx.get(comment_url, timeout=5).status_code == 410

    renamed = httpx.patch(topic_url, json={"title": "renamed"}, headers=author.headers, timeout=5)
    assert renamed.json()["resource"]["title"] == "renamed"
    assert httpx.patch(topic_url, json={"title": "x"}, headers=reader.headers, timeout=5).status_code == 403
    # Only an administrator or a moderator of the forum deletes topics
    assert httpx.delete(topic_url, headers=author.headers, timeout=5).status_code == 403


def test_forum_changes_publish_dm_events(base: str, events: Callable[[], list[dict]]) -> None:
    author = active_user(base.replace("/forum", "/accountV1"))
    created = httpx.post(f"{base}/v1/fora/{FORUM}/topics", json={"title": "events"}, headers=author.headers, timeout=5)
    topic_id = created.json()["resource"]["id"]
    httpx.post(f"{base}/v1/topics/{topic_id}/comments", json={"text": "c"}, headers=author.headers, timeout=5)

    time.sleep(1)
    received = events()
    assert {"key": "forum.topic.created", "type": 101, "entityId": topic_id} in received
    assert any(event["key"] == "forum.comment.created" and event["type"] == 111 for event in received)
