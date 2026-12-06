from collections.abc import Callable, Sequence
from typing import Any

from tlon_prototypes.ports import PrototypeSummary


class PrototypeCatalog:

    def __init__(self, lister: Callable[[], Sequence[PrototypeSummary]]) -> None:
        self._lister = lister

    async def execute(self, **kwargs: Any) -> list[dict[str, Any]]:
        prototypes = self._lister()
        data = [
            {
                "name": proto.name,
                "display_name": proto.display_name,
                "description": proto.description,
                "trusted": proto.trusted,
                "parent": proto.parent,
                "generation": proto.generation,
            }
            for proto in prototypes
        ]
        if not data:
            return []
        return data
