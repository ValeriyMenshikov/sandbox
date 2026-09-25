"""Резолв по type hints: Dependencies.resolve builds a dependency graph from annotations."""

import pytest

from application.di import Dependencies, NotSingletonClient
from application.di.errors import InitializeDependencyError
from application.di.types import Client


class Leaf(Client):
    def __init__(self) -> None:
        self.value = "leaf"


class Branch(NotSingletonClient):
    def __init__(self, leaf: Leaf) -> None:
        self.leaf = leaf


class Unrelated:
    """Not part of the di hierarchy: used to prove a mis-annotated dependency fails."""

    def __init__(self) -> None:
        self.value = "unrelated"


class Misannotated(NotSingletonClient):
    def __init__(self, missing: Unrelated) -> None:
        self.missing = missing


def test_resolve_builds_dependency_from_type_hint() -> None:
    deps = Dependencies()

    branch = deps.resolve(Branch)

    assert isinstance(branch.leaf, Leaf)
    assert branch.leaf.value == "leaf"


def test_resolve_of_misannotated_dependency_raises_initialize_dependency_error() -> None:
    deps = Dependencies()

    with pytest.raises(InitializeDependencyError):
        deps.resolve(Misannotated)
