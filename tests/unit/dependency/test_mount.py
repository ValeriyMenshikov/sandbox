import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nuke_di import Client, Dependencies
from nuke_di.fastapi import ClientRouter, setup

from application.dependency.fastapi_di import mount


class Database(Client):
    def __init__(self) -> None:
        self.connected = False

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False


class UserService(Client):
    def __init__(self, database: Database) -> None:
        self.database = database


def _sub_app(di: Dependencies) -> FastAPI:
    router = ClientRouter(container=di)

    @router.get("/users/{user_id}")
    async def get_user(user_id: int, users: UserService) -> dict:
        return {"user_id": user_id, "connected": users.database.connected}

    app = FastAPI()
    app.include_router(router)
    return app


def test_mounted_route_gets_the_clients_the_root_app_started(di: Dependencies) -> None:
    root = FastAPI()
    setup(root, di)
    mount(root, "/sub", _sub_app(di))

    with TestClient(root) as client:
        response = client.get("/sub/users/7")
        database = di.resolve(Database)

    assert response.status_code == 200, response.text
    assert response.json() == {"user_id": 7, "connected": True}
    assert database.connected is False


def test_mounted_route_takes_a_replacement(di: Dependencies) -> None:
    class FakeUserService(UserService):
        def __init__(self) -> None:
            self.database = Database()

    root = FastAPI()
    setup(root, di)
    mount(root, "/sub", _sub_app(di))

    with di.override(UserService, FakeUserService()), TestClient(root) as client:
        response = client.get("/sub/users/7")

    assert response.json() == {"user_id": 7, "connected": False}


def test_plain_mount_still_misses_the_clients(di: Dependencies) -> None:
    """Canary: once this fails, nuke-di follows mounts itself and `mount()` can go."""
    root = FastAPI()
    setup(root, di)
    root.mount("/sub", _sub_app(di))

    with TestClient(root) as client, pytest.raises(RuntimeError, match="not"):
        client.get("/sub/users/7")
