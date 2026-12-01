import asyncio
import time

import httpx

from application.clients.brokers.rabbit.producer import RabbitClient


def _get_queue_stats_settled(name: str) -> dict:
    """The Management API reports queue counters only after its stats collector has seen the queue."""
    deadline = time.monotonic() + 5
    body: dict = {}
    while time.monotonic() < deadline:
        response = httpx.get(f"http://localhost:15672/api/queues/%2f/{name}", auth=("guest", "guest"), timeout=5)
        assert response.status_code == 200
        body = response.json()
        if "messages" in body:
            return body
        time.sleep(0.2)
    return body


def _management(path: str) -> list | dict:
    response = httpx.get(f"http://localhost:15672/api/{path}", auth=("guest", "guest"), timeout=5)
    assert response.status_code == 200
    return response.json()


def test_connect_declares_dms_whole_durable_topology_visible_in_management_api() -> None:
    async def _body() -> None:
        client = RabbitClient()
        await client.connect()
        await client.disconnect()  # connecting alone creates the topology

    asyncio.run(_body())

    exchanges = {e["name"]: e for e in _management("exchanges/%2f")}
    for name, exchange_type in {
        "dm.mail.sending": "topic",
        "dm.mail.unsent": "fanout",
        "dm.events": "topic",
        "dm.notifications.sent": "topic",
    }.items():
        assert exchanges[name]["type"] == exchange_type
        assert exchanges[name]["durable"] is True
        assert exchanges[name]["auto_delete"] is False

    queues = {q["name"]: q for q in _management("queues/%2f")}
    expected_arguments = {
        "dm.mail.sender": {"x-dead-letter-exchange": "dm.mail.unsent", "x-dead-letter-routing-key": "dm.mail.sender"},
        "dm.mail.unsent-dlq": {},
        "dm.search-engine": {},
        "dm.notifications": {},
    }
    for name, arguments in expected_arguments.items():
        assert queues[name]["durable"] is True
        assert queues[name]["exclusive"] is False
        assert queues[name]["auto_delete"] is False
        assert queues[name]["arguments"] == arguments

    bindings = {
        queue: sorted(
            (b["source"], b["routing_key"]) for b in _management(f"queues/%2f/{queue}/bindings") if b["source"]
        )
        for queue in expected_arguments
    }
    assert bindings["dm.mail.sender"] == [("dm.mail.sending", "#")]
    assert bindings["dm.mail.unsent-dlq"] == [("dm.mail.unsent", "")]
    assert bindings["dm.search-engine"] == sorted(
        ("dm.events", key)
        for key in (
            "community.user.activated",
            "forum.comment.created",
            "forum.comment.changed",
            "forum.comment.deleted",
            "forum.topic.created",
            "forum.topic.changed",
            "forum.topic.deleted",
        )
    )
    assert bindings["dm.notifications"] == sorted(
        ("dm.events", key)
        for key in (
            "community.user.activated",
            "forum.comment.created",
            "forum.comment.changed",
            "forum.comment.deleted",
            "forum.comment.liked",
            "forum.topic.created",
            "forum.topic.changed",
            "forum.topic.deleted",
            "game.character.created",
            "forum.topic.liked",
        )
    )

    body = _get_queue_stats_settled("dm.mail.sender")
    assert body["messages"] == 0  # exists before any message


def test_publish_lands_the_exact_message_body_on_the_queue() -> None:
    async def _body() -> None:
        client = RabbitClient()
        await client.connect()
        try:
            await client.publish("dm.mail.sending", "", {"address": "a@b.invalid", "subject": "S", "body": "B"})
        finally:
            await client.disconnect()

    asyncio.run(_body())

    # Consumed, not requeued: a leftover message would break the test above on the next run
    response = httpx.post(
        "http://localhost:15672/api/queues/%2f/dm.mail.sender/get",
        auth=("guest", "guest"),
        json={"count": 1, "ackmode": "ack_requeue_false", "encoding": "auto"},
        timeout=5,
    )
    assert response.status_code == 200
    messages = response.json()
    assert len(messages) == 1
    import json as jsonlib

    payload = jsonlib.loads(messages[0]["payload"])
    assert payload == {"address": "a@b.invalid", "subject": "S", "body": "B"}
