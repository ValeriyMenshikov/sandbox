"""dm's search: `dm.events` -> consumer -> OpenSearch, read back over `GET /v1/search` and the gRPC on :5052.

Needs the stack and `docker compose --profile consumers up -d consumer-mail consumer-search-indexer`.
"""

import time
import uuid
from collections.abc import Callable
from typing import Any

import grpc
import httpx
import pytest

from application.clients.grpc.search import search_pb2
from application.clients.grpc.search.search_pb2_grpc import SearchEngineStub
from tests.e2e.dm_helpers import active_user

pytestmark = pytest.mark.e2e

BASE = "http://localhost:5051"
FORUM = "Общий"
INDEX_TIMEOUT = 15


def _poll(check: Callable[[], Any], what: str) -> Any:
    deadline = time.monotonic() + INDEX_TIMEOUT
    while time.monotonic() < deadline:
        if found := check():
            return found
        time.sleep(0.5)
    raise AssertionError(f"{what} was not indexed in {INDEX_TIMEOUT}s: is consumer-search-indexer running?")


def _search(query: str) -> list[dict]:
    response = httpx.get(f"{BASE}/v1/search", params={"query": query}, timeout=5)
    assert response.status_code == 200, response.text
    return list(response.json()["resources"])


def test_topic_and_comment_are_searchable(e2e_stack_ready: None) -> None:
    user = active_user(BASE)
    word = f"zq{uuid.uuid4().hex[:12]}"
    created = httpx.post(
        f"{BASE}/v1/fora/{FORUM}/topics",
        json={"title": f"search {word}", "description": "[b]indexed[/b] body"},
        headers=user.headers,
        timeout=5,
    )
    assert created.status_code == 201, created.text
    topic_id = created.json()["resource"]["id"]
    comment_word = f"cm{uuid.uuid4().hex[:12]}"
    comment = httpx.post(
        f"{BASE}/v1/topics/{topic_id}/comments", json={"text": comment_word}, headers=user.headers, timeout=5
    )
    assert comment.status_code == 201, comment.text
    comment_id = comment.json()["resource"]["id"]

    topics = _poll(lambda: [e for e in _search(word) if e["id"] == topic_id], "the topic")
    assert topics[0]["type"] == "ForumTopic"
    assert topics[0]["originalTitle"] == f"search {word}"
    assert "<mark>" in topics[0]["foundTitle"]

    comments = _poll(lambda: [e for e in _search(comment_word) if e["id"] == comment_id], "the comment")
    assert comments[0]["type"] == "ForumComment"
    assert comment_word in comments[0]["foundText"]

    envelope = httpx.get(f"{BASE}/v1/search", params={"query": word, "size": 5}, timeout=5).json()
    assert envelope["paging"]["size"] == 5
    assert envelope["paging"]["total"] >= 1

    with grpc.insecure_channel("localhost:5052") as channel:
        response = SearchEngineStub(channel).Search(
            search_pb2.SearchRequest(query=word, searchAcross=[search_pb2.FORUM_TOPIC], size=10), timeout=5
        )
    assert response.total >= 1
    assert topic_id in {entity.id for entity in response.entities}
    assert {entity.type for entity in response.entities} == {search_pb2.FORUM_TOPIC}

    # A renamed topic is reindexed (dm: TopicChangedIndexer); only staff may delete topics, so no removal here
    renamed = f"renamed{word}"
    patched = httpx.patch(f"{BASE}/v1/topics/{topic_id}", json={"title": renamed}, headers=user.headers, timeout=5)
    assert patched.status_code == 200
    _poll(lambda: any(e["id"] == topic_id for e in _search(renamed)), "the renamed topic")


def test_blank_query_finds_nothing(e2e_stack_ready: None) -> None:
    response = httpx.get(f"{BASE}/v1/search", params={"query": " "}, timeout=5)
    assert response.status_code == 200
    assert response.json()["resources"] == []
