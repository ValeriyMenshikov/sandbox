"""FastAPI-compatibility shim for `DI.inject` (`application/di/core.py`).

`DI.inject` returns `functools.partial(func, **resolved)` for every parameter whose type hint
is a `NotSingletonClient` subtype (see `application/di/core.py`'s `inject`/`_inspect`). The
brief for this migration assumed FastAPI's own parameter introspection -- `inspect.signature`,
which does support `functools.partial` -- would then simply not see those bound parameters.
That assumption does not hold: Python's `inspect.signature` keeps every *keyword*-bound
parameter of a partial *visible*, as a keyword-only parameter whose default is the
already-resolved value, rather than removing it (verified directly in
`tests/unit/di/test_fastapi_inject.py`, not just asserted here). FastAPI then tries to treat
that visible parameter as a request field -- since its type is not a Pydantic model or scalar
and it carries a concrete default (the actual `AdminService`/`KafkaProducer`/... instance, not
a `Depends(...)` sentinel), `fastapi.utils.create_model_field` raises `FastAPIError` at import
time for every route this migration touches.

`fastapi_inject` is `DI.inject` plus one extra step: after building the partial, rewrite its
`__signature__` to drop exactly the parameters `DI.inject` already bound, so FastAPI's own
introspection sees only what is left for *it* to resolve -- the pydantic body, `Header`,
`Query` params, the explicit `Depends`-permitted exception in the project's DI constraint.

`application/di/` is a frozen port of the owner's nuke DI library and is not modified by this
shim; this lives beside the other FastAPI-integration glue in `application/dependency/`, and
still calls the real `DI.inject` underneath -- it does not reimplement any DI resolution logic.
"""

import functools
import inspect
from typing import Callable, TypeVar

from application.di import DI

F = TypeVar("F", bound=Callable)


def fastapi_inject(func: F) -> F:
    injected = DI.inject(func)
    assert isinstance(injected, functools.partial), "DI.inject is expected to return a functools.partial"

    original_signature = inspect.signature(injected.func)
    remaining_params = [param for name, param in original_signature.parameters.items() if name not in injected.keywords]
    injected.__signature__ = original_signature.replace(parameters=remaining_params)  # type: ignore[attr-defined]

    # Cosmetic, not load-bearing: without this, FastAPI's OpenAPI generation names every
    # migrated route "Partial" (functools.partial's own class docstring) instead of the
    # handler's actual name/docstring, since a bare partial carries neither. update_wrapper
    # copies __name__/__doc__/__module__/__wrapped__ from the original handler onto the
    # partial; it does not touch __signature__, which is set explicitly above.
    functools.update_wrapper(injected, func)

    return injected  # type: ignore[return-value]
