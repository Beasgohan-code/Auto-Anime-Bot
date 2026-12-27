"""Canonical site selection (A6) — one source of truth for selection + counting.

``resolve_site_selection`` is THE selection function; everything else
delegates. Tests also prove unrelated (non-arena) providers keep working
when a user restricts their arena sites.
"""
import asyncio

import pytest


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def svc(monkeypatch):
    from autoanime.services import anime_search as s
    # deterministic 6-site catalogue: 4 general + 2 adult
    class Site:
        def __init__(self, key, adult=False):
            self.key = key
            self.adult = adult
            self.name = key.capitalize()

    sites = {k: Site(k) for k in ("alpha", "beta", "gamma", "delta")}
    sites["xadult1"] = Site("xadult1", adult=True)
    sites["xadult2"] = Site("xadult2", adult=True)
    import anime_sources.arena_sites as arena_sites
    monkeypatch.setattr(arena_sites, "SITES", sites)
    monkeypatch.setattr(s.config, "ANIME_ADULT_SOURCES", False)
    monkeypatch.setattr(s.config, "ANIME_SITES", [])
    yield s


def test_resolve_default_selection_covers_the_searchable_universe(svc):
    keys, total, effective = _run(svc.resolve_site_selection(None))
    assert total == 4, "total is the searchable universe (adult policy applied)"
    assert svc.arena_site_count() == 6, "the full catalogue stays countable"
    assert effective == 4, "adult sites are out of the default universe"
    assert set(keys) == {"alpha", "beta", "gamma", "delta"}


def test_resolve_with_adult_enabled_grows_the_universe(svc, monkeypatch):
    monkeypatch.setattr(svc.config, "ANIME_ADULT_SOURCES", True)
    _keys, _total, effective = _run(svc.resolve_site_selection(None))
    assert effective == 6


def test_user_custom_selection_prunes_stale_keys(svc, monkeypatch):
    async def fake_selection(user_id):
        return "custom", ["alpha", "beta", "ghost-site-from-old-db"]

    monkeypatch.setattr(svc, "user_selection", fake_selection)
    keys, _total, effective = _run(svc.resolve_site_selection(42))
    assert set(keys) == {"alpha", "beta"}, \
        "stale db keys must never reach the search"
    assert effective == 2


def test_crafted_selection_cannot_resurrect_disabled_or_adult_sites(svc, monkeypatch):
    async def fake_selection(user_id):
        return "custom", ["alpha", "xadult1", "xadult2"]

    async def fake_disabled():
        return ["beta"]

    monkeypatch.setattr(svc, "user_selection", fake_selection)
    monkeypatch.setattr(svc, "disabled_site_keys", fake_disabled)
    keys, _total, effective = _run(svc.resolve_site_selection(42))
    assert set(keys) == {"alpha"}, "disabled + adult keys must be dropped"
    assert effective == 1


def test_anime_sites_pin_restricts_everyone(svc, monkeypatch):
    monkeypatch.setattr(svc.config, "ANIME_SITES", ["alpha", "beta", "xadult1"])
    _keys, _total, effective = _run(svc.resolve_site_selection(None))
    assert effective == 2, "the pin intersects the adult policy too"


def test_mode_none_selects_nothing(svc, monkeypatch):
    async def fake_selection(user_id):
        return "none", []

    monkeypatch.setattr(svc, "user_selection", fake_selection)
    keys, _total, effective = _run(svc.resolve_site_selection(1))
    assert keys == [] and effective == 0


def test_user_site_keys_and_effective_count_can_never_diverge(svc, monkeypatch):
    async def fake_selection(user_id):
        return "custom", ["alpha", "gamma", "nope"]

    async def fake_disabled():
        return ["gamma"]

    monkeypatch.setattr(svc, "user_selection", fake_selection)
    monkeypatch.setattr(svc, "disabled_site_keys", fake_disabled)
    keys = _run(svc.user_site_keys(42))
    count = _run(svc.effective_site_count(42))
    assert count == len(keys) == 1, "the two public APIs must agree exactly"


def test_searchable_site_count_uses_the_universe(svc):
    assert svc.searchable_site_count() == 4
    assert svc.arena_site_count() == 6


def test_restricted_sites_still_search_unrelated_providers(svc, monkeypatch):
    """Regression: user site selection applies ONLY to the arena provider —
    legacy providers must be searched regardless."""
    called = []

    async def fake_one(pid, query, site_keys=None):
        called.append((pid, tuple(site_keys or ())))
        if pid == "arena":
            return []
        return [{"title": f"Legacy {pid}", "id": f"{pid}-1", "provider": pid}]

    monkeypatch.setattr(svc, "_search_one", fake_one)

    async def fake_selection(user_id):
        return "custom", ["alpha"]

    monkeypatch.setattr(svc, "user_selection", fake_selection)

    async def scenario():
        return await svc.search_anime("q", site_keys=await svc.user_site_keys(42))

    results = _run(scenario())
    pids = [pid for pid, _k in called]
    assert "provA" in pids or len(pids) >= 1
    arena_calls = [k for pid, k in called if pid == "arena"]
    non_arena = [k for pid, k in called if pid != "arena"]
    if arena_calls:
        assert arena_calls[0] == ("alpha",), "arena gets the restricted keys"
    for k in non_arena:
        assert k == (), "legacy providers must NOT be filtered by arena site keys"
    assert results, "legacy providers still answer"


def test_owner_rows_still_work(svc):
    rows = svc.arena_site_rows(include_adult=True)
    assert len(rows) == 6, "the owner view keeps its explicit opt-in"
    assert any(r["id"] == "xadult1" for r in rows)
