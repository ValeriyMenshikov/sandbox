import asyncio
import inspect
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Callable, Optional, Type, TypeVar, cast, get_type_hints
from unittest.mock import create_autospec

from application.di.errors import ConnectError, ConnectTimeoutError, InitializeDependencyError, InvalidSignatureError
from application.di.logging import get_logger
from application.di.options import DependenciesSettings
from application.di.types import Client, NotSingletonClient
from application.di.utils import isa, select_values, sname, walk_values

logger = get_logger(__name__)
isclient = isa(Client)
isnotsingleton = isa(NotSingletonClient)

CT = TypeVar("CT", bound=NotSingletonClient)


@dataclass(repr=False)
class Dependencies:
    clients: OrderedDict[Type[NotSingletonClient], NotSingletonClient] = field(default_factory=OrderedDict)
    connect_clients: list[NotSingletonClient] = field(default_factory=list)
    settings: DependenciesSettings = field(default_factory=DependenciesSettings)
    connected: bool = field(default=False, init=False)

    async def __aenter__(self) -> None:
        """Summary."""
        await self.connect()

    async def __aexit__(self, *args: Any) -> None:
        """Summary."""
        await self.disconnect()

    def flush(self) -> None:
        if self.connected is True:
            raise ConnectError("already connected")

        self.clients = OrderedDict()
        self.connect_clients = []

    async def connect(self) -> None:
        if self.connected is True:
            raise ConnectError("already connected")

        self.connected = True

        for client in self.connect_clients:
            name = sname(client)
            logger.debug(f"Connecting client {name}")
            try:
                await asyncio.wait_for(client.connect(), timeout=self.settings.connect_timeout)

            except asyncio.TimeoutError as exc:
                logger.exception(exc)
                raise ConnectTimeoutError(f"Timeout occurred connecting client {name}") from exc

            except Exception as e:
                logger.exception(e)
                raise ConnectError(f"Error occurred connecting client {name}") from e

    async def disconnect(self) -> None:
        if self.connected is False:
            raise ConnectError("already disconnected")

        self.connected = False

        for client in reversed(self.connect_clients):
            name = sname(client)
            logger.debug(f"Disconnecting client {name}")
            try:
                await client.disconnect()
            except Exception:
                # Клиент упал, но надо остановить остальные
                logger.exception(f"Failed to disconnect client {name}")

        self.flush()

    def resolve(self, cls: Type[CT]) -> CT:
        """
        Идемпотентная операция.
        """
        if self.connected is True:
            raise ConnectError("already connected")

        inst = self.clients.get(cls)
        if inst is not None:
            return cast(CT, inst)

        name = sname(cls)
        logger.debug(f'Resolving dependency "{name}"')

        # Клиент может быть в аннотации, но отсутствовать в __init__,
        # так мы понимаем, что это не _наш_ клиент
        type_hints = get_type_hints(cls.__init__)
        type_hints.pop("self", None)

        deps = select_values(isnotsingleton, type_hints)

        init = dict(walk_values(self.resolve, deps))
        try:
            inst = cast(CT, cls(**init))
        except Exception as e:
            logger.exception(e)
            raise InitializeDependencyError(f"Error occurred during initialize client {name}") from e

        if isclient(cls):
            self.clients[cls] = inst

        self.connect_clients.append(inst)
        return inst

    def inject(self, func: Callable) -> Callable:
        """
        note: Callable это функция или класс.
        """
        if self.connected is True:
            raise ConnectError("already connected")

        signature = self._inspect(func)
        return partial(func, **signature)

    def mock(self, cls: Type[CT], new: Optional[CT] = None) -> CT:
        if self.connected is True:
            raise ConnectError("already connected")
        return self.clients.setdefault(cls, new or create_autospec(cls))  # type: ignore

    def _inspect(self, func: Callable) -> dict[str, NotSingletonClient]:
        logger.debug(f'Parsing signature of func "{func.__name__}"')
        signature: dict[str, NotSingletonClient] = {}

        sig: dict[str, Any] = get_type_hints(func)
        sig.pop("return", None)

        for key, value in sig.items():
            if value is inspect.Parameter.empty:
                raise InvalidSignatureError("Arguments without type hints are restricted")

            if isnotsingleton(value):
                signature[key] = self.resolve(value)

        return signature


DI = Dependencies()
