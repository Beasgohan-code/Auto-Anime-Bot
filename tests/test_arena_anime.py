"""Tests for the anime-site catalogue (extracted from an upstream reference).

Covers the ``BaseProvider`` adapter that exposes the 146-site catalogue to
the Telegram layer, the public-id normalisation (``provider:source-id`` with
exactly ONE namespace), the user-facing anime-site picker and the owner-side
site management.

Nothing here touches the network: the catalogue's async entry points are
monkeypatched.
"""

from __future__ import annotations

import asyncio

import config
from autoanime import db as db_module
from autoanime.services import anime_search


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _fake_search_all(rows):
    async def _search(query, adult=False, progress=None, deadline=12.0,
                      on_found=None, keys=None):
        if keys is not None:
            wanted = set(keys)
            return [r for r in rows if str(r["id"]).split(":", 1)[0] in wanted]
        return list(rows)
    return _search


def _fake_series_for(info):
    async def _series(sid):
        return info if sid.startswith("9anime") else None
    return _series


ROWS = [
    {"id": "9anime:https://9anime.org.lv/solo", "title": "Solo Leveling",
     "source": "9anime", "cover": ""},
    {"id": "hianime:solo-383", "title": "Solo Leveling Season 2",
     "source": "HiAnime", "cover": ""},
]

SERIES = {
    "title": "Solo Leveling",
    "episodes": [
        {"num": "1", "title": "Episode 1", "url": "https://9anime.org.lv/watch/ep1"},
        {"num": "2", "title": "Episode 2", "url": "https://9anime.org.lv/watch/ep2"},
        {"num": "2.5", "title": "Episode 2.5", "url": "https://9anime.org.lv/watch/ep25"},
    ],
}


# ---------------------------------------------------------------------------
# the catalogue itself
# ---------------------------------------------------------------------------
def test_arena_catalogue_is_complete():
    from anime_sources import arena_sites

    assert len(arena_sites.SITES) >= 140
    adult = [s for s in arena_sites.SITES.values() if s.adult]
    assert 40 <= len(adult) < len(arena_sites.SITES)
    # every site key is a plain identifier and equals its prefix
    for site in arena_sites.SITES.values():
        assert site.key == site.prefix
        assert site.key.replace("_", "").replace("-", "").isalnum()


def test_arena_catalogue_has_one_duplicate_display_name():
    from anime_sources import arena_sites

    names = [s.name for s in arena_sites.SITES.values()]
    dupes = {n for n in names if names.count(n) > 1}
    assert len(dupes) == 1, dupes
    # the UI disambiguates it
    labels = anime_search.arena_site_labels()
    for site in arena_sites.SITES.values():
        if names.count(site.name) > 1:
            assert site.key in labels[site.key]


def test_arena_health_round_trip():
    from anime_sources import arena_sites

    arena_sites.import_health({"9anime": {"fails": 2, "at": 1e12}})
    assert arena_sites.health_state("9anime") == "down"
    exported = arena_sites.export_health()
    assert exported["9anime"]["fails"] == 2
    arena_sites.import_health({})


# ---------------------------------------------------------------------------
# the BaseProvider adapter
# ---------------------------------------------------------------------------
def test_arena_provider_is_registered():
    from anime_sources.arena import ArenaSource
    from anime_sources.base import get_provider, is_provider_url, provider_id_for_url

    provider = get_provider("arena")
    assert isinstance(provider, ArenaSource)
    assert provider.id == "arena"
    assert callable(provider.search) and callable(provider.episodes) and callable(provider.resolve)

    url = "arena://9anime/1/eyJ1IjoiaHR0cHM6Ly85YW5pbWUub3JnLmx2L3dhdGNoL3gxIn0"
    assert is_provider_url(url)
    assert provider_id_for_url(url) == "arena"


def test_arena_episode_url_round_trip():
    from anime_sources.arena import build_episode_url, parse_episode_url

    url = build_episode_url("9anime", "2.5", "https://9anime.org.lv/watch/ep25",
                            "hashvalue", "Solo Leveling", "9anime")
    assert url.startswith("arena://9anime/2.5/")
    parsed = parse_episode_url(url)
    assert parsed["site"] == "9anime"
    assert parsed["ep"] == "2.5"
    assert parsed["url"] == "https://9anime.org.lv/watch/ep25"
    assert parsed["hash"] == "hashvalue"
    assert parsed["title"] == "Solo Leveling"


def test_arena_next_episode_url():
    from anime_sources.base import next_episode_url

    url = "arena://9anime/2/eyJ1IjoieCJ9"
    assert next_episode_url(url) == "arena://9anime/3/eyJ1IjoieCJ9"


def test_arena_adapter_search_episodes_resolve(monkeypatch):
    from anime_sources import arena_extractors, arena_sites
    from anime_sources.arena import ArenaSource

    monkeypatch.setattr(arena_sites, "search_all", _fake_search_all(ROWS))
    monkeypatch.setattr(arena_sites, "series_for", _fake_series_for(SERIES))
    monkeypatch.setattr(arena_extractors, "deepen", lambda found, referer="": found)

    site = arena_sites.SITES["9anime"]
    monkeypatch.setattr(site, "sources", lambda ep, h="": ["https://cdn.example/master.m3u8"],
                        raising=False)

    provider = ArenaSource()
    results = provider.search("solo leveling")
    assert [r.id for r in results] == ["9anime:https://9anime.org.lv/solo", "hianime:solo-383"]
    assert results[0].provider == "arena"
    assert results[0].type == "9anime"

    episodes = provider.episodes("9anime:https://9anime.org.lv/solo")
    assert [e.number for e in episodes] == ["1", "2", "2.5"]
    assert episodes[0].url.startswith("arena://9anime/1/")
    assert episodes[0].title == "Episode 1"

    resolved = provider.resolve(episodes[0].url)
    assert resolved.ep_num == "1"
    assert resolved.title == "Solo Leveling"
    assert resolved.streams and resolved.streams[0]["url"].endswith("master.m3u8")


def test_arena_adapter_reports_missing_series(monkeypatch):
    from anime_sources import arena_sites
    from anime_sources.arena import ArenaSource
    from anime_sources.base import SourceError

    monkeypatch.setattr(arena_sites, "series_for", _fake_series_for(None))
    provider = ArenaSource()
    try:
        provider.episodes("9anime:https://9anime.org.lv/nope")
    except SourceError:
        return
    raise AssertionError("expected SourceError for an unknown series")


# ---------------------------------------------------------------------------
# public ids: exactly one provider namespace
# ---------------------------------------------------------------------------
def test_strip_provider_prefix_removes_every_repetition():
    assert anime_search.strip_provider_prefix("hianime", "hianime:slug-123") == "slug-123"
    # legacy rows were stored with the namespace applied twice
    assert anime_search.strip_provider_prefix("hianime", "hianime:hianime:slug-123") == "slug-123"
    assert anime_search.strip_provider_prefix("arena", "arena:9anime:https://x") == "9anime:https://x"


def test_normalize_id_adds_the_namespace_once():
    assert anime_search.normalize_id("hianime", "slug-123") == "hianime:slug-123"
    assert anime_search.normalize_id("hianime", "hianime:slug-123") == "hianime:slug-123"
    assert anime_search.normalize_id("arena", "9anime:https://x") == "arena:9anime:https://x"


def test_search_anime_returns_single_namespace_ids(monkeypatch):
    from anime_sources import arena_sites

    monkeypatch.setattr(arena_sites, "search_all", _fake_search_all(ROWS))

    # legacy provider: search_provider namespaces the id itself
    monkeypatch.setattr(anime_search, "search_provider",
                        lambda pid, q: [{"title": "Solo Leveling", "id": "hianime:slug-123",
                                         "type": "Hianime", "provider": pid}])
    results = asyncio.run(anime_search.search_anime("solo leveling", source="hianime"))
    assert results and results[0]["id"] == "hianime:slug-123"
    assert results[0]["id"].count("hianime:") == 1


def test_search_anime_includes_the_arena_catalogue(monkeypatch):
    from anime_sources import arena_sites

    monkeypatch.setattr(arena_sites, "search_all", _fake_search_all(ROWS))
    monkeypatch.setattr(anime_search, "search_provider", lambda pid, q: [])
    results = asyncio.run(anime_search.search_anime("solo leveling", source="arena"))
    assert [r["id"] for r in results] == ["arena:9anime:https://9anime.org.lv/solo",
                                          "arena:hianime:solo-383"]
    assert results[0]["provider"] == "arena"
    assert results[0]["source_name"] == "9anime"


def test_get_episodes_hands_the_raw_id_to_the_provider(monkeypatch):
    seen = {}

    class FakeProvider:
        id = "fake"

        def episodes(self, anime_id):
            seen["id"] = anime_id
            return []

    monkeypatch.setattr(anime_search, "get_provider", lambda pid: FakeProvider())
    asyncio.run(anime_search.get_episodes("hianime", "hianime:hianime:slug-123"))
    assert seen["id"] == "slug-123"

    asyncio.run(anime_search.get_episodes("arena", "arena:9anime:https://x"))
    assert seen["id"] == "9anime:https://x"


def test_source_label_uses_the_site_name():
    assert anime_search.source_label({"provider": "arena", "id": "arena:9anime:https://x"}) == "9anime"
    assert anime_search.source_label({"provider": "arena", "id": "arena:9anime:https://x",
                                      "source_name": "9anime"}) == "9anime"
    assert anime_search.source_label({"provider": "hianime", "id": "hianime:x"}) == "Hianime"


# ---------------------------------------------------------------------------
# the user-facing site picker
# ---------------------------------------------------------------------------
def _client():
    from autoanime.testing import MockClient
    return MockClient(username="mock_bot")


def _cb(data, user_id=999):
    from autoanime.testing import MockCallbackQuery, MockChat, MockMessage, MockUser
    return MockCallbackQuery(data=data, from_user=MockUser(user_id=user_id),
                             message=MockMessage(5, MockChat(user_id), text="x"))


def test_anime_site_picker_renders_and_toggles():
    from autoanime.handlers import callbacks

    async def run():
        await db_module.db.init()
        client = _client()
        cb = _cb("animesources")
        await callbacks.callback_router(client, cb)
        assert client.edits, "the picker did not render"
        html = client.edits[-1].get("text") or ""
        assert "Anime sites" in html
        buttons = client.edits[-1]["reply_markup"].inline_keyboard
        assert any("ansrt:" in (b.callback_data or "") for row in buttons for b in row)

        before = await anime_search.user_site_keys(999)
        # canonical selection: the default universe is the searchable set
        # (adult policy applied) — not the full catalogue
        assert len(before) == anime_search.searchable_site_count()

        cb2 = _cb("ansrt:1:hianime")
        await callbacks.callback_router(client, cb2)
        after = await anime_search.user_site_keys(999)
        assert "hianime" not in after
        assert len(after) == len(before) - 1

        cb3 = _cb("ansra")
        await callbacks.callback_router(client, cb3)
        assert len(await anime_search.user_site_keys(999)) == anime_search.searchable_site_count()

        cb4 = _cb("ansrx")
        await callbacks.callback_router(client, cb4)
        assert await anime_search.user_site_keys(999) == []

    asyncio.run(run())


def test_anime_site_picker_pages():
    from autoanime.handlers import callbacks

    async def run():
        await db_module.db.init()
        client = _client()
        cb = _cb("ansrc:2")
        await callbacks.callback_router(client, cb)
        assert client.edits
        assert "Anime sites" in (client.edits[-1].get("text") or "")

    asyncio.run(run())


def test_owner_can_disable_an_anime_site():
    from autoanime.handlers import callbacks

    async def run():
        await db_module.db.init()
        client = _client()
        cb = _cb("own:animesites", user_id=config.OWNER_ID)
        await callbacks.callback_router(client, cb)
        assert client.edits, "the owner site list did not render"

        cb2 = _cb("own:animesitetoggle:1:9anime", user_id=config.OWNER_ID)
        await callbacks.callback_router(client, cb2)
        assert "9anime" in await anime_search.disabled_site_keys()
        assert "9anime" not in await anime_search.user_site_keys(999)

        # a non-owner cannot touch it
        cb3 = _cb("own:animesitetoggle:1:9anime", user_id=config.OWNER_ID + 7)
        await callbacks.callback_router(client, cb3)
        assert "9anime" in await anime_search.disabled_site_keys()

        await anime_search.set_disabled_site_keys([])
    asyncio.run(run())


def test_owner_panel_lists_the_anime_sites():
    from autoanime.handlers import owner

    async def run():
        await db_module.db.init()
        html = await owner._panel_card()
        assert "Anime sites" in html

    asyncio.run(run())


# ---------------------------------------------------------------------------
# registry / vendors
# ---------------------------------------------------------------------------
def test_arena_sites_are_listed_as_vendors():
    from autoanime.services import vendors

    from anime_sources import arena_sites

    counts = vendors.vendor_counts(include_adult=True)
    assert counts["anime_site"] == len(arena_sites.all_sites(adult=True))
    assert counts["anime_site"] >= 5
    assert counts["anime"] >= 5
    rows = vendors.vendor_rows(include_adult=True)
    active = {s.key for s in arena_sites.all_sites(adult=True)}
    assert any(r["kind"] == "anime_site" and r["id"] in active for r in rows)
    assert not any(r["kind"] == "anime_site" and r["id"] in arena_sites.DISABLED_KEYS
                   for r in rows)


def test_sources_card_stays_inside_the_telegram_limit():
    from autoanime.services import manga as manga_service, tube as tube_service, video as video_service
    from autoanime.ui import cards

    animes = [name for _, name in anime_search.available_anime_sources()]
    mangas = [f"{s['id']} — {s['name']}" + (" 🔞" if s["adult"] else "")
              for s in manga_service.list_manga_sources(include_adult=True)]
    tubes = [f"{s['id']} — {s['name']}" for s in tube_service.list_tube_sources()]
    videos = [f"{s['id']} — {s['name']}" + (" 🔞" if s["adult"] else "")
              for s in video_service.list_video_sources(include_adult=True)]
    sites = len(anime_search.arena_site_rows(include_adult=True))
    html = cards.sources_card(len(mangas), animes, mangas, tubes, videos, sites)
    assert len(html) < 4096, len(html)
    assert "Anime sites" in html


def test_adult_anime_sites_are_hidden_by_default():
    from anime_sources import arena_sites

    rows = anime_search.arena_site_rows(include_adult=False)
    assert rows and all(not r["adult"] for r in rows)
    assert len(rows) < len(arena_sites.SITES)


def test_arena_health_is_persisted():
    async def run():
        await db_module.db.init()
        from anime_sources import arena_sites
        arena_sites.mark_bad("9anime")
        arena_sites.mark_bad("9anime")
        assert arena_sites.health_state("9anime") == "down"
        await anime_search.save_health()
        # wipe the in-memory state and restore it from the database
        arena_sites._fails.clear()
        arena_sites._down_at.clear()
        assert arena_sites.health_state("9anime") == "good"
        await anime_search.load_health()
        assert arena_sites.health_state("9anime") == "down"
        arena_sites._fails.clear()
        arena_sites._down_at.clear()

    asyncio.run(run())


# ---------------------------------------------------------------------------
# download routing
# ---------------------------------------------------------------------------
def test_arena_episode_download_routes_through_the_provider(monkeypatch, tmp_path):
    import queue

    import anime_sources
    from anime_sources import arena_extractors, arena_sites
    from anime_sources.arena import build_episode_url

    written = {}

    def fake_download(stream_url, headers, task_dir, save_name, title, progress_queue, dl_type="sub"):
        path = task_dir / f"{save_name}.mp4"
        path.write_bytes(b"video")
        written["url"] = stream_url
        progress_queue.put({"finished": True, "filename": str(path), "title": save_name})
        return str(path)

    monkeypatch.setattr(anime_sources, "download_stream", fake_download)
    monkeypatch.setattr(arena_sites.SITES["9anime"], "sources",
                        lambda ep, h="": ["https://cdn.example/master.m3u8"], raising=False)
    monkeypatch.setattr(arena_extractors, "deepen", lambda found, referer="": found)
    url = build_episode_url("9anime", "3", "https://9anime.org.lv/watch/ep3", "",
                            "Solo Leveling", "9anime")
    q: "queue.Queue" = queue.Queue()
    ok = anime_sources.download_provider_episode(url, tmp_path, q, quality="auto",
                                                 name_override="Solo Leveling",
                                                 season_override="1", ep_num_override="3")
    assert ok is True
    assert written["url"] == "https://cdn.example/master.m3u8"
    assert list(tmp_path.glob("*.mp4"))
