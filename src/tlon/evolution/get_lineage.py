from collections.abc import Callable
from typing import Any

from tlon_operations.schema import RejectedError
from tlon_prototypes.ports import PrototypeError


class PrototypeLineage:

    def __init__(self, lineage: Callable[[str], list[dict[str, Any]]]) -> None:
        self._lineage = lineage

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        name: str = kwargs["name"]
        try:
            chain = self._lineage(name)
        except PrototypeError as e:
            raise RejectedError(str(e), {}) from e
        return {"lineage": chain}
