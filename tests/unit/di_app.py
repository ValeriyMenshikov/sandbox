from fastapi import APIRouter, FastAPI
from nuke_di.fastapi import setup

from application.dependency.fastapi_di import mount
from application.services.dm import problems


def serve(target: FastAPI | APIRouter, path: str = "") -> FastAPI:
    """A root app set up like `main_app`, mounting the app `target` at `path` or including the router.

    Run it in `with TestClient(...)`: the startup resolves and connects its clients, `DI.mock()` replacements included.
    """
    root = FastAPI()
    setup(root)
    problems.install(root)
    if isinstance(target, FastAPI):
        mount(root, path, target)
    else:
        root.include_router(target, prefix=path)
    return root
