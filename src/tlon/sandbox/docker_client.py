from pathlib import Path

import docker

from tlon_foundation.logger import get_logger

logger = get_logger(__name__)


def create_docker_client() -> docker.DockerClient:
    try:
        return docker.from_env()
    except Exception as e:
        logger.debug("docker_client_from_env_failed", error=str(e))

    socket_paths = [
        Path.home() / ".colima" / "default" / "docker.sock",
        Path.home() / ".docker" / "run" / "docker.sock",
        Path("/var/run/docker.sock"),
        Path.home() / ".colima" / "docker.sock",
    ]

    for sock_path in socket_paths:
        if sock_path.exists():
            try:
                return docker.DockerClient(
                    base_url=f"unix://{sock_path}",
                    timeout=60,
                )
            except Exception as e:
                logger.debug("docker_client_socket_failed", socket=str(sock_path), error=str(e))
                continue

    return docker.from_env()
