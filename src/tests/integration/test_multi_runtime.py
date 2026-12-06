import uuid
from pathlib import Path

from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings
from tlon_mail.store import MailStore
from tlon_server.application.arena import ArenaFacade
from tlon_server.bootstrap import build_runtime


async def test_two_runtimes_coexist_in_one_process(tmp_path: Path) -> None:
    home_a = tmp_path / "home-a"
    home_b = tmp_path / "home-b"
    paths_a = TlonPaths(home=home_a)
    paths_b = TlonPaths(home=home_b)

    runtime_a = await build_runtime(paths_a, Settings.from_env())
    runtime_b = await build_runtime(paths_b, Settings.from_env())
    try:
        assert isinstance(runtime_a.arena, ArenaFacade)
        assert isinstance(runtime_b.arena, ArenaFacade)
        MailStore(paths_a.mail_database_file()).register_member("human:bob")

        token = uuid.uuid4().hex[:12]
        await runtime_a.mail.send("alice", f"hello {token}", to=["bob"])

        store_a = MailStore(paths_a.mail_database_file())
        store_b = MailStore(paths_b.mail_database_file())
        assert [mail.content for mail in store_a.mails("human:bob")] == [f"hello {token}"]
        assert store_b.mails("human:bob") == []
        assert store_a.member_exists("human:alice")
        assert not store_b.member_exists("human:alice")
        assert paths_a.mail_database_file() != paths_b.mail_database_file()
    finally:
        await runtime_a.shutdown()
        await runtime_b.shutdown()
