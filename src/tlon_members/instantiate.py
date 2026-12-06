from typing import Any

from tlon_foundation.docker_config import DockerRuntimeConfig
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_members.config import AgentConfig, LLMConfig, yaml_exists, yaml_save
from tlon_prototypes.info import (
    BEHAVIOR_FILE,
    LESSONS_FILE,
)
from tlon_prototypes.member_spec import MemberSpec, MemberSpecValidationError
from tlon_prototypes.ports import PrototypeError
from tlon_prototypes.render import render_prototype
from tlon_prototypes.staging import ProgramValidator
from tlosure.edn import EDNParseError, loads

logger = get_logger(__name__)


def instantiate(
    prototype_name: str,
    agent_id: str,
    agent_name: str,
    *,
    model: str,
    validate: ProgramValidator,
    params: dict[str, Any] | None = None,
    tlon_paths: TlonPaths,
) -> AgentConfig:
    p = tlon_paths
    if not model or not model.strip():
        raise PrototypeError(
            "model is required (provider/model 形式，如 deepseek/deepseek-chat)——"
            "成员级 LLM 配置没有进程级兜底"
        )
    if yaml_exists(agent_id, p.tlon_home()):
        raise PrototypeError(f"agent '{agent_id}' already exists")

    behavior_text, modules = render_prototype(
        prototype_name, params, tlon_paths=p, validate=validate
    )
    proto_dir = p.prototypes_dir() / prototype_name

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
    if spec.execution_enabled is not None:
        docker = DockerRuntimeConfig(enabled=spec.execution_enabled)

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
