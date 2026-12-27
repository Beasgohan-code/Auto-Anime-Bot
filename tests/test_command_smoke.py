"""Every registered command must REPLY — never die silently (Phase 6/7).

A handler that raises (or finishes without sending anything) leaves the
user staring at silence: the dispatcher swallows the exception into an
owner-DM report that may itself not be deliverable. This smoke test calls
every command handler with a realistic mock message and asserts:
  1. no exception escapes, and
  2. the user actually received at least one reply card.
"""
import asyncio

import pytest

from autoanime.testing import MockChat, MockMessage, MockUser


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def env(mock_client):
    import autoanime.db as db_mod
    _run(db_mod.db.init())
    return mock_client


def _msg(env, text, user):
    return MockMessage(1, MockChat(user.id), text=text, from_user=user)


# Commands that would restart the process or need a real second user /
# channel: invoked only in their guarded "no permission / usage" branch.
SPECIAL_USER = {"restart"}          # run as non-owner → "Owner only" card


def _user_for(cmd):
    import config
    if cmd in SPECIAL_USER:
        return MockUser(12345, "Plain", "plain")
    return MockUser(config.OWNER_ID, "Owner", "owner")


@pytest.mark.parametrize("cmd", sorted(
    __import__("autoanime.handlers", fromlist=["_command_map"])
    ._command_map().keys()))
def test_command_replies(env, cmd):
    from autoanime.handlers import _command_map

    user = _user_for(cmd)
    msg = _msg(env, f"/{cmd}", user)
    before = len(env.find(user.id))

    async def run():
        await _command_map()[cmd](env, msg)

    _run(run())  # must not raise

    replies = env.find(user.id)
    assert len(replies) > before, (
        f"/{cmd} produced NO reply — a silent death is a bug")


def test_start_replies_to_a_name_with_braces(env):
    """Regression: home_card crashed on first names containing '{'/'}'
    (the .format() call re-scanned the substituted f-string)."""
    from autoanime.handlers import start
    user = MockUser(555, "Ri{der}", "rider")
    msg = _msg(env, "/start", user)
    _run(start.start_cmd(env, msg))
    cards = env.find(555)
    assert cards, "/start must answer users whose name contains braces"
    assert "{sites}" not in cards[-1].text, "counts must be formatted"


def test_start_replies_to_a_normal_name(env):
    from autoanime.handlers import start
    user = MockUser(556, "Normal", "normal")
    _run(start.start_cmd(env, _msg(env, "/start", user)))
    assert env.find(556)
