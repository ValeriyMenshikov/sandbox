import math
import uuid
from dataclasses import dataclass
from typing import Optional

from nuke_di import Client

from application.services.dm.models import Paging
from application.services.search.index import SearchIndex
from application.services.search.model import EMPTY_GUID, ROLE_GUEST, FoundEntity

DEFAULT_PAGE_SIZE = 10


@dataclass
class SearchResult:
    entities: list[FoundEntity]
    total: int


def paging_of(total: int, entity_number: int, size: int) -> Paging:
    """The dm's PagingResult.Create."""
    return Paging(
        pages=math.ceil(total / size) if size > 0 else 0,
        current=max(1, math.ceil(entity_number / size)) if size > 0 else 1,
        size=size,
        number=min(max(1, entity_number), total),
        total=total,
    )


class SearchService(Client):
    """The dm's SearchService; dm's gRPC identity interceptor makes every caller a guest, hence the guest filter."""

    def __init__(self, index: SearchIndex) -> None:
        self._index = index

    async def search(
        self, query: Optional[str], types: Optional[list[int]] = None, skip: int = 0, size: int = DEFAULT_PAGE_SIZE
    ) -> SearchResult:
        if not query or not query.strip():
            return SearchResult([], 0)
        entities, total = await self._index.search(
            query, types or [], max(skip, 0), max(size, 0), [ROLE_GUEST], uuid.UUID(EMPTY_GUID)
        )
        return SearchResult(entities, total)
