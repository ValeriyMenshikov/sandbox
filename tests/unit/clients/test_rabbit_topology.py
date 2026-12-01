"""Declarations of dm's RabbitMQ topology against a mocked aio-pika channel: no broker needed."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from aio_pika import ExchangeType

from application.clients.brokers.rabbit.topology import (
    API_NOTIFICATIONS,
    MAIL_SENDER,
    NOTIFICATIONS,
    SEARCH_ENGINE,
    declare_consumer,
    declare_durable_topology,
)


def _named(name: str, **attributes: Any) -> MagicMock:
    mock = MagicMock(**attributes)
    mock.name = name
    return mock


def _channel_keeping_queues() -> MagicMock:
    channel = MagicMock()
    channel.queues = []
    channel.declare_exchange = AsyncMock(side_effect=lambda name, *_a, **_k: _named(name))

    async def declare_queue(name: str, **_kwargs: Any) -> MagicMock:
        queue = _named(name, bind=AsyncMock())
        channel.queues.append(queue)
        return queue

    channel.declare_queue = AsyncMock(side_effect=declare_queue)
    return channel


def _exchanges(channel: MagicMock) -> dict[str, tuple[ExchangeType, bool]]:
    return {c.args[0]: (c.args[1], c.kwargs["durable"]) for c in channel.declare_exchange.await_args_list}


def _queues(channel: MagicMock) -> dict[str, dict[str, Any]]:
    return {c.args[0]: c.kwargs for c in channel.declare_queue.await_args_list}


def test_durable_topology_declares_every_exchange_and_queue_of_dm() -> None:
    channel = _channel_keeping_queues()
    asyncio.run(declare_durable_topology(channel))

    assert _exchanges(channel) == {
        "dm.mail.sending": (ExchangeType.TOPIC, True),
        "dm.events": (ExchangeType.TOPIC, True),
        "dm.notifications.sent": (ExchangeType.TOPIC, True),
        "dm.mail.unsent": (ExchangeType.FANOUT, True),
    }
    assert _queues(channel) == {
        "dm.mail.unsent-dlq": {"durable": True},
        "dm.mail.sender": {
            "durable": True,
            "exclusive": False,
            "arguments": {"x-dead-letter-exchange": "dm.mail.unsent", "x-dead-letter-routing-key": "dm.mail.sender"},
        },
        "dm.search-engine": {"durable": True, "exclusive": False, "arguments": None},
        "dm.notifications": {"durable": True, "exclusive": False, "arguments": None},
    }


def _bound(channel: MagicMock, queue: str) -> list[tuple[str, str]]:
    index = [c.args[0] for c in channel.declare_queue.await_args_list].index(queue)
    return [(c.args[0].name, c.kwargs["routing_key"]) for c in channel.queues[index].bind.await_args_list]


def test_mail_sender_dead_letters_to_a_fanout_queue_and_binds_everything() -> None:
    channel = _channel_keeping_queues()
    asyncio.run(declare_consumer(channel, MAIL_SENDER))

    assert _bound(channel, "dm.mail.unsent-dlq") == [("dm.mail.unsent", "")]
    assert _bound(channel, "dm.mail.sender") == [("dm.mail.sending", "#")]


def test_search_engine_and_notifications_bind_their_event_routing_keys() -> None:
    channel = _channel_keeping_queues()
    asyncio.run(declare_consumer(channel, SEARCH_ENGINE))
    asyncio.run(declare_consumer(channel, NOTIFICATIONS))

    assert _bound(channel, "dm.search-engine") == [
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
    ]
    assert _bound(channel, "dm.notifications") == [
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
    ]


def test_exclusive_api_queue_gets_a_random_suffix_and_dead_letters_nowhere() -> None:
    first, second = _channel_keeping_queues(), _channel_keeping_queues()
    asyncio.run(declare_consumer(first, API_NOTIFICATIONS))
    asyncio.run(declare_consumer(second, API_NOTIFICATIONS))

    name = first.queues[0].name
    assert name.startswith("dm.notifications.api-")
    assert name != second.queues[0].name
    assert first.declare_queue.await_args.kwargs == {"durable": True, "exclusive": True, "arguments": None}
    assert [c.args[:2] for c in first.declare_exchange.await_args_list] == [
        ("dm.notifications.sent", ExchangeType.TOPIC)
    ]
    assert [(c.args[0].name, c.kwargs["routing_key"]) for c in first.queues[0].bind.await_args_list] == [
        ("dm.notifications.sent", "#")
    ]
