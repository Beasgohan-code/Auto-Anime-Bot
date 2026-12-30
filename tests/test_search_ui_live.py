"""Live search UI (reference UI-style thinking, better: real per-source board).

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

    def cb(pid, count, rows):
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


# ---------------------------------------------- grouped results table board
def _make_board(query="dragon ball", total=99):
    from autoanime.ui.thinking import LiveBoard
    return LiveBoard(query, total=total)


def test_live_board_groups_titles_across_providers_and_ranks_exact_first():
    board = _make_board()
    board.add([
        ("Dragon Ball Z", "Erofus", False),
        ("Dragon Ball", "MangaKatana", False),
    ])
    board.provider_done()
    board.add([
        ("Dragon Ball", "MangaNow", False),
        ("Dragon Ball GT", "Mangabat", False),
        ("dragon ball!", "Comizy", False),      # normalises into the same group
    ])
    board.provider_done()
    rows = board.table_rows()
    assert rows[0][0] == 1 and rows[0][1] == "Dragon Ball", \
        "the exact match with the most sites ranks first"
    assert "MangaKatana" in rows[0][2] and "MangaNow" in rows[0][2] \
        and "Comizy" in rows[0][2], "all sites that found the title are listed"
    assert len(rows) == 3


def test_live_board_sites_cell_caps_at_three_with_plus_n():
    board = _make_board()
    board.add([
        ("Overload", "SiteA", False), ("Overload", "SiteB", False),
        ("Overload", "SiteC", False), ("Overload", "SiteD", False),
        ("Overload", "SiteE", False),
    ])
    rows = board.table_rows()
    assert "+2" in rows[0][2], "five sites render as three names + '+2'"


def test_live_board_adult_titles_get_an_18_badge():
    board = _make_board()
    board.add([("Lust Overload", "Erofus", True)])
    html_rows = board.table_rows()
    assert "18" in html_rows[0][1], "adult titles carry the 18 badge"


def test_live_board_answered_line():
    board = _make_board(total=99)
    board.provider_done(); board.provider_done()
    line = board.answered_line()
    assert "2 of 99" in line and "answered" in line


def test_processing_card_renders_grouped_table():
    from autoanime.ui.thinking import processing_card
    html = processing_card(
        "Searching manga", "dragon ball", 3, 14.0,
        table_rows=[(1, "Dragon Ball", "MangaKatana, MangaNow, Comizy +5"),
                    (2, "Dragon Ball Z", "Erofus")],
        answered_line="42 of 99 sites have answered")
    assert "<table" in html, "richgram original tables"
    assert "Title" in html and "Sites" in html
    assert "42 of 99 sites have answered" in html
    assert "MangaKatana, MangaNow, Comizy +5" in html
    assert "Erofus" in html


def test_processing_card_table_escapes_html():
    from autoanime.ui.thinking import processing_card
    html = processing_card(
        "q", "x", 0, None,
        table_rows=[(1, "<script>bad</script>", "Site<b>x</b>")],
        answered_line="1 of 2 sites have answered")
    assert "<script>" not in html and "<b>x</b>" not in html
    assert "bad" in html and "Site" in html


def test_search_anime_passes_rows_to_progress_cb(monkeypatch):
    from autoanime.services import anime_search as svc

    monkeypatch.setattr(svc, "available_anime_sources",
                        lambda: [("provA", "Provider A")])

    async def fake_one(pid, query, site_keys=None):
        return [{"title": f"T from {pid}", "id": f"{pid}-1", "provider": pid,
                 "source_name": "SrcName"}]

    monkeypatch.setattr(svc, "_search_one", fake_one)
    events = []

    def cb(pid, count, rows):
        events.append((pid, count, rows))

    _run(svc.search_anime("query", progress_cb=cb))
    pid, count, rows = events[0]
    assert (pid, count) == ("provA", 1)
    assert rows and rows[0]["title"] == "T from provA", \
        "the live board needs the actual rows, not just counts"


def test_search_manga_passes_rows_to_progress_cb(monkeypatch):
    from autoanime.services import manga as manga_service

    class FakeScraper:
        async def search(self, q):
            return [{"title": "Solo Leveling", "url": "https://x/1",
                     "source_name": "Fake"}]

    monkeypatch.setattr(manga_service, "get_scraper", lambda s: FakeScraper())
    monkeypatch.setattr(manga_service, "source_name", lambda s: "Fake")
    monkeypatch.setattr(manga_service, "list_manga_sources",
                        lambda include_adult=None: [{"id": "fakesrc", "name": "Fake",
                                                     "adult": False}])
    events = []

    def cb(sid, count, rows):
        events.append((sid, count, rows))

    _run(manga_service.search_manga("solo", progress_cb=cb))
    sid, count, rows = events[0]
    assert (sid, count) == ("fakesrc", 1)
    assert rows and rows[0]["title"] == "Solo Leveling"


def test_run_processing_streams_the_grouped_table(monkeypatch):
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

    board = _make_board(query="q", total=2)
    board.add([("Title A", "Site1", False)])

    async def slow_search():
        await asyncio.sleep(0.12)
        return ["r1"]

    async def scenario():
        return await th.run_processing(
            None, 1, "Searching", "q", slow_search(),
            min_interval=0.05, live_rows_fn=lambda: board)

    _run(scenario())
    streamed = "".join(updates)
    assert "Title A" in streamed and "Site1" in streamed, \
        "the grouped table must reach the panel while the search runs"
    assert "<table" in streamed


# ---------------------------------------------- fixes: rich table, labels, adult keys
def test_processing_card_uses_richgram_table_not_monospace():
    from autoanime.ui.thinking import processing_card
    html = processing_card(
        "Searching anime", "dragon ball", 3, 14.0,
        table_rows=[(1, "Dragon Ball", "AnimeHeaven, 9anime +2")],
        answered_line="42 of 99 sites have answered")
    assert "<table" in html and "<th>" in html and "<td>" in html
    assert "<pre>" not in html, "richgram original tables, not a mono box"


def test_processing_card_shows_waiting_state_before_first_answer():
    from autoanime.ui.thinking import processing_card
    html = processing_card(
        "Searching anime", "dragon ball", 1, 2.0,
        table_rows=[], answered_line="0 of 99 sites have answered")
    assert "0 of 99 sites have answered" in html
    assert "Waiting" in html, "no dead frame while the fan-out runs"


def test_adult_site_keys_returns_only_truly_adult(monkeypatch):
    from autoanime.services import anime_search as svc
    import anime_sources.arena_sites as arena_sites

    class Site:
        def __init__(self, key, adult=False):
            self.key = key
            self.adult = adult
            self.name = key.capitalize()

    sites = {"general1": Site("general1"), "general2": Site("general2"),
             "xadult1": Site("xadult1", adult=True)}
    monkeypatch.setattr(arena_sites, "SITES", sites)
    keys = svc.adult_site_keys()
    assert keys == {"xadult1"}, \
        "all_sites(adult=True) INCLUDES adult sites — the helper must filter itself"


def test_arena_display_names_map_site_keys_to_labels(monkeypatch):
    from autoanime.services import anime_search as svc
    import anime_sources.arena_sites as arena_sites

    class Site:
        def __init__(self, key, name):
            self.key = key
            self.adult = False
            self.name = name

    monkeypatch.setattr(arena_sites, "SITES",
                        {"aheaven": Site("aheaven", "AnimeHeaven"),
                         "tv9": Site("tv9", "9anime")})
    names = svc.arena_display_names()
    assert names["aheaven"] == "AnimeHeaven"
    assert names["tv9"] == "9anime"


def test_live_board_dedupes_repeated_site_names():
    board = _make_board()
    board.add([("Dragon Ball", "AnimeHeaven", False),
               ("Dragon Ball", "AnimeHeaven", False),
               ("Dragon Ball", "9anime", False)])
    rows = board.table_rows()
    assert "AnimeHeaven, 9anime" in rows[0][2]
    assert "AnimeHeaven, AnimeHeaven" not in rows[0][2]


# ---------------------------------------------- reference UI style: no processing chrome
def test_search_frame_is_manhua_bot_minimal():
    from autoanime.ui.thinking import search_frame

    html = search_frame("dragon ball", 3, 14.0,
                        table_rows=[(1, "Dragon Ball", "AnimeHeaven, 9anime")],
                        answered_line="42 of 99 sites have answered")
    assert "⋯" in html and "Searching ALL sources for" in html
    assert "<blockquote" in html and "dragon ball" in html
    assert "42 of 99 sites have answered" in html
    assert "<table" in html
    for chrome in ("⚙ Processing", "tg-thinking", "Live — this card updates itself"):
        assert chrome not in html, f"no processing-card chrome: {chrome}"


def test_search_frame_waiting_state():
    from autoanime.ui.thinking import search_frame

    html = search_frame("q", 1, 2.0, table_rows=[],
                        answered_line="0 of 99 sites have answered")
    assert "0 of 99 sites have answered" in html and "Waiting" in html
    assert "⚙" not in html


def test_run_search_streams_manhua_bot_frames(monkeypatch):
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
    board = _make_board(query="q", total=2)
    board.add([("Title A", "Site1", False)])

    async def slow_search():
        await asyncio.sleep(0.12)
        return ["r1"]

    async def scenario():
        return await th.run_search(None, 1, "q", slow_search(),
                                   min_interval=0.05,
                                   live_rows_fn=lambda: board)

    panel, res = _run(scenario())
    assert res == ["r1"]
    streamed = "".join(updates)
    assert "Searching ALL sources for" in streamed
    assert "Title A" in streamed, "the live table streams in the manhua-bot frame"
    assert "⚙ Processing" not in streamed and "tg-thinking" not in streamed


def test_search_handlers_use_run_search(monkeypatch):
    """anime, manga and tube search flows must use the manhua-bot-style
    run_search (no processing card)."""
    import inspect
    from autoanime.handlers import anime, manga, tube
    for mod in (anime, manga, tube):
        src = inspect.getsource(mod)
        assert "run_search(" in src, f"{mod.__name__} still uses the processing card"
        assert "run_thinking(" not in src, f"{mod.__name__} must not keep run_thinking"
