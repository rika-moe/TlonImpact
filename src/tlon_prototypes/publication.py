import os
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from tlon_foundation.directory_lock import directory_lock


def publish_directory(target: Path, files: Mapping[str, str | bytes]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".proposal-", dir=target.parent.parent) as temporary:
        package = Path(temporary) / "package"
        package.mkdir()
        for name, content in files.items():
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"unsafe package path: {name!r}")
            (package / relative).parent.mkdir(parents=True, exist_ok=True)
            with (package / name).open("wb") as stream:
                stream.write(content.encode("utf-8") if isinstance(content, str) else content)
                stream.flush()
                os.fsync(stream.fileno())
        with directory_lock(target.parent):
            if target.exists():
                raise FileExistsError(f"staging package '{target.name}' already exists")
            package.rename(target)
