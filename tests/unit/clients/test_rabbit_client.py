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


def test_connect_declares_durable_mail_topology_visible_in_management_api() -> None:
    async def _body() -> None:
        client = RabbitClient()
        await client.connect()
        try:
            pass  # connecting alone creates the topology
        finally:
            await client.disconnect()

    asyncio.run(_body())

    body = _get_queue_stats_settled("dm.mail.sender")
    assert body["durable"] is True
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
