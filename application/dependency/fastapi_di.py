"""`setup()` of nuke-di starts only the clients of the root app's own routes, not of mounted apps.

`mount()` records the sub-app's client bindings on its `Mount` route, where the startup collects them.
`nuke_di_bindings` is internal to nuke-di: the version is pinned, `tests/unit/dependency/test_mount.py` guards it.
"""

from fastapi import FastAPI
from starlette.routing import Mount

NUKE_DI_BINDINGS = "nuke_di_bindings"


def mount(root: FastAPI, path: str, app: FastAPI) -> None:
    """`root.mount(path, app)`, with the clients of `app`'s routes started by `root`'s lifespan."""
    root.mount(path, app)
    mounted = root.router.routes[-1]
    assert isinstance(mounted, Mount) and mounted.app is app
    bindings = [binding for route in app.routes for binding in getattr(route, NUKE_DI_BINDINGS, ())]
    setattr(mounted, NUKE_DI_BINDINGS, bindings)
