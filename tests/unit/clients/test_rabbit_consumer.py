"""Jamq's consuming semantics (ack, nack, qos) against mocked aio-pika objects."""

import asyncio
from typing import Any, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.clients.brokers.rabbit.consumer import ProcessResult, settle, subscribe
from application.clients.brokers.rabbit.topology import API_NOTIFICATIONS, NOTIFICATIONS


def _message(body: bytes = b'{"a": 1}') -> MagicMock:
    message = MagicMock()
    message.body = body
    message.routing_key = "key"
    message.ack = AsyncMock()
    message.nack = AsyncMock()
    return message


def _settle(message: MagicMock, handler: Any) -> None:
    asyncio.run(settle(message, handler))


def test_success_acks_and_hands_over_the_decoded_body() -> None:
    message, seen = _message(), []

    async def handler(body: dict) -> Optional[ProcessResult]:
        seen.append(body)
        return None

    _settle(message, handler)

    assert seen == [{"a": 1}]
    message.ack.assert_awaited_once_with()
    message.nack.assert_not_awaited()


def test_retry_nacks_with_requeue() -> None:
    message = _message()
    _settle(message, AsyncMock(return_value=ProcessResult.RETRY))
    message.nack.assert_awaited_once_with(requeue=True)
    message.ack.assert_not_awaited()


def test_failure_nacks_without_requeue() -> None:
    message = _message()
    _settle(message, AsyncMock(return_value=ProcessResult.FAILURE))
    message.nack.assert_awaited_once_with(requeue=False)


def test_exception_nacks_without_requeue() -> None:
    message = _message()
    _settle(message, AsyncMock(side_effect=RuntimeError("boom")))
    message.nack.assert_awaited_once_with(requeue=False)
    message.ack.assert_not_awaited()


def test_undecodable_body_nacks_without_requeue() -> None:
    message = _message(b"not json")
    _settle(message, AsyncMock())
    message.nack.assert_awaited_once_with(requeue=False)


@pytest.fixture
def rabbit_client() -> MagicMock:
    channel = MagicMock()
    channel.set_qos = AsyncMock()
    channel.declare_exchange = AsyncMock()
    queue = MagicMock()
    queue.bind = AsyncMock()
    queue.consume = AsyncMock(return_value="tag")
    channel.declare_queue = AsyncMock(return_value=queue)
    client = MagicMock()
    client.connection.channel = AsyncMock(return_value=channel)
    return client


def test_sequential_consumer_sets_global_prefetch_of_one(rabbit_client: MagicMock) -> None:
    subscription = asyncio.run(subscribe(rabbit_client, API_NOTIFICATIONS, AsyncMock()))
    channel = rabbit_client.connection.channel.return_value

    channel.set_qos.assert_awaited_once_with(prefetch_count=1, global_=True)
    assert subscription.consumer_tag == "tag"


def test_unmanaged_consumer_does_not_touch_qos(rabbit_client: MagicMock) -> None:
    asyncio.run(subscribe(rabbit_client, NOTIFICATIONS, AsyncMock()))
    channel = rabbit_client.connection.channel.return_value

    channel.set_qos.assert_not_awaited()


def test_subscription_messages_go_through_the_handler(rabbit_client: MagicMock) -> None:
    handler = AsyncMock(return_value=None)
    asyncio.run(subscribe(rabbit_client, NOTIFICATIONS, handler))
    channel = rabbit_client.connection.channel.return_value
    on_message = channel.declare_queue.return_value.consume.await_args.args[0]
    message = _message()

    asyncio.run(on_message(message))

    handler.assert_awaited_once_with({"a": 1})
    message.ack.assert_awaited_once_with()
