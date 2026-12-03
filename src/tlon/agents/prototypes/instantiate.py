"""Instantiation: create a member from a prototype (copy, not reference)."""

from typing import Any

from tlon.agents.behavior_template import (
    BehaviorTemplateError,
    analyze,
    render_module_templates,
    render_template,
)
from tlon.agents.member_spec import MemberSpec, MemberSpecValidationError
from tlon.agents.program_package import program_digest, read_module_sources
from tlon.agents.prototypes.info import (
    BEHAVIOR_FILE,
    LESSONS_FILE,
    METADATA_FILE,
    _is_prototype_dir,
    _validate_name,
)
from tlon.agents.prototypes.staging import _validate_behavior
from tlon.base.config import AgentConfig, DockerRuntimeConfig, LLMConfig, yaml_exists, yaml_save
from tlon.base.logger import get_logger
from tlon.base.paths import TlonPaths
from tlon.evolution.ports import PrototypeError
from tlosure.edn import EDNParseError, loads

logger = get_logger(__name__)


def instantiate(
    prototype_name: str,
    agent_id: str,
    agent_name: str,
    *,
    model: str,
    params: dict[str, Any] | None = None,
    tlon_paths: TlonPaths,
) -> AgentConfig:
    """Create an agent from a prototype: copy, no merging.

    Persona files are copied verbatim; the prototype ``behavior.tlon`` —
    an event-handler declaration with its complete module source package — is copied
    as the instance's own behavior file.

    When the prototype's spec declares ``:parameters`` (a parameterized
    write-side template), ``params`` must provide concrete values; the
    file is rendered with those values before writing to disk. Otherwise
    ``params`` must be empty.

    ``agent.yaml`` is written via ``yaml_save`` (the standard config save
    path). The new agent takes effect without a restart: the caller
    (ops admin API / registry spawn) hot-adopts it — the caller
    requests ``POST /admin/config/agents/{id}/reload`` →
    ``AgentRegistry.adopt_agent``); when no server is running, it takes
    effect after the next server restart.

    Args:
        prototype_name: prototype directory name under ~/.tlon/prototypes/
        agent_id: new agent id (must not already exist)
        agent_name: display name of the new agent
        model: the member's LLM in ``provider/model`` form (ADR 0016 —
            model selection is deployment policy, not genotype; it lands
            in agent.yaml as ``llm.model_name`` and assembly hard-fails
            without it)
        params: template parameter values (required when the prototype
            declares ``:parameters``; must be empty otherwise)
        tlon_paths: path resolver for the target layout

    Returns:
        The saved AgentConfig (with ``prototype`` recording the source).

    Raises:
        PrototypeError: prototype missing, agent id already taken, model
            empty, or required params missing / invalid.
    """
    p = tlon_paths
    if not model or not model.strip():
        raise PrototypeError(
            "model is required (provider/model 形式，如 deepseek/deepseek-chat)——"
            "成员级 LLM 配置没有进程级兜底（ADR 0016）"
        )
    _validate_name(prototype_name)
    proto_dir = p.prototypes_dir() / prototype_name
    if not _is_prototype_dir(proto_dir):
        raise PrototypeError(f"prototype '{prototype_name}' not found under {p.prototypes_dir()}")
    if yaml_exists(agent_id, p.tlon_home()):
        raise PrototypeError(f"agent '{agent_id}' already exists")

    behavior_file = proto_dir / BEHAVIOR_FILE
    raw_text = behavior_file.read_text(encoding="utf-8")

    try:
        modules = read_module_sources(proto_dir / "modules")
    except ValueError as e:
        raise PrototypeError(str(e)) from e
    info = analyze(raw_text, modules)
    metadata_file = proto_dir / METADATA_FILE
    if metadata_file.is_symlink() or not metadata_file.is_file():
        raise PrototypeError("module program requires trusted package metadata")
    metadata = loads(metadata_file.read_text(encoding="utf-8"))
    if not metadata.get("trusted", False) or metadata.get("program-digest") != program_digest(
        raw_text, modules
    ):
        raise PrototypeError("prototype program differs from its approved package")
    if info.has_parameters:
        if params is None:
            raise PrototypeError(
                f"prototype '{prototype_name}' declares "
                f":parameters {sorted(info.placeholders)!r} — "
                f"params must be provided at instantiation"
            )
        try:
            behavior_text = render_template(raw_text, params, modules)
            modules = render_module_templates(raw_text, modules, params)
        except BehaviorTemplateError as e:
            raise PrototypeError(f"prototype '{prototype_name}' parameter error: {e}") from e
    else:
        if params:
            raise PrototypeError(
                f"prototype '{prototype_name}' does not declare "
                f":parameters, but params were provided"
            )
        behavior_text = raw_text

    behavior_text = _validate_behavior(behavior_text, tlon_paths=p, modules=modules)

    config_dir = p.agent_config_dir(agent_id)
    if config_dir.is_symlink():
        raise PrototypeError("member config directory must not be a symlink")
    for relative in modules:
        target = config_dir / "modules" / relative
        for component in (target, *target.parents):
            if component.is_symlink():
                raise PrototypeError("member module destination must not contain symlinks")
            if component == config_dir:
                break
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / BEHAVIOR_FILE).write_text(behavior_text, encoding="utf-8")
    for relative, source in modules.items():
        target = config_dir / "modules" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")

    prototype_lessons = proto_dir / LESSONS_FILE
    if prototype_lessons.exists():
        (config_dir / LESSONS_FILE).write_text(
            prototype_lessons.read_text(encoding="utf-8"), encoding="utf-8"
        )

    try:
        spec = MemberSpec.from_edn(loads(behavior_text))
    except (EDNParseError, MemberSpecValidationError) as e:
        raise PrototypeError(f"prototype '{prototype_name}' behavior failed to parse: {e}") from e

    docker = DockerRuntimeConfig()
    if spec.execution_level is not None:
        docker = DockerRuntimeConfig(level=spec.execution_level)

    agent = AgentConfig(
        id=agent_id,
        name=agent_name,
        prototype=prototype_name,
        llm=LLMConfig(model_name=model.strip()),
        docker=docker,
    )
    yaml_save(agent, p.tlon_home())
    logger.info(
        "prototype_instantiated",
        prototype=prototype_name,
        agent_id=agent_id,
        agent_name=agent_name,
    )
    return agent
