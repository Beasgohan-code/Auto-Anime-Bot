"""Tests for the upstream integration pass.

Covers the arena site catalog, the premium (custom) emoji layer, the
owner-only encoding policy, the owner panel, the keep-alive server and the
crash-safe job queue.
"""

from __future__ import annotations

import asyncio
import json
import urllib.request

import pytest

import config
from autoanime import db as db_module
from autoanime.services import encoding_policy, emoji as emoji_service
from autoanime.services.jobs import Job, manager


# ---------------------------------------------------------------------------
# arena site catalog
# ---------------------------------------------------------------------------
def test_arena_catalog_is_registered():
    from sources.scrapers._arena_catalog import CATALOG
    from autoanime.services import manga as manga_service

    assert len(CATALOG) >= 80
    ids = {s["id"] for s in manga_service.list_manga_sources(include_adult=True)}
    assert {meta["key"] for meta in CATALOG.values()} <= ids


def test_arena_catalog_classes_expose_metadata():
    from sources.scrapers._arena_catalog import CATALOG

    for cls_name, meta in CATALOG.items():
        cls = getattr(__import__("sources.scrapers._arena_catalog", fromlist=[cls_name]), cls_name)
        assert cls.source_id == meta["key"]
        assert cls.display_name == meta["name"]
        assert isinstance(cls.adult, bool)
        assert meta["base_url"].startswith("http")


def test_arena_sources_expose_the_legacy_interface():
    from sources.scrapers._arena_catalog import CATALOG
    from autoanime.services import manga as manga_service

    for meta in CATALOG.values():
        scraper = manga_service.get_scraper(meta["key"])
        assert callable(getattr(scraper, "search", None)), meta["key"]
        assert callable(getattr(scraper, "get_chapters", None)), meta["key"]
        assert callable(getattr(scraper, "get_pictures", None)), meta["key"]


def test_video_vendors_are_registered():
    from sources.video import video_vendors

    rows = video_vendors(include_adult=True)
    assert len(rows) >= 14
    assert all(r["name"] and r["url"].startswith("http") for r in rows)


def test_vendor_registry_counts_every_family():
    from autoanime.services.vendors import vendor_counts, vendor_rows

    rows = vendor_rows(include_adult=True)
    kinds = {r["kind"] for r in rows}
    assert {"anime", "manhua", "video"} <= kinds
    counts = vendor_counts(include_adult=True)
    assert counts["manhua"] >= 120
    assert counts["video"] >= 14


# ---------------------------------------------------------------------------
# premium (custom) emoji
# ---------------------------------------------------------------------------
def test_premium_emoji_is_untouched_without_a_mapping():
    emoji_service.set_mapping({})
    assert emoji_service.apply("<h3>🔥 Test</h3>") == "<h3>🔥 Test</h3>"


def test_premium_emoji_wraps_registered_glyphs():
    emoji_service.set_mapping({"🔥": "111", "✅": "222"})
    out = emoji_service.apply("🔥 ok ✅")
    assert '<tg-emoji emoji-id="111">🔥</tg-emoji>' in out
    assert '<tg-emoji emoji-id="222">✅</tg-emoji>' in out
    # a glyph with no mapping stays a standard emoji
    assert "🎬" in emoji_service.apply("🎬")


def test_premium_emoji_does_not_double_wrap():
    emoji_service.set_mapping({"🔥": "111"})
    once = emoji_service.apply("🔥")
    assert emoji_service.apply(once) == once


def test_premium_emoji_strip_returns_the_standard_emoji():
    emoji_service.set_mapping({"🔥": "111"})
    assert emoji_service.strip(emoji_service.apply("🔥")) == "🔥"


def test_premium_emoji_env_parsing():
    assert emoji_service._parse_env('{"🔥": "1"}') == {"🔥": "1"}
    assert emoji_service._parse_env("🔥=1;✅=2") == {"🔥": "1", "✅": "2"}
    assert emoji_service._parse_env("") == {}
    assert emoji_service._parse_env("not json {") == {}


def test_button_carries_the_custom_emoji_icon():
    from autoanime.ui.keys import btn

    emoji_service.set_mapping({"🔥": "111"})
    button = btn("🔥 Search", "hint:anime", raw=True)
    assert getattr(button, "icon_custom_emoji_id", None) == "111"
    emoji_service.set_mapping({})
    plain = btn("🔥 Search", "hint:anime", raw=True)
    assert getattr(plain, "icon_custom_emoji_id", None) is None


def test_premium_emoji_db_round_trip():
    async def run():
        await db_module.db.init()
        await emoji_service.set_emoji("🧪", "999888")
        assert await db_module.db.get_premium_emoji("🧪") == "999888"
        assert "🧪" in await db_module.db.all_premium_emoji()
        assert emoji_service.emoji_id_for("🧪") == "999888"
        assert await emoji_service.remove_emoji("🧪") is True
        assert await db_module.db.get_premium_emoji("🧪") is None
        assert emoji_service.emoji_id_for("🧪") is None

    asyncio.run(run())


# ---------------------------------------------------------------------------
# sequence-aware tokenisation
# ---------------------------------------------------------------------------
def test_emoji_clusters_are_grouped_into_one_sequence():
    clusters = [c for _s, _e, c in emoji_service.iter_clusters(
        "a⏱️b👨‍👩‍👦c1️⃣d👍🏽e")]
    assert clusters == ["⏱️", "👨‍👩‍👦", "1️⃣", "👍🏽"]


def test_premium_emoji_matches_a_variation_selector_sequence():
    # registered without the selector, the source has it
    emoji_service.set_mapping({"⏱": "555"})
    out = emoji_service.apply("⏱️ done")
    assert out == '<tg-emoji emoji-id="555">⏱️</tg-emoji> done'
    assert emoji_service.emoji_id_for("⏱️") == "555"
    emoji_service.set_mapping({})


def test_premium_emoji_keeps_the_original_glyph_as_the_fallback():
    emoji_service.set_mapping({"👨‍👩‍👦": "777"})
    out = emoji_service.apply("👨‍👩‍👦")
    assert out == '<tg-emoji emoji-id="777">👨‍👩‍👦</tg-emoji>'
    assert emoji_service.strip(out) == "👨‍👩‍👦"
    emoji_service.set_mapping({})


def test_premium_emoji_does_not_double_wrap_other_glyphs():
    emoji_service.set_mapping({"🔥": "111", "✅": "222"})
    out = emoji_service.apply("🔥 ok ✅")
    # the already wrapped part stays untouched, the other one is wrapped
    assert out.count("<tg-emoji") == 2
    assert emoji_service.apply(out) == out
    emoji_service.set_mapping({})


def test_button_icon_uses_the_first_mapped_cluster():
    emoji_service.set_mapping({"⏱": "555"})
    assert emoji_service.button_icon("⏱️ Uptime") == "555"
    assert emoji_service.button_icon("no emoji here") is None
    emoji_service.set_mapping({})


# ---------------------------------------------------------------------------
# the curated catalogue
# ---------------------------------------------------------------------------
def test_catalogue_covers_every_glyph_the_bot_renders():
    from autoanime.services import emoji_catalogue

    catalogue = emoji_catalogue.CATALOGUE
    assert len(catalogue) >= 100
    for glyph, (emoji_id, _source, _pack) in catalogue.items():
        assert emoji_id.isdigit(), glyph
        assert glyph, "empty key"


def test_catalogue_covers_the_glyphs_that_had_no_direct_entry():
    from autoanime.services import emoji_catalogue

    # these had no counterpart in the community catalogues
    for glyph in ("→", "⏪", "⏭", "⏱️", "➤", "➥", "🟡"):
        assert glyph in emoji_catalogue.CATALOGUE, glyph
        assert glyph in emoji_catalogue.SUBSTITUTES, glyph


def test_catalogue_leaves_the_progress_bar_glyphs_alone():
    from autoanime.services import emoji_catalogue

    for glyph in ("▰", "▱"):
        assert glyph not in emoji_catalogue.CATALOGUE
        assert glyph in emoji_catalogue.EXCLUDED


def test_every_glyph_the_bot_renders_is_in_the_catalogue():
    """AST-scan the runtime modules: every emoji in a rendered string must
    be a catalogue entry or a deliberately excluded glyph.

    Docstrings are skipped — they document the catalogue itself and are
    never sent to Telegram.
    """
    import ast
    import pathlib

    import autoanime

    root = pathlib.Path(autoanime.__file__).resolve().parent.parent
    files = sorted(
        list((root / "autoanime").rglob("*.py"))
        + list((root / "anime_sources").rglob("*.py"))
        + list((root / "sources").rglob("*.py"))
        + list((root / "tube_sources").rglob("*.py"))
        + [root / "bot.py", root / "config.py"]
    )
    assert len(files) > 50  # the scan must actually see the runtime tree

    from autoanime.services import emoji_catalogue

    uncovered: dict[str, list[str]] = {}
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - a broken runtime file
            continue
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef,
                                 ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        }
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and id(node) not in docstrings):
                for _s, _e, cluster in emoji_service.iter_clusters(node.value):
                    if (cluster not in emoji_catalogue.CATALOGUE
                            and cluster not in emoji_catalogue.EXCLUDED):
                        uncovered.setdefault(cluster, []).append(
                            f"{path.relative_to(root)}:{node.lineno}")
    assert not uncovered, uncovered



def test_catalogue_ids_always_come_from_one_source_glyph():
    from autoanime.services import emoji_catalogue

    # a substituted glyph borrows the id of its sibling, so an id may be
    # shared — but it must always point at the *same* catalogue glyph.
    by_id: dict[str, set[str]] = {}
    for _glyph, (emoji_id, source, _pack) in emoji_catalogue.CATALOGUE.items():
        by_id.setdefault(emoji_id, set()).add(source)
    for emoji_id, sources in by_id.items():
        assert len(sources) == 1, (emoji_id, sources)


def test_every_catalogue_id_is_a_telegram_custom_emoji_id():
    from autoanime.services import emoji_catalogue

    for glyph, (emoji_id, _source, _pack) in emoji_catalogue.CATALOGUE.items():
        assert emoji_id.isdigit() and len(emoji_id) >= 15, glyph


def test_seeding_the_catalogue_activates_the_mappings():
    async def run():
        await db_module.db.init()
        seeded = await emoji_service.seed_catalogue(persist=False)
        assert seeded == len(emoji_service.catalogue_mapping())
        assert emoji_service.emoji_id_for("🔥")
        # a seeded glyph is wrapped
        assert "<tg-emoji" in emoji_service.apply("🔥")
        emoji_service.set_mapping({})

    asyncio.run(run())


def test_seeding_does_not_clobber_an_explicit_mapping():
    async def run():
        await db_module.db.init()
        from autoanime.services import emoji_catalogue

        glyph = "🔥"
        catalogue_id = emoji_catalogue.CATALOGUE[glyph][0]
        explicit_id = "1234567890123456789"

        emoji_service.set_mapping({glyph: explicit_id})
        seeded = await emoji_service.seed_catalogue(persist=False)
        assert seeded == len(emoji_catalogue.CATALOGUE)
        # the explicit override survives the seed
        assert emoji_service.emoji_id_for(glyph) == explicit_id

        # overwrite=True swaps it for the catalogue value
        await emoji_service.seed_catalogue(persist=False, overwrite=True)
        assert emoji_service.emoji_id_for(glyph) == catalogue_id
        emoji_service.set_mapping({})

    asyncio.run(run())


def test_database_rows_win_over_the_environment(monkeypatch):
    async def run():
        monkeypatch.setattr(config, "PREMIUM_EMOJI", "🔥=111")
        await db_module.db.init()
        await db_module.db.set_premium_emoji("🔥", "222")
        mapping = await emoji_service.load_from_db()
        assert mapping["🔥"] == "222"
        assert emoji_service.emoji_id_for("🔥") == "222"
        await db_module.db.delete_premium_emoji("🔥")
        monkeypatch.setattr(config, "PREMIUM_EMOJI", "")
        await emoji_service.refresh()

    asyncio.run(run())


def test_environment_map_is_active_without_a_database_row(monkeypatch):
    async def run():
        monkeypatch.setattr(config, "PREMIUM_EMOJI", "🔥=111")
        await db_module.db.init()
        mapping = await emoji_service.load_from_db()
        assert mapping["🔥"] == "111"
        monkeypatch.setattr(config, "PREMIUM_EMOJI", "")
        await emoji_service.refresh()

    asyncio.run(run())




def test_catalogue_module_has_no_telegram_dependency():
    from autoanime.services import emoji_catalogue

    source = open(emoji_catalogue.__file__, encoding="utf-8").read()
    for banned in ("import pyrogram", "import wzgram", "import richgram",
                   "import config", "from pyrogram", "from wzgram"):
        assert banned not in source, banned


# ---------------------------------------------------------------------------
# site counting
# ---------------------------------------------------------------------------
def test_search_header_shows_a_zero_site_count():
    from autoanime.ui import cards

    html = cards.search_header("naruto", 3, 5, sites=0)
    assert "Anime sites" in html
    assert ">0<" in html


def test_anime_sources_card_shows_a_zero_total():
    from autoanime.ui import cards

    html = cards.anime_sources_card([], set(), page=1, total=0)
    assert "Sites" in html
    assert ">0<" in html


def test_anime_sources_card_falls_back_to_the_row_count():
    from autoanime.ui import cards

    rows = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]
    html = cards.anime_sources_card(rows, {"a"}, page=1)
    assert ">2<" in html
    assert ">1<" in html


def test_searchable_site_count_follows_the_adult_switch():
    from autoanime.services import anime_search

    total = anime_search.arena_site_count()
    searchable = anime_search.searchable_site_count()
    assert 0 < searchable <= total


def test_effective_site_count_is_zero_when_every_site_is_off():
    from autoanime.services import anime_search

    async def run():
        await db_module.db.init()
        await anime_search.set_user_site_selection(config.OWNER_ID, "none")
        assert await anime_search.effective_site_count(config.OWNER_ID) == 0
        await anime_search.set_user_site_selection(config.OWNER_ID, "all")
        assert await anime_search.effective_site_count(config.OWNER_ID) > 0

    asyncio.run(run())


# ---------------------------------------------------------------------------
# rich send / edit fallbacks
# ---------------------------------------------------------------------------
def test_send_card_retries_without_the_custom_emoji(monkeypatch):
    from autoanime.ui import send as send_module

    emoji_service.set_mapping({"🔥": "111"})
    attempts: list[str] = []

    async def fake_rich_send(client, chat_id, html, **kwargs):
        attempts.append(html)
        if "<tg-emoji" in html:
            raise RuntimeError("EMOJI_INVALID")
        return "sent"

    monkeypatch.setattr(send_module, "rich_send", fake_rich_send)

    async def run():
        result = await send_module.send_card(object(), 42, "<b>🔥 hi</b>")
        assert result == "sent"

    asyncio.run(run())
    assert len(attempts) == 2
    assert '<tg-emoji emoji-id="111">' in attempts[0]
    assert "<tg-emoji" not in attempts[1]
    assert "🔥" in attempts[1]
    emoji_service.set_mapping({})


def test_send_card_falls_back_to_a_warning(monkeypatch):
    from autoanime.ui import send as send_module

    emoji_service.set_mapping({"🔥": "111"})
    attempts: list[str] = []
    warned: list[tuple[int, str]] = []

    async def fake_rich_send(client, chat_id, html, **kwargs):
        attempts.append(html)
        raise RuntimeError("nope")

    async def fake_send_message(chat_id, text, **kwargs):
        warned.append((chat_id, text))
        return "warned"

    monkeypatch.setattr(send_module, "rich_send", fake_rich_send)
    client = type("Client", (), {})()
    client.send_message = fake_send_message

    async def run():
        assert await send_module.send_card(client, 42, "<b>🔥 hi</b>") == "warned"

    asyncio.run(run())
    assert len(attempts) == 2  # the wrapped try + the classic retry
    assert warned == [(42, "⚠️ Could not render this card.")]
    emoji_service.set_mapping({})


def test_send_card_never_raises(monkeypatch):
    from autoanime.ui import send as send_module

    async def boom(*args, **kwargs):
        raise RuntimeError("nope")

    monkeypatch.setattr(send_module, "rich_send", boom)
    client = type("Client", (), {})()
    client.send_message = boom

    async def run():
        assert await send_module.send_card(client, 42, "<b>hi</b>") is None

    asyncio.run(run())


def test_edit_card_retries_without_the_custom_emoji(monkeypatch):
    from autoanime.ui import send as send_module

    emoji_service.set_mapping({"🔥": "111"})
    edits: list[str] = []

    async def fake_rich_edit(client, chat_id=None, message_id=None,
                             html_text=None, reply_markup=None):
        edits.append(html_text)
        if "<tg-emoji" in html_text:
            raise RuntimeError("EMOJI_INVALID")

    monkeypatch.setattr(send_module, "rich_edit", fake_rich_edit)

    async def run():
        await send_module.edit_card(object(), 42, 7, "🔥 hi")

    asyncio.run(run())
    assert len(edits) == 2
    assert '<tg-emoji emoji-id="111">' in edits[0]
    assert "<tg-emoji" not in edits[1] and "🔥" in edits[1]
    emoji_service.set_mapping({})


# ---------------------------------------------------------------------------
# the client-level emoji patch
# ---------------------------------------------------------------------------
def test_client_patch_transforms_every_text_parameter():
    from autoanime.ui.patch import PATCHED, _transform

    emoji_service.set_mapping({"🔥": "111"})

    # keyword argument
    args, kwargs = _transform("send_message", (object(), 42), {"text": "🔥 hi"})
    assert kwargs["text"] == '<tg-emoji emoji-id="111">🔥</tg-emoji> hi'
    # positional argument (admin.py sends positionally)
    args, kwargs = _transform("send_message", (object(), 42, "🔥 hi"), {})
    assert args[2] == '<tg-emoji emoji-id="111">🔥</tg-emoji> hi'
    # captions on media sends
    _args, kwargs = _transform("send_document", (object(), 42), {"caption": "🔥"})
    assert kwargs["caption"] == '<tg-emoji emoji-id="111">🔥</tg-emoji>'
    # empty values are left untouched
    _args, kwargs = _transform("send_message", (object(), 42), {"text": ""})
    assert kwargs["text"] == ""
    emoji_service.set_mapping({})


def test_client_patch_is_idempotent_with_send_card():
    from autoanime.ui.patch import _transform

    emoji_service.set_mapping({"🔥": "111"})
    wrapped = emoji_service.apply("🔥")
    _args, kwargs = _transform("send_message", (object(), 42),
                               {"text": wrapped})
    assert kwargs["text"] == wrapped  # no second wrapper
    emoji_service.set_mapping({})


def test_client_patch_covers_the_channel_upload_methods():
    from autoanime.ui.patch import PATCHED

    # the channel-upload paths must be covered
    for name in ("send_message", "send_photo", "send_video",
                 "send_document", "edit_message_text"):
        assert name in PATCHED, name


# ---------------------------------------------------------------------------
# button icons: one emoji per button, not two
# ---------------------------------------------------------------------------
def test_button_icon_replaces_the_leading_emoji():
    from autoanime.ui.keys import btn

    emoji_service.set_mapping({"🔍": "111"})
    button = btn("🔍 Search Anime", "hint:anime", raw=True)
    assert getattr(button, "icon_custom_emoji_id", None) == "111"
    # the icon replaces the emoji — the label must not repeat it
    assert button.text == "Search Anime"
    emoji_service.set_mapping({})


def test_button_keeps_its_label_when_the_emoji_is_not_leading():
    from autoanime.ui.keys import btn

    emoji_service.set_mapping({"🔍": "111"})
    button = btn("Search 🔍 Anime", "hint:anime", raw=True)
    assert getattr(button, "icon_custom_emoji_id", None) is None
    assert button.text == "Search 🔍 Anime"
    emoji_service.set_mapping({})


def test_button_that_is_only_an_emoji_keeps_its_label():
    from autoanime.ui.keys import btn

    emoji_service.set_mapping({"🏠": "111"})
    button = btn("🏠", "home", raw=True)
    assert getattr(button, "icon_custom_emoji_id", None) is None
    assert button.text == "🏠"  # an empty label is invalid — keep the emoji
    emoji_service.set_mapping({})


def test_home_buttons_never_show_two_emojis():
    """Regression: every home button had an icon *and* the emoji in its label."""
    from autoanime.services.emoji import iter_clusters
    from autoanime.ui.cards import home_buttons

    emoji_service.set_mapping(emoji_service.catalogue_mapping())
    markup = home_buttons()
    for r in markup.inline_keyboard:
        for b in r:
            if getattr(b, "icon_custom_emoji_id", None):
                leading = next((c for s, _e, c in iter_clusters(b.text) if s == 0), None)
                assert leading is None, (b.text, b.icon_custom_emoji_id)
            assert b.text.strip(), "button labels must not be empty"
    emoji_service.set_mapping({})


def test_plain_markup_strips_button_icons():
    from wzgram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from autoanime.ui.send import _plain_markup

    markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("Search", callback_data="s",
                              icon_custom_emoji_id="111", style=1)],
        [InlineKeyboardButton("Channel", url="https://t.me/x")],
    ])
    plain = _plain_markup(markup)
    rows = plain.inline_keyboard
    assert getattr(rows[0][0], "icon_custom_emoji_id", None) is None
    assert rows[0][0].text == "Search"
    assert rows[0][0].callback_data == "s"
    assert getattr(rows[0][0], "style", None) == 1
    assert rows[1][0].url == "https://t.me/x"
    # a markup without icons is passed through unchanged
    clean = InlineKeyboardMarkup([[InlineKeyboardButton("A", callback_data="a")]])
    assert _plain_markup(clean) is clean
    assert _plain_markup(None) is None


def test_send_card_retry_strips_icons_from_the_markup(monkeypatch):
    from wzgram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from autoanime.ui import send as send_module

    emoji_service.set_mapping({"🔥": "111"})
    markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("Search", callback_data="s", icon_custom_emoji_id="111")],
    ])
    attempts: list[tuple[str, object]] = []

    async def fake_rich_send(client, chat_id, html, reply_markup=None, **kw):
        attempts.append((html, reply_markup))
        if "<tg-emoji" in html or any(
                getattr(b, "icon_custom_emoji_id", None)
                for r in getattr(reply_markup, "inline_keyboard", []) for b in r):
            raise RuntimeError("PREMIUM_ACCOUNT_REQUIRED")
        return "sent"

    monkeypatch.setattr(send_module, "rich_send", fake_rich_send)

    async def run():
        return await send_module.send_card(object(), 42, "🔥 hi", markup)

    asyncio.run(run())
    assert len(attempts) == 2
    # the retry has neither the wrapper nor the button icon
    assert "<tg-emoji" not in attempts[1][0] and "🔥" in attempts[1][0]
    retry_buttons = [b for r in attempts[1][1].inline_keyboard for b in r]
    assert all(getattr(b, "icon_custom_emoji_id", None) is None for b in retry_buttons)
    assert retry_buttons[0].text == "Search" and retry_buttons[0].callback_data == "s"
    emoji_service.set_mapping({})


def test_client_patch_installs_exactly_once(monkeypatch):
    from wzgram import Client
    from autoanime.ui import patch as emoji_patch

    monkeypatch.setattr(emoji_patch, "_INSTALLED", False)
    assert emoji_patch.install() is True
    for name in emoji_patch.PATCHED:
        method = getattr(Client, name, None)
        assert method is not None and getattr(method, "_premium_wrapped", False), name
    # a second install must not re-wrap the (already wrapped) methods
    originals = {n: getattr(Client, n) for n in emoji_patch.PATCHED}
    assert emoji_patch.install() is True
    for n, original in originals.items():
        assert getattr(Client, n) is original


def test_encoder_forces_even_height_for_chroma_subsampling():
    from autoanime.services.encoder import QUALITY_PROFILES, build_ffmpeg_cmd

    for name, profile in QUALITY_PROFILES.items():
        cmd = build_ffmpeg_cmd("in.mkv", "out.mkv", profile)
        vf = cmd[cmd.index("-vf") + 1]
        assert "trunc(min(ih," in vf, (name, vf)
        assert vf.endswith(")*2'"), (name, vf)  # height is rounded to even
        assert "-2" in vf  # width is already even


def test_encoder_odd_height_reaches_even_dimensions():
    """Regression: libx265 refuses a height like 1079 (chroma subsampling)."""
    from autoanime.services.encoder import QUALITY_PROFILES, build_ffmpeg_cmd
    import re

    profile = next(p for p in QUALITY_PROFILES.values()
                   if p.vcodec == "libx265")
    cmd = build_ffmpeg_cmd("in.mkv", "out.mkv", profile)
    vf = cmd[cmd.index("-vf") + 1]
    match = re.search(r"trunc\(min\(ih,(\d+)\)/2\)\*2", vf)
    assert match, vf
    cap = int(match.group(1))

    # evaluate the expression for every plausible input height: the result
    # must always be even (yuv420p) and never upscale past the cap
    for ih in range(cap - 40, cap + 40):
        out = int(min(ih, cap) // 2) * 2
        assert out % 2 == 0
        assert out <= cap





# ---------------------------------------------------------------------------
# encoding policy
# ---------------------------------------------------------------------------
def test_encoding_is_owner_only_by_default():
    async def run():
        await db_module.db.init()
        await encoding_policy.set_mode(encoding_policy.MODE_OWNER)
        owner_job = Job(kind="episode", user_id=config.OWNER_ID, chat_id=1, title="x")
        other_job = Job(kind="episode", user_id=config.OWNER_ID + 12345, chat_id=1, title="x")
        assert await encoding_policy.should_encode(owner_job) is True
        assert await encoding_policy.should_encode(other_job) is False

    asyncio.run(run())


def test_encoding_mode_all_and_off():
    async def run():
        await db_module.db.init()
        job = Job(kind="episode", user_id=config.OWNER_ID + 999, chat_id=1, title="x")
        await encoding_policy.set_mode(encoding_policy.MODE_ALL)
        assert await encoding_policy.should_encode(job) is True
        await encoding_policy.set_mode(encoding_policy.MODE_OFF)
        assert await encoding_policy.should_encode(job) is False
        await encoding_policy.set_mode(encoding_policy.MODE_OWNER)

    asyncio.run(run())


def test_owner_can_request_encoding_for_one_job():
    async def run():
        await db_module.db.init()
        await encoding_policy.set_mode(encoding_policy.MODE_OWNER)
        job = Job(kind="episode", user_id=config.OWNER_ID + 999, chat_id=1, title="x")
        assert await encoding_policy.should_encode(job) is False
        job.encode = True
        assert await encoding_policy.should_encode(job) is True

    asyncio.run(run())


def test_cycle_mode_wraps_around():
    async def run():
        await db_module.db.init()
        seen = set()
        for _ in range(len(encoding_policy.MODES)):
            seen.add(await encoding_policy.cycle_mode())
        assert seen == set(encoding_policy.MODES)
        await encoding_policy.set_mode(encoding_policy.MODE_OWNER)

    asyncio.run(run())


# ---------------------------------------------------------------------------
# owner panel
# ---------------------------------------------------------------------------
def test_owner_panel_is_owner_only():
    from autoanime.handlers import owner

    assert owner.is_owner(config.OWNER_ID) is True
    assert owner.is_owner(config.OWNER_ID + 1) is False
    assert owner.is_owner(0) is False


def test_owner_commands_are_registered():
    from autoanime.handlers import _command_map

    cmds = _command_map()
    for name in ("owner", "encmode", "vendors"):
        assert name in cmds


def test_owner_callback_is_registered():
    from autoanime.handlers import callbacks

    assert hasattr(callbacks, "callback_router")
    assert "own" in open(callbacks.__file__, encoding="utf-8").read()


# ---------------------------------------------------------------------------
# keep-alive server
# ---------------------------------------------------------------------------
def test_keepalive_endpoints(monkeypatch):
    from autoanime.services import keepalive

    monkeypatch.setenv("DIAGNOSTICS_TOKEN", "tok123")
    server = keepalive.start_server(host="127.0.0.1", port=0)
    port = server.server_address[1]
    try:
        keepalive.set_ready(True)
        keepalive.beat({"db": True})

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/live", timeout=10) as r:
            assert r.status == 200
            live = json.loads(r.read())
        assert live["status"] == "live"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=10) as r:
            assert r.status == 200
            health = json.loads(r.read())
        assert health["ok"] is True
        assert health["status"] == "ok"
        # diagnostics auth (A5): anonymous /health is the redacted summary
        assert "app" not in health and "components" not in health
        # the full snapshot needs the diagnostics token
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/health",
            headers={"Authorization": "Bearer tok123"})
        with urllib.request.urlopen(req, timeout=10) as r:
            full = json.loads(r.read())
        assert "app" in full and "components" in full

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=10) as r:
            assert r.status == 200

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
            assert r.status == 200
            assert b"running" in r.read()

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/selftest?format=json", timeout=10) as r:
            payload = json.loads(r.read())
        assert "ok" in payload
    finally:
        keepalive.stop_server(server)


def test_keepalive_readiness_fails_when_not_ready():
    from autoanime.services import keepalive

    server = keepalive.start_server(host="127.0.0.1", port=0)
    port = server.server_address[1]
    try:
        snapshot = keepalive.health_snapshot()
        assert snapshot["http_status"] == 503
        assert snapshot["status"] == "starting"
    finally:
        keepalive.stop_server(server)


# ---------------------------------------------------------------------------
# crash-safe job queue
# ---------------------------------------------------------------------------
def test_queued_jobs_survive_a_restart():
    async def run():
        await db_module.db.init()
        job = Job(
            kind="episode", user_id=42, chat_id=42, title="Solo Leveling",
            season="1", episode="9", url="https://example.invalid/ep",
            source="hianime", qualities=["720p"], synopsis="syn",
            genres=["action"], announce=True,
        )
        await manager.enqueue(job)
        rows = await db_module.db.list_queued_jobs("queued")
        assert any(r["id"] == job.id for r in rows)

        # simulate a crash: the job was in flight when the process died
        await db_module.db.mark_job_status(job.id, "running")
        stale = await db_module.db.reset_stale_jobs()
        assert stale == 1

        # recovery runs at startup on a FRESH manager (the crashed
        # process's in-memory queue is gone); a fresh manager can never
        # double-claim the row (atomic queued -> running claim)
        from autoanime.services.jobs import JobManager
        fresh = JobManager()
        fresh._persist = True
        recovered = await fresh.recover()
        assert recovered == 1
        # re-recovery in the same process must not duplicate the job
        assert await fresh.recover() == 0

        await db_module.db.drop_queued_job(job.id)
        # drain the queue so the next test starts clean
        while not manager.queue.empty():
            manager.queue.get_nowait()
            manager.queue.task_done()

    asyncio.run(run())


def test_job_payload_survives_a_json_round_trip():
    async def run():
        await db_module.db.init()
        job = Job(kind="episode", user_id=7, chat_id=7, title="A", episode="3",
                  qualities=["720p"], genres=["x"], extra={"source": "hianime"})
        await manager.enqueue(job)
        rows = await db_module.db.list_queued_jobs("queued")
        payload = next(r for r in rows if r["id"] == job.id)["payload"]
        data = json.loads(payload)
        assert data["title"] == "A"
        assert data["episode"] == "3"
        assert data["qualities"] == ["720p"]
        await db_module.db.drop_queued_job(job.id)
        while not manager.queue.empty():
            manager.queue.get_nowait()
            manager.queue.task_done()

    asyncio.run(run())


# ---------------------------------------------------------------------------
# service log
# ---------------------------------------------------------------------------
def test_service_log_channel_falls_back_to_log_channel():
    from autoanime.services import service_log

    original = config.SERVICE_LOG_CHANNEL
    try:
        config.SERVICE_LOG_CHANNEL = 0
        config.LOG_CHANNEL = -100123
        assert service_log.service_log_channel() == -100123
        config.SERVICE_LOG_CHANNEL = -100999
        assert service_log.service_log_channel() == -100999
    finally:
        config.SERVICE_LOG_CHANNEL = original


# ---------------------------------------------------------------------------
# TG-thinking search UX
# ---------------------------------------------------------------------------
def test_thinking_card_uses_the_official_tg_thinking_block():
    from autoanime.ui.thinking import thinking_card

    frame0 = thinking_card("Searching anime", "solo leveling", 0)
    frame3 = thinking_card("Searching anime", "solo leveling", 3, elapsed=4.2)
    # the official Bot API 10.x animated indicator
    assert "<tg-thinking></tg-thinking>" in frame0
    assert "⚙ Processing" in frame0
    assert "solo leveling" in frame0
    assert "4s" in frame3          # live elapsed timer
    assert frame0 != frame3        # the card visibly changes


def test_run_thinking_drives_the_panel_then_returns_the_result(monkeypatch):
    import autoanime.ui.thinking as thinking_mod
    from autoanime.ui.thinking import run_thinking

    sent: list[str] = []
    finished: list[str] = []

    class FakePanel:
        def __init__(self, html):
            sent.append(html)

        async def start(self):
            pass

        async def update(self, html, force=False):
            sent.append(html)

        async def finish(self, html, reply_markup=None):
            finished.append(html)

    class FakeLivePanel:
        def __init__(self, client, chat_id, html, min_interval=3.0, **kw):
            self.panel = FakePanel(html)

        async def start(self):
            await self.panel.start()

        async def update(self, html, force=False):
            await self.panel.update(html, force=force)

        async def finish(self, html, reply_markup=None):
            await self.panel.finish(html)

    monkeypatch.setattr(thinking_mod, "LivePanel", FakeLivePanel)
    import autoanime.services.errorlog as errorlog_mod

    async def fake_report(*a, **k):
        return None

    monkeypatch.setattr(errorlog_mod, "report_error", fake_report)

    async def search():
        await asyncio.sleep(0.12)
        return ["hit"]

    async def run():
        return await run_thinking(object(), 42, "Searching anime", "q",
                                  search(), min_interval=0.05)

    panel, result = asyncio.run(run())
    assert result == ["hit"]
    assert len(sent) >= 2           # initial frame + at least one update
    assert sent[0] != sent[-1]      # the card animated


def test_run_thinking_replaces_a_frozen_card_on_failure(monkeypatch):
    import autoanime.ui.thinking as thinking_mod
    from autoanime.ui.thinking import run_thinking

    finished: list[str] = []

    class FakePanel:
        def __init__(self, html):
            pass

        async def start(self):
            pass

        async def update(self, html, force=False):
            pass

        async def finish(self, html, reply_markup=None):
            finished.append(html)

    class FakeLivePanel:
        def __init__(self, client, chat_id, html, min_interval=3.0, **kw):
            self.panel = FakePanel(html)

        async def start(self):
            await self.panel.start()

        async def update(self, html, force=False):
            await self.panel.update(html, force=force)

        async def finish(self, html, reply_markup=None):
            await self.panel.finish(html)

    monkeypatch.setattr(thinking_mod, "LivePanel", FakeLivePanel)

    import autoanime.services.errorlog as errorlog_mod

    async def fake_report(*a, **k):
        return None

    monkeypatch.setattr(errorlog_mod, "report_error", fake_report)

    async def boom():
        raise RuntimeError("site exploded")

    async def run():
        try:
            await run_thinking(object(), 42, "Searching", "q", boom())
        except RuntimeError:
            return True
        return False

    assert asyncio.run(run()) is True
    assert finished and "Failed" in finished[0]


def test_top_results_wear_medals():
    from autoanime.ui.templates import search_result_buttons

    results = [{"title": f"Title {i}"} for i in range(12)]
    markup = search_result_buttons("tok", results, page=1)
    flat = [b for r in markup.inline_keyboard for b in r]
    assert flat[0].text.startswith("🥇")
    assert flat[1].text.startswith("🥈")
    assert flat[2].text.startswith("🥉")
    assert flat[3].text.startswith("4.")


def test_medals_use_registered_custom_emoji_icons():
    from autoanime.ui.templates import search_result_buttons

    emoji_service.set_mapping(emoji_service.catalogue_mapping())
    results = [{"title": f"Title {i}"} for i in range(4)]
    markup = search_result_buttons("tok", results, page=1)
    flat = [b for r in markup.inline_keyboard for b in r]
    assert getattr(flat[0], "icon_custom_emoji_id", None)
    assert flat[0].text == "Title 0"       # icon replaced the medal glyph
    emoji_service.set_mapping({})


# ---------------------------------------------------------------------------
# poster style previews
# ---------------------------------------------------------------------------
def _fake_rendered(w=800, h=1200):
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), (120, 40, 160)).save(buf, "PNG")
    return type("R", (), {"jpg": buf.getvalue(), "png": buf.getvalue(),
                          "size": (w, h)})()


def test_preview_jpg_downscales_the_poster():
    from autoanime.handlers.posters import _preview_jpg

    import io
    from PIL import Image

    jpg = _preview_jpg(_fake_rendered())
    img = Image.open(io.BytesIO(jpg))
    assert img.height <= 640
    assert img.width == int(800 * img.height / 1200) or img.height == 640


def test_preview_album_chunks_at_ten_and_falls_back(monkeypatch):
    from autoanime.handlers.posters import _send_preview_album

    calls: list[int] = []
    singles = {"n": 0}

    class FakeClient:
        async def send_media_group(self, chat_id, group):
            calls.append(len(group))
            if len(calls) == 1:
                raise RuntimeError("album rejected")   # force the fallback

        async def send_photo(self, chat_id, photo, caption=None, **kw):
            singles["n"] += 1

    previews = [{"sid": i, "label": f"S{i}", "jpg": b"x"} for i in range(14)]
    asyncio.run(_send_preview_album(FakeClient(), 1, previews))
    assert calls == [10, 4]        # 14 previews -> 10 + 4
    assert singles["n"] == 10      # first album fell back to singles


# ---------------------------------------------------------------------------
# owner DM error reports
# ---------------------------------------------------------------------------
def test_errorlog_formats_exceptions_with_a_trace(monkeypatch, tmp_path):
    import autoanime.services.errorlog as el

    monkeypatch.setattr(config, "OWNER_ID", 999)
    monkeypatch.setattr(config, "OWNER_ERROR_REPORTS", True)
    sent: list[str] = []

    class FakeClient:
        async def send_message(self, chat_id, text, **kw):
            sent.append((chat_id, text))
            raise RuntimeError("primary path down")   # force the classic path

    async def fake_rich_send(client, chat_id, html, **kw):
        sent.append((chat_id, html))
        raise RuntimeError("rich refused")

    import autoanime.ui.send as send_mod
    monkeypatch.setattr(send_mod, "rich_send", fake_rich_send)

    class FakeManager:
        client = FakeClient()

    import autoanime.services.jobs as jobs_mod
    monkeypatch.setattr(jobs_mod, "manager", FakeManager, raising=False)

    async def run():
        await el.report_error("Job failed", RuntimeError("boom: CDN 403"),
                              context={"Job": "Bleach — manga E679"},
                              chat_id=42)

    asyncio.run(run())
    assert sent and sent[0][0] == 999
    card = sent[0][1]
    assert "Job failed" in card and "boom: CDN 403" in card
    assert "Bleach" in card
    assert "Traceback" in card            # collapsible trace attached


def test_errorlog_skips_the_owners_own_chat_and_honours_the_switch(monkeypatch):
    import autoanime.services.errorlog as el

    monkeypatch.setattr(config, "OWNER_ID", 999)
    monkeypatch.setattr(config, "OWNER_ERROR_REPORTS", True)
    calls: list[int] = []

    class FakeManager:
        client = None

    import autoanime.services.jobs as jobs_mod
    monkeypatch.setattr(jobs_mod, "manager", FakeManager, raising=False)

    async def fake_rich_send(client, chat_id, html, **kw):
        calls.append(chat_id)
        return "ok"

    import autoanime.ui.send as send_mod
    monkeypatch.setattr(send_mod, "rich_send", fake_rich_send)

    async def run():
        await el.report_error("X", "boom", chat_id=999)   # owner's own chat
        await el.report_error("X", "boom", chat_id=42)
        monkeypatch.setattr(config, "OWNER_ERROR_REPORTS", False)
        await el.report_error("X", "boom2", chat_id=42)

    asyncio.run(run())
    # reports always land in the owner's DM (999); the failure *inside*
    # the owner's own chat is skipped to avoid a duplicate card
    assert calls == [999]
    monkeypatch.setattr(config, "OWNER_ERROR_REPORTS", True)


def test_errorlog_collapses_duplicates_and_caps_the_rate(monkeypatch):
    import autoanime.services.errorlog as el

    el._recent.clear()          # other tests may have filled the window
    el._window.clear()
    monkeypatch.setattr(config, "OWNER_ID", 999)
    monkeypatch.setattr(config, "OWNER_ERROR_REPORTS", True)
    calls: list[int] = []

    class FakeManager:
        client = None

    import autoanime.services.jobs as jobs_mod
    monkeypatch.setattr(jobs_mod, "manager", FakeManager, raising=False)

    async def fake_rich_send(client, chat_id, html, **kw):
        calls.append(chat_id)
        return "ok"

    import autoanime.ui.send as send_mod
    monkeypatch.setattr(send_mod, "rich_send", fake_rich_send)

    async def run():
        for _ in range(5):
            await el.report_error("Loop", "same error", chat_id=42)   # deduped
        for i in range(el.RATE_LIMIT + 5):
            await el.report_error("Flood", f"unique {i}", chat_id=42)  # capped

    asyncio.run(run())
    # 1 deduped loop error + (RATE_LIMIT - 1) flood errors: the window cap
    # counts every send in the last 60 s, so the total is RATE_LIMIT
    assert len(calls) == el.RATE_LIMIT


def test_manga_build_reports_every_stage(tmp_path, monkeypatch):
    """build_chapter must report pages → build → done, not freeze at 100%."""
    from autoanime.services import manga as manga_service

    async def fake_fetch(src, chapter, series):
        return [f"https://s/p{i}.jpg" for i in range(3)]

    async def fake_download(client, url, sem, referer):
        import io
        buf = io.BytesIO()
        from PIL import Image
        Image.new("RGB", (40, 60), (10, 20, 30)).save(buf, "JPEG")
        return buf.getvalue()

    monkeypatch.setattr(manga_service, "fetch_pages", fake_fetch)
    monkeypatch.setattr(manga_service, "_download_image", fake_download)

    events: list[tuple[float, str]] = []

    async def run():
        return await manga_service.build_chapter(
            "demonicscans", {"title": "Ch 679"}, {"title": "Bleach", "url": "https://s/"},
            tmp_path, fmt="pdf",
            progress_cb=lambda p, stage=None: events.append((p, stage or "")),
        )

    res = asyncio.run(run())
    assert res["ok"] is True and res["pages"] == 3
    stages = [s for _p, s in events]
    assert "Downloading pages" in stages
    assert "Building PDF" in stages
    assert stages[-1] == "Building PDF"      # progress continues past pages


def test_manga_build_reports_a_clean_error_without_pages(tmp_path, monkeypatch):
    from autoanime.services import manga as manga_service

    async def fake_fetch(src, chapter, series):
        return []

    monkeypatch.setattr(manga_service, "fetch_pages", fake_fetch)

    async def run():
        return await manga_service.build_chapter(
            "src", {"title": "Ch"}, {"title": "S"}, tmp_path, fmt="pdf")

    res = asyncio.run(run())
    assert res["ok"] is False and "No page images" in res["error"]
