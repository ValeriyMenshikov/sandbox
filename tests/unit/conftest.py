import pytest
from nuke_di import Dependencies


@pytest.fixture(autouse=True)
def _clean_di(global_di: Dependencies) -> None:
    """Every unit test starts and ends with the global `DI` flushed."""
