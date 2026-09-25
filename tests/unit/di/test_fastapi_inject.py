"""`fastapi_inject` (`application/dependency/fastapi_di.py`): make `DI.inject` FastAPI-safe.

The P1-2b brief assumed a `functools.partial`-wrapped route handler -- the shape `DI.inject`
returns -- would be transparent to FastAPI's own `inspect.signature`-based parameter
introspection: the DI-bound param simply would not be there any more, leaving FastAPI to
handle only what is left (pydantic body, `Header`/`Query` params). That assumption does not
hold in practice (every migrated `app.py` module failed to import with
`fastapi.exceptions.FastAPIError: Invalid args for response field!` until this shim was added).
This file proves why, and proves the fix, without needing FastAPI route registration to fail
to find that out.
"""

import functools
import inspect

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.dependency.fastapi_di import fastapi_inject
from application.di import DI
from application.di.core import Dependencies
from application.di.types import NotSingletonClient


class _Dep(NotSingletonClient):
    def __init__(self) -> None:
        self.marker = "resolved"


def test_functools_partial_keeps_keyword_bound_params_visible_with_a_default() -> None:
    """The brief's assumption, disproved directly -- not by reading the `functools` docs.

    `inspect.signature` on a `functools.partial` does *not* drop a keyword-bound parameter --
    it keeps it, keyword-only, with its default set to the bound value. This is exactly what
    made every migrated route's module fail to import: FastAPI saw a parameter of type
    `AdminService`/`KafkaProducer`/... with a concrete (non-`Depends`) default and tried to
    build a request-body field for it, which fails for a non-pydantic class.
    """

    def handler(dep: _Dep, other: int = 1) -> None:
        pass

    bound = functools.partial(handler, dep=_Dep())
    sig = inspect.signature(bound)

    assert "dep" in sig.parameters, "if this ever fails, functools.partial's behaviour changed upstream"
    assert sig.parameters["dep"].default is not inspect.Parameter.empty
    assert sig.parameters["dep"].kind is inspect.Parameter.KEYWORD_ONLY


def test_di_inject_alone_still_exposes_the_resolved_param_to_fastapi_introspection() -> None:
    """Raw `DI.inject` (no shim) reproduces the same visibility, on the real DI machinery."""
    deps = Dependencies()
    deps.resolve(_Dep)

    def handler(dep: _Dep, other: int = 1) -> None:
        pass

    injected = deps.inject(handler)

    assert "dep" in inspect.signature(injected).parameters


def test_fastapi_inject_strips_the_di_resolved_parameter_from_the_visible_signature() -> None:
    """`fastapi_inject` (against the real global `DI`) narrows the signature to just `other`."""

    def handler(dep: _Dep, other: int = 1) -> None:
        pass

    wrapped = fastapi_inject(handler)

    assert list(inspect.signature(wrapped).parameters) == ["other"]


def test_fastapi_inject_produces_a_signature_fastapi_can_build_routes_from() -> None:
    """End-to-end: a `fastapi_inject`-wrapped handler mounts and serves through real FastAPI.

    No infrastructure involved: `_Dep` is a plain `NotSingletonClient` with no I/O. This is the
    same shape every migrated route handler uses (`@router.get(...) @fastapi_inject async def
    handler(dep: SomeNotSingletonClient, query_param: int = ...)`), proved end to end instead
    of just by reading the code.
    """

    @fastapi_inject
    async def handler(dep: _Dep, other: int = 1) -> dict:
        assert isinstance(dep, _Dep)
        return {"other": other, "marker": dep.marker}

    remaining = inspect.signature(handler)
    assert list(remaining.parameters) == ["other"]

    app = FastAPI()
    app.get("/probe")(handler)
    client = TestClient(app)

    response = client.get("/probe", params={"other": 5})

    assert response.status_code == 200
    assert response.json() == {"other": 5, "marker": "resolved"}


def test_fastapi_inject_survives_pep563_annotations_with_pydantic_body_and_uuid_param() -> None:
    """Regression for review finding "Important 1".

    `functools.partial` has no `__globals__`, and plain `functools.update_wrapper` does not
    copy one onto it; FastAPI resolves string annotations (what every annotation in a
    `from __future__ import annotations` / PEP 563 module actually is) via
    `getattr(call, "__globals__", {})`. Against a bare partial that is always `{}`, so a
    Pydantic-model or `uuid.UUID`-typed param in a PEP-563 route module used to fail with a
    `pydantic.PydanticUserError` about an unresolved `ForwardRef` the moment it was registered
    on a real `FastAPI()` app -- this is a real module (`tests/unit/di/_fixtures/pep563_route.py`),
    not a function with a faked string annotation, because PEP 563 is a per-module directive.
    """
    from tests.unit.di._fixtures import pep563_route

    client = TestClient(pep563_route.app)
    item_id = "11111111-1111-1111-1111-111111111111"

    response = client.post(f"/pep563/{item_id}", json={"name": "widget"})

    assert response.status_code == 200, response.text
    assert response.json() == {"name": "widget"}


def test_fastapi_inject_narrowed_signature_survives_a_pre_existing_dunder_dict_entry() -> None:
    """Regression for review finding "Important 2".

    `functools.update_wrapper`'s default `updated=("__dict__",)` merges `func.__dict__` onto
    the partial's `__dict__`. If `func` itself already carries a `__signature__` entry in its
    own `__dict__` -- as if some other decorator had been stacked *underneath*
    `@fastapi_inject` and stashed one there (e.g. via `functools.wraps`) -- that merge used to
    silently clobber the narrowed `__signature__` this shim computes, re-exposing the
    DI-resolved parameter to FastAPI and reproducing the exact `FastAPIError`/
    `PydanticUserError` this shim exists to prevent. `fastapi_inject` now passes `updated=()`
    to `update_wrapper`, so this must hold regardless of what `func.__dict__` already contains.
    """

    def handler(dep: _Dep, other: int = 1) -> None:
        pass

    # Simulate a decorator stacked under `@fastapi_inject` that already populated
    # `handler.__dict__["__signature__"]` with something unrelated (and, notably, one that
    # still exposes `dep` -- exactly what must not win).
    handler.__signature__ = inspect.signature(handler)  # type: ignore[attr-defined]
    assert "__signature__" in handler.__dict__

    wrapped = fastapi_inject(handler)

    assert list(inspect.signature(wrapped).parameters) == ["other"]


def test_di_inject_raises_after_connect_still_applies_through_the_shim() -> None:
    """`fastapi_inject` must not swallow `DI.inject`'s `ConnectError` behaviour.

    `DI.inject` is meant to run at import time, before `DI.connect()`. Exercised against the
    real global `DI` (this file's directory autouse-flushes it around every test), connected
    just long enough to prove the guard, then disconnected -- no infra clients are actually
    reachable, `DI.connect()` here has nothing registered in `connect_clients` yet since
    nothing in this test resolved a singleton `Client` against it.

    `ConnectError` (`application/di/errors.py`) subclasses `SystemExit`, not `Exception` --
    `pytest.raises(Exception)` would silently fail to catch it, so this asserts the concrete
    type.
    """
    import asyncio

    from application.di.errors import ConnectError

    asyncio.run(DI.connect())

    def handler(dep: _Dep) -> None:
        pass

    try:
        with pytest.raises(ConnectError):
            fastapi_inject(handler)
    finally:
        asyncio.run(DI.disconnect())
