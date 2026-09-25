from typing import Iterator

import pytest

from application.di import DI


@pytest.fixture(autouse=True)
def _reset_di() -> Iterator[None]:
    """Reset the global `DI` singleton around every test.

    `DI.resolve`/`DI.mock` mutate module-level state (`DI.clients`, `DI.connect_clients`);
    without this, a singleton or a mock registered by one test would leak into the next.
    `flush()` is the real public API for clearing that state (it is also how a mock is
    "undone" once a test is done with it).
    """
    DI.flush()
    yield
    DI.flush()
