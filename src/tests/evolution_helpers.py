from typing import Any

from tlon_operations.adapters import OperationTool
from tlon_operations.core import CallContext, OperationExecutor, OperationRegistry
from tlon_server.runtime.operations.evolution import EvolutionService, make_evolution_operations
from tlon_server.runtime.operations.prototypes.get_lineage import PrototypeLineage
from tlon_server.runtime.operations.prototypes.list_prototypes import PrototypeCatalog
from tlon_server.runtime.operations.prototypes.list_staging import StagingCatalog
from tlon_server.runtime.operations.prototypes.write_prototype import PrototypeWriter


def project(
    name: str, service: EvolutionService, slot: str, member_id: str = "adam"
) -> OperationTool:
    operations = make_evolution_operations(member_id, **{slot: service})
    executor = OperationExecutor(
        OperationRegistry(operations), CallContext(member_id, "run", "call")
    )
    return OperationTool(executor, name)


def make_write_tool(**kwargs: Any) -> OperationTool:
    return project("prototype-write", PrototypeWriter(**kwargs), "writer", kwargs["author_id"])


def make_lineage_tool(**kwargs: Any) -> OperationTool:
    return project("prototype-lineage", PrototypeLineage(**kwargs), "lineage")


def make_staging_tool(**kwargs: Any) -> OperationTool:
    return project("prototype-staging-list", StagingCatalog(**kwargs), "staging")


def make_catalog_tool(**kwargs: Any) -> OperationTool:
    return project("prototype-list", PrototypeCatalog(**kwargs), "catalog")
