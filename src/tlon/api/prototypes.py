from typing import Any

from tlon.agents.behavior_template import BehaviorTemplateError, analyze
from tlon.agents.member_spec import MemberSpec, MemberSpecValidationError
from tlon.agents.program_package import read_module_sources
from tlon.agents.prototypes.catalog import get_prototype_detail, list_prototypes
from tlon.agents.prototypes.info import PrototypeInfo, _validate_name
from tlon.agents.prototypes.lineage import get_prototype_lineage
from tlon.agents.prototypes.management import (
    delete_prototype,
    update_prototype,
    write_trusted_prototype,
)
from tlon.agents.prototypes.staging import (
    approve_prototype,
    list_staging_prototypes,
    reject_prototype,
    write_staging_prototype,
)
from tlon.evolution.ports import PrototypeError
from tlon_foundation.paths import TlonPaths
from tlosure.edn import EDNParseError, loads

__all__ = ["PrototypeError", "PrototypeInfo", "PrototypesFacade", "parse_execution_enabled"]


def parse_execution_enabled(behavior: str) -> bool | None:
    try:
        template = analyze(behavior)
        spec = MemberSpec.from_edn(loads(template.standin_text))
    except (BehaviorTemplateError, EDNParseError, MemberSpecValidationError):
        return None
    return True if spec.execution_enabled is None else spec.execution_enabled


class PrototypesFacade:

    def __init__(self, *, tlon_paths: TlonPaths):
        self._paths = tlon_paths

    def list_staging(self) -> list[PrototypeInfo]:
        return list_staging_prototypes(self._paths)

    def list_trusted(self) -> list[PrototypeInfo]:
        return list_prototypes(self._paths)

    def get_detail(
        self, name: str, *, staging: bool = False
    ) -> tuple[PrototypeInfo, str, str | None, str | None]:
        return get_prototype_detail(name, staging=staging, tlon_paths=self._paths)

    def get_modules(self, name: str, *, staging: bool = False) -> dict[str, str]:
        _validate_name(name)
        self.get_detail(name, staging=staging)
        root = self._paths.prototypes_staging_dir() if staging else self._paths.prototypes_dir()
        try:
            return read_module_sources(root / name / "modules")
        except ValueError as e:
            raise PrototypeError(str(e)) from e

    def get_lineage(self, name: str) -> list[dict[str, Any]]:
        return get_prototype_lineage(name, tlon_paths=self._paths)

    def create(
        self,
        behavior: str,
        *,
        display_name: str,
        description: str = "",
        parent: str | None = None,
        proposal_note: str | None = None,
        lessons: str | None = None,
        modules: dict[str, str] | None = None,
    ) -> PrototypeInfo:
        return write_trusted_prototype(
            behavior,
            display_name=display_name,
            description=description,
            parent=parent,
            proposal_note=proposal_note,
            lessons=lessons,
            modules=modules,
            tlon_paths=self._paths,
        )

    def create_staging(
        self,
        behavior: str,
        *,
        display_name: str,
        description: str = "",
        modules: dict[str, str] | None = None,
        lessons: str | None = None,
        parent: str | None = None,
        proposal_note: str | None = None,
    ) -> PrototypeInfo:
        return write_staging_prototype(
            behavior,
            display_name=display_name,
            description=description,
            modules=modules,
            lessons=lessons,
            parent=parent,
            proposal_note=proposal_note,
            tlon_paths=self._paths,
        )

    def update(
        self,
        name: str,
        *,
        display_name: str | None = None,
        description: str | None = None,
        behavior: str | None = None,
        parent: str | None = None,
        proposal_note: str | None = None,
        lessons: str | None = None,
        modules: dict[str, str] | None = None,
        staging: bool = False,
    ) -> PrototypeInfo:
        return update_prototype(
            name,
            display_name=display_name,
            description=description,
            behavior_edn=behavior,
            parent=parent,
            proposal_note=proposal_note,
            lessons=lessons,
            modules=modules,
            staging=staging,
            tlon_paths=self._paths,
        )

    def delete(self, name: str) -> None:
        delete_prototype(name, self._paths)

    def approve(self, name: str) -> PrototypeInfo:
        return approve_prototype(name, self._paths)

    def reject(self, name: str) -> None:
        reject_prototype(name, self._paths)
