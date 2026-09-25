"""DI.mock: a mocked dependency reaches the entrypoint, and does not leak once undone."""

from unittest.mock import Mock

from application.di import DI
from application.di.types import Client


class MockTarget(Client):
    def __init__(self) -> None:
        self.origin = "real"


def entrypoint(dep: MockTarget) -> MockTarget:
    return dep


def test_mocked_dependency_is_delivered_to_the_entrypoint() -> None:
    mock_instance = Mock(spec=MockTarget)
    mock_instance.origin = "mocked"

    returned = DI.mock(MockTarget, mock_instance)

    assert returned is mock_instance

    result = DI.inject(entrypoint)()

    assert result is mock_instance
    assert result.origin == "mocked"


def test_mocked_dependency_does_not_leak_once_undone_via_flush() -> None:
    mock_instance = Mock(spec=MockTarget)
    mock_instance.origin = "mocked"
    DI.mock(MockTarget, mock_instance)

    DI.flush()

    result = DI.inject(entrypoint)()

    assert result is not mock_instance
    assert isinstance(result, MockTarget)
    assert result.origin == "real"
