from pathlib import Path
from tempfile import TemporaryDirectory

from tlon_server.core.local_identity import LocalIdentity


def make_identity(username: str = "alice") -> LocalIdentity:
    with TemporaryDirectory(prefix="tlon-test-identity-") as directory:
        identity = LocalIdentity(Path(directory) / "identity.json")
        identity.initialize(username)
        return identity
