from dataclasses import replace
from importlib.resources import files

from tlon_prototypes.member_spec import MemberSpec, MemberSpecValidationError
from tlosure.builtins import Builtin
from tlosure.edn import EDNParseError, Keyword, Symbol, loads, loads_all
from tlosure.modules import ModuleError, ModulePackage


def program_module_sources(sources: dict[str, str]) -> dict[str, str]:
    if any(path == "tlon.tlon" or path.startswith("tlon/") for path in sources):
        raise MemberSpecValidationError("module namespace tlon is reserved for host libraries")
    library = files("tlon_foundation").joinpath("resources", "stdlib")
    names = {"messages"}
    pending = list(sources.values())
    while pending:
        forms = loads_all(pending.pop())
        if not forms or not isinstance(forms[0], list):
            continue
        for clause in forms[0][2:]:
            if not isinstance(clause, list) or not clause or clause[0] != Keyword("require"):
                continue
            for binding in clause[1:]:
                if not isinstance(binding, list) or not binding or type(binding[0]) is not Symbol:
                    continue
                namespace = str(binding[0])
                if namespace in {
                    "tlon.messages",
                    "tlon.conversation",
                    "tlon.context",
                    "tlon.workflows",
                    "tlon.authoring",
                    "tlon.agent",
                    "tlon.newspaper",
                }:
                    name = namespace[5:]
                    if name not in names:
                        names.add(name)
                        pending.append(library.joinpath(f"{name}.tlon").read_text(encoding="utf-8"))
    return {
        **sources,
        **{
            f"tlon/{name}.tlon": library.joinpath(f"{name}.tlon").read_text(encoding="utf-8")
            for name in sorted(names)
        },
    }


def compile_program(
    behavior: str, modules: dict[str, str], builtins: dict[str, Builtin]
) -> MemberSpec:
    try:
        spec = MemberSpec.from_edn(loads(behavior))
        package = ModulePackage.from_sources(program_module_sources(modules), builtins)
        for handler in spec.handlers:
            package.entry(handler.entry)
        return replace(spec, module_sources=dict(modules))
    except (ModuleError, EDNParseError) as error:
        raise MemberSpecValidationError(str(error)) from error
