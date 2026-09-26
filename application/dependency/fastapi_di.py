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

Two follow-up subtleties, found in code review, both handled below:

1. `functools.partial` has no `__globals__`, and plain `functools.update_wrapper` does not
   copy one onto it. FastAPI resolves *string* annotations (`from __future__ import
   annotations` / PEP 563 modules) via `globalns = getattr(call, "__globals__", {})` --
   against a bare partial that is always `{}`, so a PEP-563 route module with a Pydantic-model
   or `uuid.UUID`-typed param would fail with a `PydanticUserError` about an undefined
   `ForwardRef`, even though this exact migration's own routes happen not to trigger it (none
   of them are in a PEP-563 module -- yet; `application/data_access/pg/access.py` in this same
   diff *does* use `from __future__ import annotations`, so the idiom is already live in this
   codebase). Fixed by resolving every remaining parameter's (and the return type's) annotation
   through `typing.get_type_hints(func)` up front, so `__signature__` never carries a raw
   string/`ForwardRef` for FastAPI to fail to resolve in the first place -- independent of
   whatever `__globals__` ends up on `injected`. `__globals__` is set anyway, as a second,
   redundant line of defence, in case something downstream inspects it directly.
2. `functools.update_wrapper`'s default `updated=("__dict__",)` merges `func.__dict__` onto
   `injected.__dict__`. If `func` itself already carries a `__signature__` entry in its own
   `__dict__` (e.g. another decorator stacked *under* `@fastapi_inject` stashed one), that
   merge would clobber whatever narrowed `__signature__` this shim computed -- silently, and
   only when some future route stacks a second decorator under `fastapi_inject`, since every
   route in *this* diff decorates a bare `async def` with an empty `__dict__`. `updated=()`
   disables the `__dict__` merge outright (nothing here relies on inherited dict state), which
   removes the hazard structurally instead of leaving it to accidental ordering.

`application/di/` is a frozen port of the owner's nuke DI library and is not modified by this
shim; this lives beside the other FastAPI-integration glue in `application/dependency/`, and
still calls the real `DI.inject` underneath -- it does not reimplement any DI resolution logic.
"""

import functools
import inspect
import typing
from typing import Callable, TypeVar

from application.di import DI

F = TypeVar("F", bound=Callable)


def fastapi_inject(func: F) -> F:
    injected = DI.inject(func)
    assert isinstance(injected, functools.partial), "DI.inject is expected to return a functools.partial"

    # `updated=()`: see module docstring point 2. Must happen before `__signature__`/
    # `__globals__` are set below so nothing here can ever be clobbered by a merged
    # `func.__dict__`, regardless of decorator stacking order -- the point is that ordering
    # stops mattering at all, not that this particular order happens to be safe today.
    functools.update_wrapper(injected, func, updated=())

    # See module docstring point 1: resolve every remaining parameter's (and the return
    # type's) annotation eagerly via `get_type_hints`, so nothing string/`ForwardRef`-shaped
    # survives into `__signature__` for FastAPI to fail to resolve against a partial's
    # nonexistent `__globals__`.
    #
    # `include_extras=True` is required here: by default `get_type_hints` strips `Annotated`
    # metadata, which would silently discard e.g. `Header()`/`Query()` markers from any
    # `Annotated[Optional[str], Header()] = None`-style parameter that survives into the
    # rewritten `__signature__` -- FastAPI would then see a bare `Optional[str]` and treat the
    # parameter as a query param instead of a header. No route decorated with `fastapi_inject`
    # used `Header()`/`Annotated` before this was caught (task-12's `dm_app.py`'s
    # `x_dm_auth_token` params are the first), so this never surfaced previously.
    resolved_hints = typing.get_type_hints(func, include_extras=True)
    original_signature = inspect.signature(injected.func)
    remaining_params = [
        param.replace(annotation=resolved_hints.get(name, param.annotation))
        for name, param in original_signature.parameters.items()
        if name not in injected.keywords
    ]
    return_annotation = resolved_hints.get("return", original_signature.return_annotation)
    injected.__signature__ = original_signature.replace(  # type: ignore[attr-defined]
        parameters=remaining_params, return_annotation=return_annotation
    )
    # Redundant with the eager resolution above (nothing left in `__signature__` should ever
    # need it), kept as a second line of defence in case anything downstream consults
    # `call.__globals__` directly instead of going through the already-resolved annotations.
    injected.__globals__ = getattr(func, "__globals__", {})  # type: ignore[attr-defined]

    return injected  # type: ignore[return-value]
