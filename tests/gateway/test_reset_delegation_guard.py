import asyncio
from types import SimpleNamespace
from typing import cast

from gateway.platforms.base import EphemeralReply
from gateway.platforms.event import MessageEvent
from gateway.slash_commands_session import GatewaySessionCommandsMixin, _reset_force_and_title


class _Runner(GatewaySessionCommandsMixin):
    @staticmethod
    def _session_key_for_source(_source):
        return "telegram:chat:thread"


def test_reset_args_require_explicit_force_prefix():
    assert _reset_force_and_title("") == (False, "")
    assert _reset_force_and_title("Quarterly review") == (False, "Quarterly review")
    assert _reset_force_and_title("--force") == (True, "")
    assert _reset_force_and_title("--force Quarterly review") == (True, "Quarterly review")


def test_reset_is_blocked_while_delegation_is_live(monkeypatch):
    monkeypatch.setattr("tools.async_delegation.active_for_owner", lambda **_kw: 2)
    event = cast(MessageEvent, SimpleNamespace(
        source=SimpleNamespace(), get_command_args=lambda: "",
    ))

    reply = asyncio.run(_Runner()._handle_reset_command(event))

    assert isinstance(reply, EphemeralReply)
    assert "2" in reply
    assert "/new --force" in reply