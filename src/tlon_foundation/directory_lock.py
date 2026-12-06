from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock


@contextmanager
def directory_lock(directory: Path) -> Iterator[None]:
    directory.mkdir(parents=True, exist_ok=True)
    directory = directory.resolve()
    lock_directory = directory.parent / ".tlon-locks"
    lock_directory.mkdir(exist_ok=True)
    with FileLock(lock_directory / f"{directory.name}.lock"):
        yield
