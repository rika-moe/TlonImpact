import posixpath


def normalize_container_path(path: str) -> str:
    normalized = posixpath.normpath(path)
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    while normalized.startswith("//"):
        normalized = normalized[1:]
    return normalized


def resolve_container_path(
    file_path: str,
    working_dir: str,
    allowed_paths: list[str],
) -> str:
    if not file_path:
        raise ValueError("file_path must not be empty")

    if file_path.startswith("/"):
        candidate = file_path
    else:
        candidate = posixpath.join(normalize_container_path(working_dir), file_path)
    resolved = normalize_container_path(candidate)

    for allowed in allowed_paths:
        root = normalize_container_path(allowed)
        prefix = root.rstrip("/") + "/"
        if resolved == root or resolved.startswith(prefix):
            return resolved

    raise ValueError(
        f"Path '{file_path}' resolves to '{resolved}', which is outside the "
        f"allowed paths: {allowed_paths}"
    )
