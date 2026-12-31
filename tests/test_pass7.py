"""Pass 7 regression tests: circuit breaker, adaptive timeouts, adult gating,
arena pruning, new tube sources and upload split paths."""
from __future__ import annotations

import asyncio
from pathlib import Path


def _run(coro):
    return asyncio.run(coro)


def test_breaker_opens_after_failures_and_skips(monkeypatch):
    from autoanime.services import anime_search as svc

    svc.reset_breakers()
    monkeypatch.setattr(svc, "available_anime_sources", lambda: [("a", "A")])
    calls = []

    async def fake_fetch(pid, query, site_keys=None):
        calls.append(pid)
        return [], False

    monkeypatch.setattr(svc, "_fetch_provider", fake_fetch)
    _run(svc.search_anime("q"))
    _run(svc.search_anime("q"))
    assert svc.breaker_open("a")
    _run(svc.search_anime("q"))
    assert calls == ["a", "a"], "open breaker must skip the provider"
    svc.reset_breakers()


def test_adaptive_timeout_bounds(monkeypatch):
    from autoanime.services import anime_search as svc, searchcache

    monkeypatch.setattr(svc.config, "ANIME_SEARCH_TIMEOUT", 10)
    svc.reset_search_stats()
    base = svc._provider_timeout("new")
    assert base == 10
    searchcache.note_stats("fast", hits=1, ok=True, ms=0.5)
    assert svc._provider_timeout("fast") < 10
    searchcache.note_stats("slow", hits=1, ok=True, ms=9.5)
    assert svc._provider_timeout("slow") > 10
    svc.reset_search_stats()


def test_adult_anime_providers_are_gated(monkeypatch):
    from autoanime.services import anime_search as svc

    monkeypatch.setattr(svc.config, "ANIME_ADULT_SOURCES", False)
    ids = [pid for pid, _ in svc.available_anime_sources()]
    assert "animeheaven" in ids and "hanime1" not in ids
    monkeypatch.setattr(svc.config, "ANIME_ADULT_SOURCES", True)
    ids = [pid for pid, _ in svc.available_anime_sources()]
    assert {"hanime1", "hentaibros", "hstream2", "h4free"} <= set(ids)
    # 15+ registered providers (non-adult + adult + arena)
    assert len(svc.ANIME_SOURCES) + len(svc.ADULT_ANIME_SOURCES) + 1 >= 15


def test_all_registered_providers_construct(monkeypatch):
    from anime_sources.base import get_provider
    from autoanime.services import anime_search as svc

    for pid in svc.ANIME_SOURCES + svc.ADULT_ANIME_SOURCES + ["arena"]:
        p = get_provider(pid)
        assert p is not None


def test_arena_pruned_catalogue_excludes_known_dead():
    from anime_sources import arena_sites

    active = {s.key for s in arena_sites.all_sites(adult=True)}
    assert active.isdisjoint(arena_sites.DISABLED_KEYS)
    assert active, "at least one healthy arena site remains"
    assert len(arena_sites.SITES) == len(active) + len(arena_sites.DISABLED_KEYS)


def test_tube_backed_provider_search_episodes_resolve(monkeypatch):
    from anime_sources.site_providers import HentaiBrosProvider
    from tube_sources.base import ResolvedStream, TubeResult

    class FakeTube:
        def search(self, q, limit=12):
            return [TubeResult(title="Sakura", url="https://hentaibros.net/sakura/",
                               source="hentaibros", source_name="HentaiBros")]

        def resolve(self, url):
            return ResolvedStream(title="Sakura", stream_url="https://cdn/x.mp4",
                                  page_url=url, headers={"Referer": "https://hentaibros.net/"})

    p = HentaiBrosProvider()
    monkeypatch.setattr(p, "_source", lambda: FakeTube())
    rows = p.search("sakura")
    assert rows and rows[0].provider == "hentaibros"
    eps = p.episodes(rows[0].id)
    assert eps and eps[0].url == "https://hentaibros.net/sakura/"
    res = p.resolve(eps[0].url)
    assert res.streams and res.streams[0].url == "https://cdn/x.mp4"


def test_upload_split_path_uses_documents(monkeypatch, tmp_path):
    import config
    from autoanime.services import downloader

    big = tmp_path / "big.mp4"
    big.write_bytes(b"0" * 4096)
    p1, p2 = tmp_path / "p1.mp4", tmp_path / "p2.mp4"
    p1.write_bytes(b"1" * 1024)
    p2.write_bytes(b"2" * 1024)
    thumb = tmp_path / "t.jpg"
    thumb.write_bytes(b"t")
    monkeypatch.setattr(downloader, "probe_media", lambda p: {"duration": 5})
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0.000001)
    monkeypatch.setattr(downloader, "split_video", lambda p, mb: [str(p1), str(p2)])
    calls = []

    class C:
        async def send_document(self, **kw):
            calls.append(("doc", kw))

        async def send_video(self, **kw):
            calls.append(("vid", kw))

    res = _run(downloader.upload_media(C(), 1, big, "cap", thumbnail=str(thumb)))
    assert res["parts"] == 2
    assert [c[0] for c in calls] == ["doc", "doc"]
    assert all(c[1]["thumb"] == str(thumb) for c in calls)


def test_arena_search_covers_all_searchable_sites(monkeypatch):
    from anime_sources import arena_sites

    assert len(arena_sites.all_sites(adult=True)) >= 100
    assert len(arena_sites.all_sites(adult=False)) >= 60
    attempted = []

    class FakeSite:
        def __init__(self, key):
            self.key = key
            self.name = key
            self.adult = False
            self.domains = ()
            self.search = lambda q: []

    def fake_all_sites(adult=True):
        return [FakeSite(f"s{i}") for i in range(12)]

    def fake_search_and_mark(site, query):
        attempted.append(site.key)
        return []

    async def fake_to_thread(fn, *a, **k):
        return fn(*a, **k)

    monkeypatch.setattr(arena_sites, "all_sites", fake_all_sites)
    monkeypatch.setattr(arena_sites, "_search_and_mark", fake_search_and_mark)
    monkeypatch.setattr(arena_sites.asyncio, "to_thread", fake_to_thread)
    monkeypatch.setattr(arena_sites, "is_down", lambda k: True)
    rows = _run(arena_sites.search_all("q", deadline=5))
    assert rows == []
    assert sorted(attempted) == sorted(f"s{i}" for i in range(12))


def test_searchable_count_exposes_coverage(monkeypatch):
    from anime_sources import arena_sites
    from autoanime.services import anime_search as svc

    monkeypatch.setattr(svc.config, "ANIME_ADULT_SOURCES", False)
    monkeypatch.setattr(svc.config, "ANIME_ARENA_ADULT", False)
    assert svc.searchable_site_count() == len(arena_sites.all_sites(adult=False))
    monkeypatch.setattr(svc.config, "ANIME_ARENA_ADULT", True)
    assert svc.searchable_site_count() == len(arena_sites.all_sites(adult=True))
