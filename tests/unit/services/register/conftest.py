from typing import Iterator

import pytest

from application.di import DI


@pytest.fixture(autouse=True)
def _reset_di() -> Iterator[None]:
    """Same as tests/unit/services/account/conftest.py's fixture.

    That one is scoped to tests/unit/services/account/ only and does not reach this directory.
    `DI.mock` is a `setdefault`, so without a reset between tests, only the first test in this
    directory to call `DI.mock(AccountService, ...)` would actually register its fake; every
    later test would silently keep reusing the first test's mock.
    """
    DI.flush()
    yield
    DI.flush()
