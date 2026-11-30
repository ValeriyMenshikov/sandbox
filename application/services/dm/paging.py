"""dm's PagingData / PagingResult: `skip` or `number` selects the page, `size` its length."""

import math
from dataclasses import dataclass
from typing import Optional

from application.services.dm.models import Paging

DEFAULT_PAGE_SIZE = 10


@dataclass(frozen=True)
class Page:
    skip: int
    take: int
    paging: Paging


def page(total: int, skip: Optional[int], number: Optional[int], size: Optional[int]) -> Page:
    page_size = max(size if size is not None else DEFAULT_PAGE_SIZE, 0) or DEFAULT_PAGE_SIZE
    by_number = number is not None or skip is None
    entity_number = (number or 1) if by_number else skip + 1  # type: ignore[operator]
    current = max(1, math.ceil(entity_number / page_size))
    paging = Paging(
        pages=math.ceil(total / page_size),
        current=current,
        size=page_size,
        number=min(max(1, entity_number), total),
        total=total,
    )
    return Page(skip=(current - 1) * page_size if by_number else skip, take=page_size, paging=paging)  # type: ignore[arg-type]
