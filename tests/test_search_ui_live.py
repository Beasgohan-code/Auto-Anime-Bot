"""Live search UI (Manhua-Bot-style thinking, better: real per-source board).

The thinking card must show the actual per-source progress as sources
answer (✅ N hits / ❌ no results / ⏳ in flight) instead of only rotating
generic status lines, and the result card must surface the top medal
matches inline.
"""
import asyncio

import pytest


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- live rows
def test_processing_card_renders_live_rows():
    from autoanime.ui.thinking import processing_card

    html = processing_card(
        "Searching anime", "bleach", 0, 1.0,
        live_rows=[("✅", "Hianime", "12 hits"),
                   ("⏳", "AllAnime", ""),
                   ("❌", "AnimeGG", "no results")])
    assert "Hianime" in html and "12 hits" in html
    assert "AllAnime" in html
    assert "AnimeGG" in html and "no results" in html
    assert "✅" in html and "⏳" in html and "❌" in html
    assert "<tg-thinking>" in html, "the live board must keep the thinking tag"


def test_processing_card_caps_long_boards():
    from autoanime.ui.thinking import processing_card

    rows = [("✅", f"Site{i}", str(i)) for i in range(12)]
    html = processing_card("q", "x", 0, None, live_rows=rows)
    assert "+4 more sources" in html, "mobile-friendly: cap the board at 8 rows"


def test_processing_card_without_rows_unchanged():
    from autoanime.ui.thinking import processing_card

    html = processing_card("label", "query", 0, None)
    assert "Hianime" not in html  # no board section when no rows given


# ---------------------------------------------------------------- streaming
def test_run_processing_streams_live_rows(monkeypatch):
    from autoanime.ui import thinking as th

    updates = []

    class FakePanel:
        def __init__(self, *a, **kw):
            pass

        async def start(self, *a, **kw):
            return None

        async def update(self, html, **kw):
            updates.append(html)

        async def finish(self, html=None, **kw):
            updates.append(html or "")

    monkeypatch.setattr(th, "LivePanel", FakePanel)

    async def slow_search():
        await asyncio.sleep(0.12)
        return ["r1"]

    board = {"rows": [("⏳", "Hianime", ""), ("✅", "Gogo", "3 hits")]}

    async def scenario():
        panel, res = await th.run_processing(
            None, 1, "Searching anime", "q", slow_search(),
            min_interval=0.05, live_rows_fn=lambda: list(board["rows"]))
        return panel, res

    panel, res = _run(scenario())
    assert res == ["r1"]
    streamed = "".join(updates)
    assert "Gogo" in streamed and "3 hits" in streamed, \
        "the live board must reach the panel while the search runs"


# ---------------------------------------------------------------- progress cb
def test_search_anime_reports_progress_per_provider(monkeypatch):
    from autoanime.services import anime_search as svc

    providers = [("provA", "Provider A"), ("provB", "Provider B")]

    async def fake_one(pid, query, site_keys=None):
        return [{"title": f"T from {pid}", "id": f"{pid}-1", "provider": pid}] \
            if pid == "provA" else []

    monkeypatch.setattr(svc, "available_anime_sources", lambda: providers)
    monkeypatch.setattr(svc, "_search_one", fake_one)

    events = []

    def cb(pid, count):
        events.append((pid, count))

    async def scenario():
        return await svc.search_anime("query", progress_cb=cb)

    results = _run(scenario())
    assert ("provA", 1) in events and ("provB", 0) in events, events
    assert len(events) == 2, "one callback per provider, exactly"
    assert results and results[0]["title"].startswith("T from")


def test_search_anime_progress_cb_failures_are_swallowed(monkeypatch):
    from autoanime.services import anime_search as svc

    monkeypatch.setattr(svc, "available_anime_sources", lambda: [("p", "P")])

    async def fake_one(pid, query, site_keys=None):
        return [{"title": "T", "id": "x", "provider": pid}]

    monkeypatch.setattr(svc, "_search_one", fake_one)

    def bad_cb(pid, count):
        raise RuntimeError("board exploded")

    async def scenario():
        return await svc.search_anime("query", progress_cb=bad_cb)

    assert _run(scenario()), "a broken progress callback must never break the search"


# ---------------------------------------------------------------- result card
def test_search_header_shows_top_matches():
    from autoanime.ui import cards

    top = [{"title": "Bleach", "type": "TV"},
           {"title": "Bleach: TYBW", "type": "TV"},
           {"title": "Bleach movie", "type": "Movie"}]
    html = cards.search_header("bleach", 7, 2, sites=96, top=top)
    assert "🥇" in html and "Bleach" in html
    assert "🥈" in html and "TYBW" in html
    assert "🥉" in html and "Movie" in html


def test_search_header_escapes_top_titles():
    from autoanime.ui import cards

    html = cards.search_header("q", 1, 1,
                               top=[{"title": "<script>", "type": "TV"}])
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_search_header_without_top_is_unchanged():
    from autoanime.ui import cards

    html = cards.search_header("q", 3, 2, sites=5)
    assert "🥇 <b>" not in html
