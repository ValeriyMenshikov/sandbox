"""dm's JSON conventions: camelCase, nulls omitted, `Envelope` / `ListEnvelope`."""

from typing import Any, Generic, Optional, TypeVar

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class DmModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class Paging(DmModel):
    pages: int
    current: int
    size: int
    number: int
    total: int


class Envelope(DmModel, Generic[T]):
    resource: T
    metadata: Optional[Any] = None


class ListEnvelope(DmModel, Generic[T]):
    resources: list[T]
    paging: Optional[Paging] = None


def dm_json(model: DmModel, status_code: int = 200, headers: Optional[dict[str, str]] = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=model.dump(), headers=headers)
