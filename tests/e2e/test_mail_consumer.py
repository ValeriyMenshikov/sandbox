"""A message published to `dm.mail.sending` reaches mailhog through `consumer-mail` (live stack)."""

import json
import time

import httpx
import pytest

pytestmark = pytest.mark.e2e


def test_message_on_mail_queue_arrives_in_mailhog(e2e_stack_ready: None) -> None:
    publish_response = httpx.post(
        "http://localhost:15672/api/exchanges/%2f/dm.mail.sending/publish",
        auth=("guest", "guest"),
        json={
            "properties": {},
            "routing_key": "",
            "payload": json.dumps(
                {"address": "consumer-smoketest@example.invalid", "subject": "e2e subject", "body": "e2e body"}
            ),
            "payload_encoding": "string",
        },
        timeout=5,
    )
    assert publish_response.status_code == 200

    deadline = time.monotonic() + 10
    found = False
    while time.monotonic() < deadline:
        messages = httpx.get("http://localhost:5025/api/v2/messages", timeout=5).json()
        found = any(m["Content"]["Headers"].get("Subject", [""])[0] == "e2e subject" for m in messages.get("items", []))
        if found:
            break
        time.sleep(0.5)

    assert found, "consumer did not deliver the RMQ message to mailhog within 10s"
