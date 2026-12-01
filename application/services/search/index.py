"""The dm's IndexingRepository and SearchEngineRepository over the `dm_search` OpenSearch index."""

import uuid
from typing import Any, Optional

from nuke_di import Client
from opensearchpy.exceptions import NotFoundError

from application.services.search.client import OpenSearchClient
from application.services.search.model import (
    EMPTY_GUID,
    INDEX_NAME,
    FoundEntity,
    SearchDocument,
    SearchEntityType,
)

HIGHLIGHT_TAGS = {"pre_tags": ["<mark>"], "post_tags": ["</mark>"]}

# dm declares the analyzers and maps `text` on the first write (IndexingRepository.DeclareIndex); NEST's AutoMap
# gives guids `keyword`, enums `integer`. The `standard` token filter dm lists no longer exists in OpenSearch.
INDEX_BODY: dict[str, Any] = {
    "settings": {
        "analysis": {
            "analyzer": {
                "dm_analyzer": {
                    "type": "custom",
                    "char_filter": ["html_strip"],
                    "tokenizer": "standard",
                    "filter": ["lowercase", "stop"],
                },
                "dm_search_analyzer": {"type": "custom", "tokenizer": "standard", "filter": ["lowercase", "stop"]},
            }
        }
    },
    "mappings": {
        "properties": {
            "id": {"type": "keyword"},
            "parentEntityId": {"type": "keyword"},
            "entityType": {"type": "integer"},
            "title": {"type": "text", "fields": {"keyword": {"type": "keyword", "ignore_above": 256}}},
            "text": {"type": "text", "analyzer": "dm_analyzer", "search_analyzer": "dm_search_analyzer"},
            "authorizedRoles": {"type": "integer"},
            "authorizedUsers": {"type": "keyword"},
            "unauthorizedUsers": {"type": "keyword"},
        }
    },
}


def search_body(
    query: str, types: list[int], skip: int, take: int, roles: list[int], user_id: uuid.UUID
) -> dict[str, Any]:
    """The dm's SearchEngineRepository.Search: fuzzy match on text and title, title prefix, then the access filter.

    Like in dm the access filter is `roles OR authorizedUsers OR NOT unauthorizedUsers`, which a document that
    has no `unauthorizedUsers` always satisfies: it is how users (no roles at all) are found.
    """
    matching: dict[str, Any] = {
        "bool": {
            "should": [
                {"match": {"text": {"query": query, "fuzziness": 1, "boost": 1}}},
                {"match": {"title": {"query": query, "fuzziness": 1, "boost": 3}}},
                {"prefix": {"title": {"value": query, "boost": 2}}},
            ]
        }
    }
    must = [matching]
    if types:
        must.append({"terms": {"entityType": types}})
    authorized = {
        "bool": {
            "should": [
                {"terms": {"authorizedRoles": roles, "boost": 0}},
                {"terms": {"authorizedUsers": [str(user_id)], "boost": 0}},
                {"bool": {"must_not": [{"terms": {"unauthorizedUsers": [str(user_id)], "boost": 0}}]}},
            ]
        }
    }
    return {
        "_source": {"excludes": ["authorizedRoles", "authorizedUsers", "unauthorizedUsers"]},
        "query": {"bool": {"must": [*must, authorized]}},
        "sort": [{"_score": "desc"}],
        "highlight": {"fields": {"title": HIGHLIGHT_TAGS, "text": HIGHLIGHT_TAGS}},
        "from": skip,
        "size": take,
    }


def to_found(hit: dict[str, Any]) -> FoundEntity:
    source = hit["_source"]
    highlight = hit.get("highlight", {})
    title = source.get("title") or ""
    texts = [fragment for fragment in highlight.get("text", []) if fragment.strip()]
    return FoundEntity(
        id=uuid.UUID(source["id"]),
        type=SearchEntityType(source["entityType"]),
        found_title=highlight["title"][0] if highlight.get("title") else title,
        original_title=title,
        found_text="<br />".join(texts) if "text" in highlight else (source.get("text") or ""),
    )


class SearchIndex(Client):
    """Writes and queries the search index."""

    def __init__(self, opensearch: OpenSearchClient) -> None:
        self._opensearch = opensearch
        self._declared = False

    async def declare(self) -> None:
        """Creates the index with its mapping unless it exists."""
        if self._declared:
            return
        indices = self._opensearch.api.indices
        if not await indices.exists(index=INDEX_NAME):
            await indices.create(index=INDEX_NAME, body=INDEX_BODY)
        self._declared = True

    async def index(self, document: SearchDocument) -> None:
        await self.declare()
        await self._opensearch.api.index(index=INDEX_NAME, id=str(document.id), body=document.body())

    async def delete(self, entity_id: uuid.UUID) -> None:
        await self._opensearch.api.delete(index=INDEX_NAME, id=str(entity_id), ignore=[404])

    async def delete_by_parent(self, parent_id: uuid.UUID) -> None:
        await self._opensearch.api.delete_by_query(
            index=INDEX_NAME, body={"query": {"term": {"parentEntityId": str(parent_id)}}}, ignore=[404]
        )

    async def update_roles_by_parent(self, parent_id: uuid.UUID, roles: list[int]) -> None:
        await self._opensearch.api.update_by_query(
            index=INDEX_NAME,
            body={
                "query": {"term": {"parentEntityId": str(parent_id)}},
                "script": {"lang": "painless", "source": f"ctx._source.authorizedRoles = {roles}"},
            },
            ignore=[404],
        )

    async def search(
        self, query: str, types: list[int], skip: int, take: int, roles: list[int], user_id: Optional[uuid.UUID] = None
    ) -> tuple[list[FoundEntity], int]:
        body = search_body(query, types, skip, take, roles, user_id or uuid.UUID(EMPTY_GUID))
        try:
            response = await self._opensearch.api.search(index=INDEX_NAME, body=body)
        except NotFoundError:  # nothing is indexed yet; dm answers 500 here
            return [], 0
        return [to_found(hit) for hit in response["hits"]["hits"]], int(response["hits"]["total"]["value"])
