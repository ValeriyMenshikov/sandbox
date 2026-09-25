"""Local shim over `application.logger`, standing in for the source di package's logging dependency.

The upstream di package this directory ports imports exactly three names from its own
logging package:

- `get_logger` (used in `core.py` to build a module-level logger)
- `LOGGER` and `WrapLogger` (used in `types.py`, where `Client`/`NotSingletonClient`
  subclasses get a per-class logger via `LOGGER.register_component_by_name(...)`, typed
  as `WrapLogger`)

The upstream `WrapLogger` additionally wires a component manager that gives every
component its own configurable log level; that machinery is out of scope for this port
(nothing in `application/di` depends on it). This shim only reproduces the surface the di
code above actually calls: `.debug()`/`.exception()` from `core.py`, and
`.register_component_by_name()` from `types.py`. It builds on the sandbox repo's existing
`application/logger.py` (loguru-based) rather than introducing a second, parallel logging
setup.
"""

from __future__ import annotations

from typing import Any

from application.logger import LOGGER as _ROOT_LOGGER
from application.logger import get_logger as _bind_logger


class WrapLogger:
    """Minimal stand-in for the upstream di package's `WrapLogger`.

    Proxies attribute access to the wrapped loguru logger, so log-level methods
    (`debug`, `info`, `exception`, ...) work as expected without reimplementing
    the upstream per-component level filtering.
    """

    def __init__(self, logger: Any) -> None:
        self._logger = logger

    def register_component_by_name(self, name: str) -> "WrapLogger":
        return WrapLogger(self._logger.bind(component=name))

    def __getattr__(self, item: str) -> Any:
        """Proxy for the wrapped loguru logger."""
        return getattr(self._logger, item)


LOGGER = WrapLogger(_ROOT_LOGGER)


def get_logger(name: str) -> WrapLogger:
    return WrapLogger(_bind_logger(name))
