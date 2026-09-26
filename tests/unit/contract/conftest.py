from typing import Iterator

import pytest

from application.di import DI


@pytest.fixture(autouse=True)
def _reset_di() -> Iterator[None]:
    """Reset DI before/after each test.

    Same reasoning as tests/unit/services/account/conftest.py (Task 12): `DI.mock` is a
    `setdefault`, not an overwrite, and this directory is not covered by that other conftest
    (pytest conftest scoping is directory-tree-based).
    """
    DI.flush()
    yield
    DI.flush()
