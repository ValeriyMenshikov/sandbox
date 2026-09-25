"""Fixture: a `fastapi_inject`-wrapped route in a PEP 563 module.

`from __future__ import annotations` makes every annotation in this file a string, with a
Pydantic-model body param and a `uuid.UUID` path param to exercise that.

This has to be a real module, not a function defined inline inside a test: `from __future__
import annotations` is a per-*module* compiler directive, so the regression it exists to catch
(`fastapi_inject` losing `__globals__`, which FastAPI needs to resolve string annotations under
PEP 563) can only be reproduced by importing an actual PEP-563 module, not by faking string
annotations on a function object built in a normal (non-PEP-563) test file.
"""

from __future__ import annotations

import uuid

from fastapi import FastAPI
from pydantic import BaseModel

from application.dependency.fastapi_di import fastapi_inject
from application.di.types import NotSingletonClient


class Body(BaseModel):
    name: str


class Dep(NotSingletonClient):
    def __init__(self) -> None:
        self.marker = "resolved"


@fastapi_inject
async def handler(dep: Dep, item_id: uuid.UUID, body: Body) -> Body:
    assert isinstance(dep, Dep)
    assert isinstance(item_id, uuid.UUID)
    return body


app = FastAPI()
app.post("/pep563/{item_id}")(handler)
