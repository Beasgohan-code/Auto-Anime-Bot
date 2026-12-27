"""Per-user search rate limiting (security phase — resource limits).

A fan-out search hits ~130 providers; a user (or a script) must not be
able to spam searches.  The limiter is a sliding window per key; denied
attempts don't extend the window (no lock-out escalation), ``limit=0``
disables, and keys are isolated per user/kind.
"""
from autoanime.services import ratelimit


def test_allows_up_to_the_limit():
    ratelimit.reset()
    for _ in range(3):
        ok, retry = ratelimit.allow("u:1", limit=3, window=60.0)
        assert ok and retry == 0.0


def test_denies_over_the_limit_with_retry_after():
    ratelimit.reset()
    for _ in range(3):
        ratelimit.allow("u:2", limit=3, window=60.0)
    ok, retry = ratelimit.allow("u:2", limit=3, window=60.0)
    assert not ok
    assert 0 < retry <= 60.0


def test_denied_attempts_do_not_extend_the_window():
    ratelimit.reset()
    clock = {"t": 100.0}
    for _ in range(2):
        ratelimit.allow("u:3", limit=2, window=10.0, now=lambda: clock["t"])
    for _ in range(5):
        ok, _ = ratelimit.allow("u:3", limit=2, window=10.0, now=lambda: clock["t"])
        assert not ok, "denied attempts must not consume or extend the window"
    clock["t"] += 10.1
    ok, retry = ratelimit.allow("u:3", limit=2, window=10.0, now=lambda: clock["t"])
    assert ok, "the window expired — the user may search again"


def test_keys_are_isolated():
    ratelimit.reset()
    assert ratelimit.allow("search:7", limit=1, window=60.0)[0]
    assert not ratelimit.allow("search:7", limit=1, window=60.0)[0]
    assert ratelimit.allow("search:8", limit=1, window=60.0)[0]
    assert ratelimit.allow("other:7", limit=1, window=60.0)[0]


def test_zero_limit_disables():
    ratelimit.reset()
    for _ in range(50):
        assert ratelimit.allow("u:9", limit=0, window=60.0)[0]


def test_entries_cleared_on_reset():
    ratelimit.reset()
    ratelimit.allow("u:10", limit=1, window=60.0)
    assert not ratelimit.allow("u:10", limit=1, window=60.0)[0]
    ratelimit.reset()
    assert ratelimit.allow("u:10", limit=1, window=60.0)[0]


def test_config_default_and_env_override(monkeypatch):
    import importlib
    import config
    monkeypatch.setenv("SEARCH_RATE_LIMIT", "12")
    importlib.reload(config)
    assert config.SEARCH_RATE_LIMIT == 12
    monkeypatch.delenv("SEARCH_RATE_LIMIT")
    importlib.reload(config)
    assert config.SEARCH_RATE_LIMIT == 8
    assert config.SEARCH_RATE_LIMIT >= 0


def test_search_handlers_check_the_limiter(monkeypatch):
    """Both search entry points refuse over-limit users before fanning out."""
    ratelimit.reset()
    from autoanime.handlers import anime as anime_handlers
    from autoanime.handlers import manga as manga_handlers
    from autoanime.services import anime_search, manga as manga_service
    from autoanime.ui import cards

    sent = []

    async def fake_send(client, chat_id, html, *a, **kw):
        sent.append(html)

    async def fake_gate(client, message):
        return True

    monkeypatch.setattr(anime_handlers, "send_card", fake_send)
    monkeypatch.setattr(manga_handlers, "send_card", fake_send)
    monkeypatch.setattr(anime_handlers, "gate", fake_gate)
    monkeypatch.setattr(manga_handlers, "gate", fake_gate)
    monkeypatch.setattr(anime_search, "user_site_keys", lambda uid: _async([]))

    fanouts = {"anime": 0, "manga": 0}

    class FakePanel:
        async def start(self):
            return None

        async def finish(self, *a, **kw):
            return None

    async def fake_run_thinking(client, chat_id, label, query, coro, **kw):
        fanouts["anime" if "anime" in label.lower() else "manga"] += 1
        return FakePanel(), await coro

    monkeypatch.setattr(anime_handlers, "run_thinking", fake_run_thinking)
    def boom(*a, **kw):
        raise AssertionError("manga must not fan out when over limit")

    monkeypatch.setattr(manga_handlers, "run_thinking", boom)

    class Msg:
        id = 1

        class chat:
            id = 100
        text = "/anime naruto"

        class from_user:
            id = 77

    async def scenario():
        for _ in range(ratelimit.DEFAULT_SEARCH_LIMIT + 1):
            await anime_handlers.search_and_show(None, Msg(), "naruto")
        await manga_handlers.search_and_show(None, Msg(), "naruto")

    import asyncio
    asyncio.run(scenario())
    assert fanouts["anime"] == ratelimit.DEFAULT_SEARCH_LIMIT, \
        "only the allowed number of searches may fan out"
    assert len(sent) >= 1 and "Slow down" in sent[-1], "over-limit users get a friendly card"


def _async(value):
    import asyncio

    async def _coro():
        return value
    return _coro()



