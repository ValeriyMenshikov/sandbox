"""DI.inject: an entrypoint receives its dependencies resolved by type hint.

`Client` is a singleton (cached across resolutions); its plain base `NotSingletonClient`
is not. This is the distinction the two base classes exist for.
"""

from typing import Tuple

from application.di import DI
from application.di.types import Client, NotSingletonClient


class SharedSingleton(Client):
    def __init__(self) -> None:
        self.marker = "singleton"


class FreshEachTime(NotSingletonClient):
    def __init__(self) -> None:
        self.marker = "not-singleton"


def entrypoint(singleton_dep: SharedSingleton, fresh_dep: FreshEachTime) -> Tuple[SharedSingleton, FreshEachTime]:
    return singleton_dep, fresh_dep


def test_inject_delivers_singleton_client_as_same_instance_across_injections() -> None:
    first_singleton, _ = DI.inject(entrypoint)()
    second_singleton, _ = DI.inject(entrypoint)()

    assert isinstance(first_singleton, SharedSingleton)
    assert first_singleton is second_singleton


def test_inject_delivers_notsingleton_client_as_fresh_instance_each_injection() -> None:
    _, first_fresh = DI.inject(entrypoint)()
    _, second_fresh = DI.inject(entrypoint)()

    assert isinstance(first_fresh, FreshEachTime)
    assert isinstance(second_fresh, FreshEachTime)
    assert first_fresh is not second_fresh
