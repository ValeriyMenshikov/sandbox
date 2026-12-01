import asyncio
import uuid
from typing import Any, Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from nuke_di import DI

from application.services.dm.events import Event
from application.services.search.app import search_router
from application.services.search.index import SearchIndex, search_body, to_found
from application.services.search.indexer import IndexingService
from application.services.search.model import (
    ROLE_ADMINISTRATOR,
    ROLE_GUEST,
    FoundEntity,
    SearchDocument,
    SearchEntityType,
    atomic_roles,
    authorized_roles,
)
from application.services.search.service import SearchResult, SearchService, paging_of
from application.services.search.source import CommentInfo, TopicInfo, UserInfo
from tests.unit.di_app import serve

ID = uuid.uuid4()
TOPIC_ID = uuid.uuid4()
GUEST_ID = uuid.UUID(int=0)


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def _indexer() -> tuple[IndexingService, AsyncMock, AsyncMock]:
    source, index = AsyncMock(), AsyncMock()
    return IndexingService(source=source, index=index), source, index


def test_policy_maps_to_dm_roles() -> None:
    assert authorized_roles(64) == [0, 1]
    assert authorized_roles(15) == [4, 16, 2]  # the RegularModerator policy flag is not read, like in dm
    assert authorized_roles(0) == []
    assert atomic_roles(0) == [ROLE_GUEST]
    assert atomic_roles(1 | 2) == [0, 1, 2]


def test_activated_user_is_indexed_with_login_and_name() -> None:
    indexer, source, index = _indexer()
    source.user.return_value = UserInfo(login="neo", name="Thomas")

    assert _run(indexer.handle(Event.ACTIVATED_USER.type, ID)) is True

    document = index.index.call_args.args[0]
    assert document.body() == {
        "id": str(ID),
        "parentEntityId": str(GUEST_ID),
        "entityType": 4,
        "title": "neo",
        "text": "Thomas",
    }


def test_new_topic_is_indexed_as_html_with_view_roles() -> None:
    indexer, source, index = _indexer()
    source.topic.return_value = TopicInfo(title="Hello", text="[b]bold[/b]", view_policy=64)

    _run(indexer.handle(Event.NEW_FORUM_TOPIC.type, TOPIC_ID))

    assert index.index.call_args.args[0].body() == {
        "id": str(TOPIC_ID),
        "parentEntityId": str(TOPIC_ID),
        "entityType": 1,
        "title": "Hello",
        "text": "<b>bold</b>",
        "authorizedRoles": [0, 1],
    }
    index.update_roles_by_parent.assert_not_called()


def test_changed_topic_updates_children_roles_then_reindexes() -> None:
    indexer, source, index = _indexer()
    source.topic.return_value = TopicInfo(title="T", text="x", view_policy=1)

    _run(indexer.handle(Event.CHANGED_FORUM_TOPIC.type, TOPIC_ID))

    index.update_roles_by_parent.assert_awaited_once_with(TOPIC_ID, [ROLE_ADMINISTRATOR])
    assert index.index.await_count == 1


def test_comments_are_indexed_under_their_topic() -> None:
    indexer, source, index = _indexer()
    source.comment.return_value = CommentInfo(text="hi", topic_id=TOPIC_ID, view_policy=64)

    for event in (Event.NEW_FORUM_COMMENT, Event.CHANGED_FORUM_COMMENT):
        _run(indexer.handle(event.type, ID))

    assert index.index.await_count == 2
    body = index.index.call_args.args[0].body()
    assert (body["parentEntityId"], body["entityType"], body["authorizedRoles"]) == (str(TOPIC_ID), 2, [0, 1])
    assert "title" not in body


def test_deletions_remove_by_id_and_by_parent() -> None:
    indexer, _, index = _indexer()

    _run(indexer.handle(Event.DELETED_FORUM_COMMENT.type, ID))
    _run(indexer.handle(Event.DELETED_FORUM_TOPIC.type, TOPIC_ID))

    index.delete.assert_awaited_once_with(ID)
    index.delete_by_parent.assert_awaited_once_with(TOPIC_ID)


def test_other_events_are_not_indexed() -> None:
    indexer, source, index = _indexer()

    assert _run(indexer.handle(Event.LIKED_TOPIC.type, ID)) is False
    assert not index.method_calls and not source.method_calls


def test_missing_entity_fails_the_message() -> None:
    indexer, source, _ = _indexer()
    source.topic.side_effect = LookupError("gone")

    with pytest.raises(LookupError):
        _run(indexer.handle(Event.NEW_FORUM_TOPIC.type, TOPIC_ID))


def test_search_query_matches_text_and_title_and_filters_access() -> None:
    body = search_body("мастер", [1, 2], 20, 10, [0], GUEST_ID)

    must = body["query"]["bool"]["must"]
    should = must[0]["bool"]["should"]
    assert should[0] == {"match": {"text": {"query": "мастер", "fuzziness": 1, "boost": 1}}}
    assert should[1]["match"]["title"]["boost"] == 3
    assert should[2] == {"prefix": {"title": {"value": "мастер", "boost": 2}}}
    assert must[1] == {"terms": {"entityType": [1, 2]}}
    access = must[2]["bool"]["should"]
    assert access[0]["terms"]["authorizedRoles"] == [0]
    assert access[1]["terms"]["authorizedUsers"] == [str(GUEST_ID)]
    assert "unauthorizedUsers" in access[2]["bool"]["must_not"][0]["terms"]
    assert (body["from"], body["size"]) == (20, 10)
    assert body["_source"]["excludes"] == ["authorizedRoles", "authorizedUsers", "unauthorizedUsers"]
    assert body["highlight"]["fields"]["title"]["pre_tags"] == ["<mark>"]


def test_search_query_without_types_has_no_type_filter() -> None:
    must = search_body("x", [], 0, 10, [0], GUEST_ID)["query"]["bool"]["must"]

    assert len(must) == 2


def test_hit_maps_highlights_over_the_source() -> None:
    hit = {
        "_source": {"id": str(ID), "entityType": 1, "title": "Title", "text": "<b>raw</b>"},
        "highlight": {"title": ["<mark>Title</mark>"], "text": ["a <mark>b</mark>", " ", "c"]},
    }
    assert to_found(hit) == FoundEntity(
        id=ID,
        type=SearchEntityType.FORUM_TOPIC,
        found_title="<mark>Title</mark>",
        original_title="Title",
        found_text="a <mark>b</mark><br />c",
    )

    plain = to_found({"_source": {"id": str(ID), "entityType": 4, "title": "neo", "text": "Thomas"}})
    assert (plain.found_title, plain.found_text) == ("neo", "Thomas")


def test_index_search_reads_hits_and_total() -> None:
    opensearch = AsyncMock()
    opensearch.api.search.return_value = {
        "hits": {"total": {"value": 7}, "hits": [{"_source": {"id": str(ID), "entityType": 4, "title": "neo"}}]}
    }

    entities, total = _run(SearchIndex(opensearch).search("neo", [], 0, 10, [0]))

    assert total == 7 and entities[0].original_title == "neo"
    assert opensearch.api.search.call_args.kwargs["index"] == "dm_search"


def test_index_declares_once_before_writing() -> None:
    opensearch = AsyncMock()
    opensearch.api.indices.exists.return_value = False
    index = SearchIndex(opensearch)
    document = SearchDocument(id=ID, entity_type=SearchEntityType.USER, title="neo")

    _run(index.index(document))
    _run(index.index(document))

    opensearch.api.indices.create.assert_awaited_once()
    assert opensearch.api.index.await_count == 2


def test_blank_query_does_not_reach_the_index() -> None:
    index = AsyncMock()

    assert _run(SearchService(index).search("  ")) == SearchResult([], 0)
    index.search.assert_not_called()


def test_dm_paging() -> None:
    paging = paging_of(25, 11, 10)
    assert (paging.pages, paging.current, paging.size, paging.number, paging.total) == (3, 2, 10, 11, 25)
    assert paging_of(0, 1, 10).number == 0


@pytest.fixture()
def search_service() -> Any:
    return DI.mock(SearchService)


@pytest.fixture()
def client(search_service: Any) -> Iterator[TestClient]:
    with TestClient(serve(search_router)) as client:
        yield client


def test_route_returns_a_dm_list_envelope(client: TestClient, search_service: Any) -> None:
    found = FoundEntity(ID, SearchEntityType.FORUM_COMMENT, "", "", "found <mark>x</mark>")
    search_service.search = AsyncMock(return_value=SearchResult([found], 11))

    response = client.get("/v1/search", params={"query": "x", "skip": 10, "size": 5})

    assert response.status_code == 200
    entity = {
        "id": str(ID),
        "type": "ForumComment",
        "foundTitle": "",
        "originalTitle": "",
        "foundText": "found <mark>x</mark>",
    }
    assert response.json() == {
        "resources": [entity],
        "paging": {"pages": 3, "current": 3, "size": 5, "number": 11, "total": 11},
    }
    search_service.search.assert_awaited_once_with("x", None, 10, 5)


def test_route_defaults_to_the_first_page_of_ten(client: TestClient, search_service: Any) -> None:
    search_service.search = AsyncMock(return_value=SearchResult([], 0))

    response = client.get("/v1/search")

    assert response.json()["paging"] == {"pages": 0, "current": 1, "size": 10, "number": 0, "total": 0}
    search_service.search.assert_awaited_once_with(None, None, 0, 10)


def test_indexed_events_are_the_search_engine_queue_bindings() -> None:
    from application.clients.brokers.rabbit.topology import SEARCH_ENGINE
    from application.services.search.indexer import INDEXED_EVENTS

    assert {event.routing_key for event in INDEXED_EVENTS} == set(SEARCH_ENGINE.routing_keys)
