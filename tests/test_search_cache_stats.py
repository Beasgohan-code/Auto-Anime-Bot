"""Search-result cache + per-provider search stats (source-ecosystem polish).

Repeated queries must not re-hit ~130 providers: identical searches are
served from a short-TTL cache (keyed per provider + site selection),
failures are never cached, and the owner panel can see live search
stats.
"""
import asyncio
import time

import pytest

from autoanime.services import anime_search
from autoanime.ui import cards

TTL = 300


@pytest.fixture(autouse=True)
def _fresh_cache():
    anime_search._CACHE.clear()
    anime_search.reset_search_stats()
    yield
    anime_search._CACHE.clear()
    anime_search.reset_search_stats()


def _run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ fakes
@pytest.fixture(autouse=True)
def _arena_only(monkeypatch):
    """Keep searches off the network: only the (faked) arena provider is
    registered, and any unexpected legacy call fails loudly."""
    monkeypatch.setattr(anime_search, "available_anime_sources",
                        lambda: [("arena", "Anime Sites")])

    def _no_legacy(pid, query):
        raise AssertionError(f"unexpected legacy provider call: {pid}")

    monkeypatch.setattr(anime_search, "search_provider", _no_legacy)
    yield


def _fake_arena(monkeypatch, calls, rows):
    async def fake_arena(query, site_keys=None):
        calls.append(("arena", query, tuple(site_keys or ())))
        return [dict(r) for r in rows]

    monkeypatch.setattr(anime_search, "_arena_search", fake_arena)


ROWS = [{"title": "Naruto", "id": "naruto", "provider": "arena",
         "source_name": "alpha", "site_key": "alpha", "cover": ""}]


# ------------------------------------------------------------------ cache
def test_second_identical_search_is_served_from_cache(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    first = _run(anime_search.search_anime("naruto"))
    second = _run(anime_search.search_anime("naruto"))
    assert len(calls) == 1, "the second identical search must not re-query"
    assert [r["id"] for r in second] == [r["id"] for r in first]


def test_progress_cb_fires_on_cache_hit(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    _run(anime_search.search_anime("naruto"))
    seen = []
    _run(anime_search.search_anime(
        "naruto", progress_cb=lambda pid, n, rows=None: seen.append((pid, n))))
    assert seen and seen[0][1] == 1, "cached hits still report per-provider counts"


def test_cache_respects_site_selection(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    _run(anime_search.search_anime("naruto", site_keys=["alpha"]))
    _run(anime_search.search_anime("naruto", site_keys=["beta"]))
    assert len(calls) == 2, "different site selections must not share a cache entry"


def test_single_provider_searches_do_not_share_cache(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)

    def fake_legacy(pid, query):
        calls.append((pid, query, ()))
        return [{"title": "Naruto", "id": "n1", "provider": pid,
                 "type": "tv", "source_name": pid}]

    monkeypatch.setattr(anime_search, "search_provider", fake_legacy)
    _run(anime_search.search_anime("naruto"))
    _run(anime_search.search_anime("naruto", source="gogo"))
    assert len(calls) == 2


def test_cache_expires_after_ttl(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    clock = {"t": 1000.0}
    from autoanime.services import searchcache
    monkeypatch.setattr(searchcache, "_now", lambda: clock["t"])
    _run(anime_search.search_anime("naruto"))
    clock["t"] += TTL + 1
    _run(anime_search.search_anime("naruto"))
    assert len(calls) == 2, "expired entries must be re-queried"


def test_cache_disabled_when_ttl_zero(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    monkeypatch.setattr(anime_search.config, "ANIME_SEARCH_CACHE_TTL", 0)
    _run(anime_search.search_anime("naruto"))
    _run(anime_search.search_anime("naruto"))
    assert len(calls) == 2


def test_failed_search_is_not_cached(monkeypatch):
    calls = []

    async def flaky(query, site_keys=None):
        calls.append(query)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return [dict(r) for r in ROWS]

    monkeypatch.setattr(anime_search, "_arena_search", flaky)
    assert _run(anime_search.search_anime("naruto")) == []
    second = _run(anime_search.search_anime("naruto"))
    assert [r["id"] for r in second] == ["arena:naruto"], \
        "a failure must not poison the cache"
    assert len(calls) == 2


def test_timeout_is_not_cached(monkeypatch):
    calls = []

    def slow_legacy(pid, query):
        calls.append(pid)
        time.sleep(3)
        return []

    monkeypatch.setattr(anime_search, "search_provider", slow_legacy)
    monkeypatch.setattr(anime_search.config, "ANIME_SEARCH_TIMEOUT", 1)
    res = _run(anime_search.search_anime("naruto", source="legacyprov"))
    assert res == []
    res2 = _run(anime_search.search_anime("naruto", source="legacyprov"))
    assert res2 == []
    assert len(calls) == 2, "a timed-out provider answer must not be cached"


def test_cache_is_capped(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    monkeypatch.setattr(anime_search.config, "ANIME_SEARCH_CACHE_MAX", 2)
    for q in ("a", "b", "c"):
        _run(anime_search.search_anime(q))
    _run(anime_search.search_anime("a"))  # evicted -> re-queried
    assert len(calls) == 4, "cap=2 means the oldest entry was evicted"


def test_cached_rows_are_copies(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    first = _run(anime_search.search_anime("naruto"))
    first[0]["title"] = "MUTATED"
    second = _run(anime_search.search_anime("naruto"))
    assert second[0]["title"] == "Naruto", "callers must not be able to poison cached rows"


# ------------------------------------------------------------------ stats
def test_stats_track_hits_failures_and_cache(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    _run(anime_search.search_anime("naruto"))
    _run(anime_search.search_anime("naruto"))          # cache hit
    _run(anime_search.search_anime("bleach"))          # miss, 0 raw hits

    async def boom(query, site_keys=None):
        raise RuntimeError("x")

    monkeypatch.setattr(anime_search, "_arena_search", boom)
    _run(anime_search.search_anime("onepiece"))        # failure

    stats = anime_search.search_stats()["arena"]
    assert stats["searches"] == 3, "naruto, bleach and onepiece all reached the provider"
    assert stats["cache_hits"] == 1
    assert stats["failures"] == 1
    assert stats["last_hits"] == 0
    assert stats["last_ms"] >= 0


def test_reset_search_stats(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    _run(anime_search.search_anime("naruto"))
    anime_search.reset_search_stats()
    assert anime_search.search_stats() == {}


def test_stats_line_mentions_all_nonzero_parts(monkeypatch):
    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    assert anime_search.search_stats_line() == "", "no stats yet -> no line"
    _run(anime_search.search_anime("naruto"))
    _run(anime_search.search_anime("naruto"))
    line = anime_search.search_stats_line()
    assert "1 searches" in line and "1 cached" in line


# ------------------------------------------------------------------ owner surface
def test_anime_sources_card_shows_stats_line():
    rows = [{"id": "alpha", "name": "Alpha", "label": "Alpha", "adult": False,
             "health": "good", "latency": 120}]
    html = cards.anime_sources_card(rows, {"alpha"}, stats_line="🔎 3 searches · ⚡ 2 cached")
    assert "🔎 3 searches · ⚡ 2 cached" in html


def test_owner_panel_renders_search_stats_line(monkeypatch):
    from autoanime.handlers import owner as owner_handlers

    calls = []
    _fake_arena(monkeypatch, calls, ROWS)
    _run(anime_search.search_anime("naruto"))

    captured = {}

    def fake_card(rows, selected, **kw):
        captured.update(kw)
        return "<b>Anime sites</b>"

    monkeypatch.setattr(cards, "anime_sources_card", fake_card)
    rendered = {}

    async def fake_edit(client, chat_id, msg_id, html, buttons=None):
        rendered["html"] = html

    monkeypatch.setattr(owner_handlers, "edit_card", fake_edit)
    monkeypatch.setattr(owner_handlers, "anime_owner_site_buttons", lambda *a, **k: [])
    monkeypatch.setattr(anime_search, "arena_site_rows",
                        lambda include_adult=None: [{"id": "alpha", "name": "Alpha",
                                                     "label": "Alpha", "adult": False,
                                                     "health": "good", "latency": 5}])
    async def fake_disabled():
        return []

    monkeypatch.setattr(anime_search, "disabled_site_keys", fake_disabled)

    class Cb:
        message = type("M", (), {"chat": type("C", (), {"id": 1})(),
                                 "id": 2})()

    _run(owner_handlers._render_anime_sites(None, Cb(), 1))
    assert "searches" in captured.get("stats_line", ""), \
        "the owner sites card must receive the live search-stats line"


# ------------------------------------------------------------------ manga parity
def _fake_manga(monkeypatch, calls, rows, sid="fakesrc"):
    from autoanime.services import manga as manga_service

    class FakeScraper:
        async def search(self, q):
            calls.append((sid, q))
            if rows is None:
                raise RuntimeError("boom")
            return [dict(r) for r in rows]

    monkeypatch.setattr(manga_service, "get_scraper", lambda s: FakeScraper())
    monkeypatch.setattr(manga_service, "source_name", lambda s: "Fake")
    monkeypatch.setattr(manga_service, "list_manga_sources",
                        lambda include_adult=None: [{"id": sid, "name": "Fake", "adult": False}])


MANGA_ROWS = [{"title": "Solo Leveling", "url": "https://x/s/1", "poster": ""}]


def test_manga_second_identical_search_is_cached(monkeypatch):
    from autoanime.services import manga as manga_service
    anime_search._CACHE.clear()
    calls = []
    _fake_manga(monkeypatch, calls, MANGA_ROWS)
    r1 = _run(manga_service.search_manga("solo", sources=["fakesrc"]))
    r2 = _run(manga_service.search_manga("solo", sources=["fakesrc"]))
    assert len(calls) == 1, "the second identical manga search must not re-query"
    assert len(r1) == len(r2) == 1


def test_manga_failed_search_is_not_cached(monkeypatch):
    from autoanime.services import manga as manga_service
    anime_search._CACHE.clear()
    calls = []
    _fake_manga(monkeypatch, calls, None)  # scraper raises
    assert _run(manga_service.search_manga("solo", sources=["fakesrc"])) == []
    r2 = _run(manga_service.search_manga("solo", sources=["fakesrc"]))
    assert len(calls) == 2, "a failed manga search must not be cached"
    assert r2 == []


def test_manga_search_stats_are_tracked(monkeypatch):
    from autoanime.services import manga as manga_service
    anime_search._CACHE.clear()
    anime_search.reset_search_stats()
    calls = []
    _fake_manga(monkeypatch, calls, MANGA_ROWS)
    _run(manga_service.search_manga("solo", sources=["fakesrc"]))
    _run(manga_service.search_manga("solo", sources=["fakesrc"]))  # cache hit
    stats = anime_search.search_stats()["manga:fakesrc"]
    assert stats["searches"] == 1
    assert stats["cache_hits"] == 1
    assert stats["last_hits"] == 1
    anime_search._CACHE.clear()
    anime_search.reset_search_stats()
