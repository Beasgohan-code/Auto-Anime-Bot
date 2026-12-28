#!/usr/bin/env python3
"""
Auto-Anime-Bot — entry point

Rich Telegram UI (wzgram + richgram), anime + manhua scrapers, 5-quality
FFmpeg encoding, live progress, posters, and an automatic new-episode tracker.

Run:   python bot.py
Check: python scripts/selfcheck.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from datetime import datetime, timezone

import config

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logging.getLogger("pyrogram").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("autoanime")


def _setup_log_file() -> None:
    """Rotating log file for /getlog (AutoAnimeBot names it AutoAnimeBot.log)."""
    try:
        from logging.handlers import RotatingFileHandler
        from pathlib import Path
        path = Path(config.LOG_FILE) if config.LOG_FILE else Path(config.DATA_DIR) / "AutoAnimeBot.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=8 * 1024 * 1024, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s",
                                               "%Y-%m-%d %H:%M:%S"))
        handler.setLevel(getattr(logging, config.LOG_LEVEL, logging.INFO))
        logging.getLogger().addHandler(handler)
    except Exception as exc:  # noqa: BLE001
        log.warning("log file handler not started: %s", exc)


_setup_log_file()

STARTED_AT = datetime.now(timezone.utc)


def _start_health_server(port: int) -> None:
    """Start the keep-alive / health server."""
    from autoanime.services import keepalive
    server = keepalive.start_server(port=port)
    globals()["_HEALTH_SERVER"] = server


async def _heartbeat_loop() -> None:
    """Keep the keep-alive server's heartbeat fresh while the bot runs."""
    from autoanime.services.keepalive import beat
    ticks = 0
    while True:
        beat()
        ticks += 1
        if ticks % 15 == 0:      # every ~5 minutes
            try:
                from autoanime.services import anime_search
                await anime_search.save_health()
            except Exception as exc:  # noqa: BLE001
                log.warning("arena health save failed: %s", exc)
        await asyncio.sleep(20)


async def _notify_service_log(app, text: str, title: str = "Service log") -> None:
    """Post a start/stop notice to the configured log channel (never fatal)."""
    from autoanime.services.service_log import notify_service_log
    try:
        await notify_service_log(app, text, title=title)
    except Exception as exc:  # noqa: BLE001
        log.warning("service log failed: %s", exc)


async def amain() -> None:
    if config.TEST_MODE:
        # TEST_MODE=1: run the mock end-to-end test instead of polling Telegram
        import subprocess
        print("TEST_MODE=1 → running scripts/e2e_test.py with the mock Telegram client")
        raise SystemExit(subprocess.run(
            [sys.executable, str(config.BASE_DIR / "scripts" / "e2e_test.py")]
        ).returncode)

    missing = config.missing_required()
    if missing:
        print("=" * 64)
        print("  Auto-Anime-Bot cannot start — missing configuration:")
        for name in missing:
            print(f"   ✗ {name}")
        print("-" * 64)
        print("  Set them in .env (see .env.example):")
        print("    API_ID / API_HASH  → https://my.telegram.org")
        print("    BOT_TOKEN          → https://t.me/BotFather")
        print("    OWNER_ID           → your numeric Telegram user id")
        print("=" * 64)
        sys.exit(1)

    from wzgram import Client, enums, idle

    from autoanime import db as db_module
    from autoanime.handlers import register
    from autoanime.services.jobs import manager
    from autoanime.services.scheduler import scheduler
    from autoanime.services.tracker import tracker
    import dataset

    await db_module.db.init()

    try:
        missing_fonts = await asyncio.to_thread(dataset.ensure_fonts)
        if missing_fonts:
            log.warning("poster fonts missing (posters will fall back to DejaVu): %s", ", ".join(missing_fonts))
    except Exception as exc:  # noqa: BLE001
        log.warning("font check failed: %s", exc)

    if config.PORT:
        _start_health_server(config.PORT)

    app = Client(
        "autoanime",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        bot_token=config.BOT_TOKEN,
        in_memory=True,
        workers=16,
        parse_mode=enums.ParseMode.HTML,
    )
    register(app)
    manager.attach(app)
    tracker.attach(app)
    scheduler.attach(app)

    await app.start()
    me = await app.get_me()
    log.info("started as @%s — %s v%s", me.username, config.BOT_NAME, config.VERSION)
    log.info("qualities: %s | workers: %s | tracker: %s",
             ", ".join(config.QUALITIES), config.MAX_CONCURRENT_JOBS,
             "on" if config.TRACKER_ENABLED else "off")

    if config.FORCESUB_CHANNEL:
        try:
            await app.resolve_peer(config.FORCESUB_CHANNEL)
        except Exception as exc:  # noqa: BLE001
            log.warning("force-sub channel peer not resolved: %s", exc)

    recovered = await manager.recover()
    if recovered:
        log.info("restart recovery: %d job(s) restored", recovered)

    manager.start()
    tracker.start()
    scheduler.start()

    from autoanime.services import keepalive
    from autoanime.services import anime_search
    from autoanime.services import emoji as emoji_service
    from autoanime.services.vendors import vendor_counts
    # Premium emoji auto-enable: explicit DB rows / PREMIUM_EMOJI win, the
    # curated catalogue fills every glyph they do not cover.  With
    # PREMIUM_EMOJI_SEED=true the catalogue is also persisted so it
    # survives restarts on hosts without the bundled module.
    await emoji_service.load_from_db()
    seeded = await emoji_service.seed_catalogue(
        persist=bool(config.PREMIUM_EMOJI_SEED))
    log.info("premium emoji active: %d mapping(s) (catalogue %d)",
             len(emoji_service.current_map()), seeded)
    from autoanime.ui import patch as emoji_patch
    if emoji_patch.install():
        log.info("premium emoji: every outbound message goes through the mapping")
    restored = await anime_search.load_health()
    if restored:
        log.info("arena site health restored: %d site(s)", restored)
    keepalive.set_ready(True)
    keepalive.set_selftest({
        "sites_loaded": vendor_counts().get("manhua", 0),
        "anime_sites": vendor_counts().get("anime_site", 0),
        "engines_loaded": sum(vendor_counts().values()),
        "db_ready": True,
        "bot_username": getattr(me, "username", "") or "",
    })
    await _notify_service_log(app, "Service started — %s v%s" % (config.BOT_NAME, config.VERSION),
                              title="🟢 Service started")
    if recovered:
        await _notify_service_log(
            app, f"Recovered {recovered} queued job(s) after a restart.",
            title="♻️ Service restarted")

    heartbeat = asyncio.create_task(_heartbeat_loop())
    try:
        await idle()
    finally:
        heartbeat.cancel()
        keepalive.set_ready(False)
        await _notify_service_log(app, "Service stopped — %s v%s" % (config.BOT_NAME, config.VERSION),
                                  title="🔴 Service stopped")
        await scheduler.stop()
        await tracker.stop()
        await manager.stop()
        try:
            await app.stop()
        except Exception:  # noqa: BLE001
            pass
        server = globals().get("_HEALTH_SERVER")
        if server is not None:
            from autoanime.services import keepalive as _ka
            _ka.stop_server(server)


if __name__ == "__main__":
    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        pass
