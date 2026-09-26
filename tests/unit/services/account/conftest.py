from typing import Iterator

import pytest

from application.di import DI


@pytest.fixture(autouse=True)
def _reset_di() -> Iterator[None]:
    """Same as tests/unit/di/conftest.py's fixture -- that one is scoped to tests/unit/di/ only.

    and does not reach this directory. `DI.mock` is a `setdefault`, so without a reset between
    tests, only the first test in this file to call `DI.mock(AccountService, ...)` would actually
    register its fake; every later test would silently keep reusing the first test's mock.
    """
    DI.flush()
    yield
    DI.flush()
