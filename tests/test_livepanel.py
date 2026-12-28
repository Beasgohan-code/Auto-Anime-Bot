"""LivePanel robustness (audit Phase 2 — progress system).

Edits fail silently today: a deleted panel message goes dark forever and
a failed edit's content is never retried (lost stage transitions). The
panel must detect dead edits, recreate itself, respect FloodWait and
never lose the final transition.
"""
import asyncio

import pytest

import autoanime.ui.send as send_mod
from autoanime.ui.send import LivePanel


class Msg:
    def __init__(self, mid):
        self.id = mid


class FloodWait(Exception):
    def __init__(self, value):
        self.value = value


@pytest.fixture
def sent():
    return {"cards": [], "edits": [], "results": []}


@pytest.fixture
def patched(monkeypatch, sent):
    async def fake_send_card(client, chat_id, html, reply_markup=None, **kw):
        sent["cards"].append(html)
        sent["results"].append(Msg(100 + len(sent["cards"])))
        return sent["results"][-1]

    async def fake_edit(client, chat_id, message_id, html, reply_markup=None):
        sent["edits"].append((message_id, html))
        return True

    monkeypatch.setattr(send_mod, "send_card", fake_send_card)
    monkeypatch.setattr(send_mod, "edit_card", fake_edit)
    return sent


def _run(coro):
    return asyncio.run(coro)


def test_edit_card_retries_after_floodwait(monkeypatch):
    calls = []

    class P:
        def __init__(self, html_text, **kw):
            calls.append(self)

    real_rich_edit = send_mod.rich_edit

    async def flaky(client, **kw):
        P(**kw)
        if len(calls) == 1:
            raise FloodWait(0.01)
        return None

    monkeypatch.setattr(send_mod, "rich_edit", flaky)
    ok = _run(send_mod.edit_card(None, 1, 5, "<p>x</p>", None))
    assert ok is True
    assert len(calls) == 2, "floodwait must be waited out and retried once"
    assert real_rich_edit is not None


def test_edit_card_returns_false_when_all_fails(monkeypatch):
    async def always_fail(client, **kw):
        raise RuntimeError("nope")

    monkeypatch.setattr(send_mod, "rich_edit", always_fail)
    ok = _run(send_mod.edit_card(None, 1, 5, "<p>x</p>", None))
    assert ok is False


def test_panel_edit_ok_keeps_message(patched):
    async def scenario():
        panel = LivePanel(None, 1, "<p>a</p>", min_interval=0.0)
        await panel.start()
        assert panel.message_id == 101
        await panel.update("<p>b</p>")
        assert panel.message_id == 101, "healthy panel must not recreate"
        assert len(patched["edits"]) == 1

    _run(scenario())


def test_panel_recreates_after_dead_edit(patched, monkeypatch):
    async def dead_edit(client, chat_id, message_id, html, reply_markup=None):
        patched["edits"].append((message_id, html))
        return False  # edit failed (message deleted)

    async def scenario():
        panel = LivePanel(None, 1, "<p>a</p>", min_interval=0.0)
        await panel.start()
        old_id = panel.message_id
        await panel.update("<p>b</p>")
        assert panel.message_id != old_id, "dead panel must be recreated as a new message"
        assert len(patched["cards"]) == 2

    monkeypatch.setattr(send_mod, "edit_card", dead_edit)
    _run(scenario())


def test_panel_recreate_limit_then_retry_flag(patched, monkeypatch):
    async def dead_edit(client, chat_id, message_id, html, reply_markup=None):
        patched["edits"].append((message_id, html))
        return False

    async def scenario():
        panel = LivePanel(None, 1, "<p>a</p>", min_interval=0.0)
        panel._recreates = 99  # already exhausted
        await panel.start()
        await panel.update("<p>b</p>")
        assert panel._last_html == "", "content of a failed edit must be retried on the next update"

    monkeypatch.setattr(send_mod, "edit_card", dead_edit)
    _run(scenario())


def test_panel_skips_duplicate_updates(patched):
    async def scenario():
        panel = LivePanel(None, 1, "<p>a</p>", min_interval=0.0)
        await panel.start()
        await panel.update("<p>a</p>")  # identical → no edit, no flood
        assert len(patched["edits"]) == 0

    _run(scenario())


def test_panel_finish_forces_final_transition(patched):
    async def scenario():
        panel = LivePanel(None, 1, "<p>a</p>", min_interval=30.0)
        await panel.start()
        # a tick just happened: force must still deliver the final state
        await panel.update("<p>b</p>")
        await panel.finish("<p>✅ done</p>")
        assert patched["edits"][-1][1] == "<p>✅ done</p>"

    _run(scenario())


def test_edit_card_survives_rich_and_classic_failure(monkeypatch):
    async def boom(client, **kw):
        raise RuntimeError("rich unsupported")

    monkeypatch.setattr(send_mod, "rich_edit", boom)
    ok = _run(send_mod.edit_card(None, 1, 5, "<p>x</p>", None))
    assert ok is False, "must report failure, not raise"
