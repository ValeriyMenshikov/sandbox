from __future__ import annotations

from typing import Any

from application.di.logging import LOGGER, WrapLogger


class NotSingletonClient:
    _logger_obj: WrapLogger | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Sub init."""
        super().__init_subclass__(**kwargs)
        cls._logger_obj = LOGGER.register_component_by_name(f"{cls.__module__}.{cls.__name__}")

    @property
    def _logger(self) -> WrapLogger:
        return self._logger_obj  # type: ignore

    async def connect(self) -> None:
        """
        Переопределите этот метод чтобы сделать действие после __init__.
        """

    async def disconnect(self) -> None:
        """
        Переопределите этот метод чтобы сделать действие перед удалением объекта.
        """


class Client(NotSingletonClient):
    """
    Singleton клиент.

    Клиент для работы с DI,
    который кэшируется при резолвинге и каждый раз не создается
    для каждого потребителя
    """
