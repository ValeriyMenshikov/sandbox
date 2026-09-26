import asyncio
import time

import httpx

from application.clients.brokers.rabbit.producer import RabbitClient


def _get_queue_stats_settled(name: str) -> dict:
    """Poll the Management API until its periodic stats-collector has run at least once.

    RabbitMQ's management plugin aggregates per-queue counters (`messages`, `messages_ready`,
    etc.) on its own internal interval, separate from the queue's actual (synchronous) creation.
    Querying `/api/queues/.../<name>` immediately after `declare_queue` -- i.e. against a queue
    that has never been observed by the stats collector before -- can return a payload that is
    missing the `messages` key entirely (reproduced reliably against a freshly started RabbitMQ
    with no prior history for this queue). This is a stats-propagation delay, not a sign the
    queue/topology is wrong -- `durable` is already present and correct on the very first
    response. Poll briefly for the aggregated fields to show up rather than asserting on a
    payload that hasn't settled yet.
    """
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
            pass  # connecting alone must be enough to create the topology -- Review Focus item 5
        finally:
            await client.disconnect()

    asyncio.run(_body())

    # Verify via the Management HTTP API (:15672), not just "no exception" -- the actual
    # observable property a lesson polling /api/queues would see.
    body = _get_queue_stats_settled("dm.mail.sender")
    assert body["durable"] is True
    assert body["messages"] == 0  # exists and empty -- not lazily created by a message


def test_publish_lands_the_exact_message_body_on_the_queue() -> None:
    async def _body() -> None:
        client = RabbitClient()
        await client.connect()
        try:
            await client.publish("dm.mail.sending", "", {"address": "a@b.invalid", "subject": "S", "body": "B"})
        finally:
            await client.disconnect()

    asyncio.run(_body())

    # `ack_requeue_false`, not `_true`: this must genuinely consume the message, not peek-and-
    # put-back. `dm.mail.sender` is durable and nothing else drains it during unit tests, so a
    # requeued message would sit there forever, breaking the *other* test in this file
    # (`test_connect_declares_durable_mail_topology_visible_in_management_api`'s `messages == 0`
    # assertion) on every subsequent run against the same RabbitMQ instance.
    # The Management API's `.../get` endpoint is a POST (it consumes messages, which GET must
    # not do) -- httpx.get() also has no `json=` parameter at all (GET/HEAD/OPTIONS intentionally
    # disallow a request body in httpx's API), so `httpx.get(..., json=...)` would raise a
    # TypeError before ever reaching the network.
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
