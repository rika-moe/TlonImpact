import pytest

from tlon.agents.vocabulary import (
    make_member_builtins,
)
from tlon.organization.mail.mail import Mail
from tlosure.edn import loads
from tlosure.eval import EvalError, eval_form

_BUILTINS = make_member_builtins()


def _mail(
    to: list[str] | None = None,
    cc: list[str] | None = None,
    from_address: str = "someone@tlon.internal",
    content: str = "hello",
) -> Mail:
    return Mail.create(from_address=from_address, content=content, to=to or [], cc=cc or [])


class TestMailPredicates:

    def _env(self, msg: Mail | None) -> dict:
        return {"msg": msg.to_dict() if msg else None, "self": {"address": "me@tlon.internal"}}

    def test_addressed_to_me(self):
        mine = _mail(to=["me@tlon.internal"])
        assert (
            eval_form(
                loads("(contains? (or (mail-field msg :to) []) (get self :address))"),
                self._env(mine),
                _BUILTINS,
            )
            is True
        )
        other = _mail(to=["you@tlon.internal"])
        assert (
            eval_form(
                loads("(contains? (or (mail-field msg :to) []) (get self :address))"),
                self._env(other),
                _BUILTINS,
            )
            is False
        )

    def test_cc_ed(self):
        mail = _mail(to=["you@tlon.internal"], cc=["me@tlon.internal"])
        assert (
            eval_form(
                loads("(contains? (or (mail-field msg :cc) []) (get self :address))"),
                self._env(mail),
                _BUILTINS,
            )
            is True
        )

    def test_missing_self_is_an_explicit_error(self) -> None:
        with pytest.raises(EvalError, match="undefined symbol: self"):
            eval_form(
                loads("(contains? (or (mail-field msg :to) []) (get self :address))"),
                {"msg": _mail(to=["me@tlon.internal"]).to_dict()},
                _BUILTINS,
            )

    def test_from(self):
        mail = _mail(from_address="postmaster@tlon.internal", to=["me@tlon.internal"])
        env = self._env(mail)
        assert eval_form(loads('(from? msg "postmaster@tlon.internal")'), env, _BUILTINS) is True
        assert eval_form(loads('(from? msg "alice@tlon.internal")'), env, _BUILTINS) is False

    def test_content_matches_mail_and_string(self):
        mail = _mail(to=["me@tlon.internal"], content="URGENT: reply needed")
        assert (
            eval_form(loads('(content-matches? msg "URGENT")'), self._env(mail), _BUILTINS) is True
        )
        env = {"result": "all quiet", "self": {}}
        assert eval_form(loads('(content-matches? result "quiet")'), env, _BUILTINS) is True
        assert eval_form(loads('(content-matches? result "URGENT")'), env, _BUILTINS) is False

    def test_content_matches_none_is_false(self):
        assert eval_form(loads('(content-matches? msg "x")'), self._env(None), _BUILTINS) is False


def test_registry_reads_are_operation_placeholders() -> None:
    assert not _BUILTINS["member-roster"].pure
    with pytest.raises(EvalError, match="Operation unavailable"):
        eval_form(loads("(member-roster {})"), {}, _BUILTINS)
