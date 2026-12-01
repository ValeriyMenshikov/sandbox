import uuid
from typing import Optional

from fastapi.responses import JSONResponse
from nuke_di.fastapi import ClientRouter

from application.services.dm.models import DmModel, ListEnvelope, dm_json
from application.services.search.model import FoundEntity
from application.services.search.service import DEFAULT_PAGE_SIZE, SearchService, paging_of

# dm's SearchController: dm calls the search consumer over gRPC; here the same SearchService runs in-process
search_router = ClientRouter()


class SearchResultEntity(DmModel):
    id: uuid.UUID
    type: str
    found_title: str
    original_title: str
    found_text: str


def _entity(found: FoundEntity) -> SearchResultEntity:
    return SearchResultEntity(
        id=found.id,
        type=found.type.dm_name,
        found_title=found.found_title,
        original_title=found.original_title,
        found_text=found.found_text,
    )


@search_router.get("/v1/search", response_model=ListEnvelope[SearchResultEntity], tags=["Search"])
async def search(
    search_service: SearchService,
    query: Optional[str] = None,
    skip: Optional[int] = None,
    number: Optional[int] = None,
    size: Optional[int] = None,
) -> JSONResponse:
    # Like dm's controller: `number` is accepted by PagingQuery but never read
    skip = skip or 0
    size = DEFAULT_PAGE_SIZE if size is None else size
    result = await search_service.search(query, None, skip, size)
    return dm_json(
        ListEnvelope[SearchResultEntity](
            resources=[_entity(found) for found in result.entities],
            paging=paging_of(result.total, skip + 1, size),
        )
    )
