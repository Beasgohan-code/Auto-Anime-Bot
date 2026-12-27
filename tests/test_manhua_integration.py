"""Tests for the Manhua-Bot integration pass.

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
    for name in ("owner", "setemoji", "delemoji", "encmode"):
        assert name in cmds


def test_owner_callback_is_registered():
    from autoanime.handlers import callbacks

    assert hasattr(callbacks, "callback_router")
    assert "own" in open(callbacks.__file__, encoding="utf-8").read()


# ---------------------------------------------------------------------------
# keep-alive server
# ---------------------------------------------------------------------------
def test_keepalive_endpoints():
    from autoanime.services import keepalive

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
        assert "app" in health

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

        recovered = await manager.recover()
        assert recovered == 1
        restored = manager.active.get(job.id) or None
        # the job is back on the queue
        assert manager.queue.qsize() >= 1
        assert restored is None or restored.id == job.id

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
