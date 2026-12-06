from pydantic import BaseModel, ConfigDict


class DockerRuntimeConfig(BaseModel):

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    image: str = "ubuntu:22.04"
    working_dir: str = "/workspace"
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    network_mode: str = "gitea"
