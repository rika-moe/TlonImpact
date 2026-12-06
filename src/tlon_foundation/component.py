from abc import ABC, abstractmethod

from tlon_foundation.logger import get_logger

logger = get_logger(__name__)


class Component(ABC):

    def __init__(self, name: str | None = None):
        self._name = name or self.__class__.__name__
        self._initialized = False
        self._started = False
        logger.debug("component_constructed", name=self._name)

    @property
    def name(self) -> str:
        return self._name

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def is_started(self) -> bool:
        return self._started

    @abstractmethod
    async def initialize(self) -> None:
        pass

    @abstractmethod
    async def shutdown(self) -> None:
        pass

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self._name}>"
