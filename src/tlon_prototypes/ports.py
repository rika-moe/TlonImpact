from typing import Protocol


class PrototypeError(ValueError):
    pass


class PrototypeSummary(Protocol):

    @property
    def name(self) -> str: ...

    @property
    def display_name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def trusted(self) -> bool: ...

    @property
    def author(self) -> str | None: ...

    @property
    def parent(self) -> str | None: ...

    @property
    def generation(self) -> int: ...

    @property
    def proposal_note(self) -> str | None: ...
