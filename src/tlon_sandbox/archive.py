import io
import posixpath
import tarfile
from dataclasses import dataclass


@dataclass(frozen=True)
class ArchiveEntry:

    path: str
    name: str
    rel: str
    is_dir: bool
    is_symlink: bool
    size: int
    mtime: float

    @property
    def type_name(self) -> str:
        if self.is_dir:
            return "dir"
        if self.is_symlink:
            return "symlink"
        return "file"


class DirectoryArchive:

    def __init__(self, tar_bytes: bytes, root: str):
        self.root_is_dir = False
        self.entries: list[ArchiveEntry] = []
        self._contents: dict[str, bytes] = {}
        parent, _, root_name = root.rpartition("/")
        prefix = parent + "/" if parent else "/"
        with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:*") as tar:
            for member in tar.getmembers():
                name = member.name.removeprefix("./")
                if "\x00" in name or name.startswith("/") or ".." in name.split("/"):
                    raise ValueError(f"Unsafe archive member: {member.name!r}")
                name = posixpath.normpath(name)
                if name in ("", "."):
                    if not root_name:
                        self.root_is_dir = member.isdir()
                    continue
                if root_name and name == root_name:
                    self.root_is_dir = member.isdir()
                    if member.isdir():
                        continue
                elif root_name and not name.startswith(root_name + "/"):
                    continue
                rel = name.removeprefix(root_name + "/") if root_name else name
                self._append(tar, member, prefix + name, rel)

    def _append(self, tar: tarfile.TarFile, member: tarfile.TarInfo, path: str, rel: str) -> None:
        self.entries.append(
            ArchiveEntry(
                path=path,
                name=member.name.rsplit("/", 1)[-1],
                rel=rel,
                is_dir=member.isdir(),
                is_symlink=member.issym() or member.islnk(),
                size=member.size,
                mtime=member.mtime,
            )
        )
        if member.isfile() and not member.islnk():
            extracted = tar.extractfile(member)
            self._contents[path] = extracted.read() if extracted is not None else b""

    def read(self, entry: ArchiveEntry) -> bytes:
        return self._contents.get(entry.path, b"")
