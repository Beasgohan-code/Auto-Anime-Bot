"""SQLite storage (no external database needed).

Tables: users, admins, settings, user_settings, files (button file store),
uploads (tracker de-duplication), tracks (followed anime titles),
favorites, mapped_channels, fsub_channels, fsub_requests, anime_channels,
user_channels (poster channels).
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    joined_at TEXT,
    last_seen TEXT,
    banned INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER, key TEXT, value TEXT, PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS files (
    ep_key TEXT, quality TEXT, chat_id INTEGER, message_id INTEGER,
    file_id TEXT, size INTEGER, created_at TEXT, PRIMARY KEY (ep_key, quality)
);
CREATE TABLE IF NOT EXISTS uploads (
    key TEXT PRIMARY KEY, title TEXT, season TEXT, episode TEXT,
    quality TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT UNIQUE,
    chat_id INTEGER, added_by INTEGER, created_at TEXT
);
CREATE TABLE IF NOT EXISTS favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
    provider TEXT, anime_id TEXT, title TEXT, created_at TEXT,
    UNIQUE(user_id, provider, anime_id)
);
CREATE TABLE IF NOT EXISTS mapped_channels (
    chat_id INTEGER PRIMARY KEY, title TEXT, username TEXT,
    invite_link TEXT, added_by INTEGER, created_at TEXT
);
CREATE TABLE IF NOT EXISTS mapped_anime (
    anime_key TEXT, chat_id INTEGER, created_at TEXT,
    PRIMARY KEY (anime_key, chat_id)
);
CREATE TABLE IF NOT EXISTS fsub_channels (
    chat_id INTEGER PRIMARY KEY, title TEXT, username TEXT,
    invite_link TEXT, mode TEXT DEFAULT 'off', added_at TEXT
);
CREATE TABLE IF NOT EXISTS fsub_requests (
    chat_id INTEGER, user_id INTEGER, requested_at TEXT,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS anime_channels (
    anime_key TEXT PRIMARY KEY, chat_id INTEGER, title TEXT,
    username TEXT, invite_link TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS user_channels (
    user_id INTEGER, chat_id INTEGER, title TEXT, username TEXT,
    invite_link TEXT, created_at TEXT, PRIMARY KEY (user_id, chat_id)
);
CREATE TABLE IF NOT EXISTS premium_emoji (
    glyph TEXT PRIMARY KEY,
    emoji_id TEXT NOT NULL,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS job_queue (
    id TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT,
    updated_at TEXT,
    attempts INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_job_queue_status ON job_queue(status, created_at);
CREATE INDEX IF NOT EXISTS idx_files_chat_id ON files(chat_id);
CREATE INDEX IF NOT EXISTS idx_user_settings_user ON user_settings(user_id);
CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id);
CREATE INDEX IF NOT EXISTS idx_mapped_anime_chat ON mapped_anime(chat_id);
"""

SCHEMA_VERSION = 1  # bumped with every backward-compatible schema migration


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._write_lock = threading.Lock()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------- internals
    _RETRY_DELAYS = (0.05, 0.15, 0.4)   # seconds; for transient SQLITE_BUSY

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        # WAL + synchronous=NORMAL is the recommended durable/fast pairing;
        # busy_timeout makes contention wait instead of failing instantly.
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _run(self, fn, *args):
        """Run one DB operation off the event loop.

        In-process access is serialized by ``_write_lock`` (the app is a
        single asyncio process) and transient ``database is locked`` /
        ``busy`` errors are retried with a short backoff before surfacing
        — cross-process contention is covered by ``busy_timeout``.
        """

        def work():
            attempt = 0
            while True:
                conn = self._connect()
                try:
                    with self._write_lock:
                        with conn:
                            return fn(conn, *args)
                except sqlite3.OperationalError as exc:
                    msg = str(exc).lower()
                    if ("locked" in msg or "busy" in msg) and attempt < len(self._RETRY_DELAYS):
                        time.sleep(self._RETRY_DELAYS[attempt])
                        attempt += 1
                        continue
                    raise
                finally:
                    conn.close()

        return asyncio.to_thread(work)

    # ---------------------------------------------------------------- setup
    async def init(self) -> None:
        def work(conn):
            conn.executescript(_SCHEMA)
            conn.execute(f"PRAGMA user_version = {int(SCHEMA_VERSION)}")
        await self._run(work)

    async def schema_version(self) -> int:
        def work(conn):
            return int(conn.execute("PRAGMA user_version").fetchone()[0])
        return await self._run(work)

    # ---------------------------------------------------------------- users
    async def add_user(self, user_id: int, username: str | None = None,
                       first_name: str | None = None) -> None:
        def work(conn):
            conn.execute(
                """INSERT INTO users (id, username, first_name, joined_at, last_seen)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       username = excluded.username,
                       first_name = excluded.first_name,
                       last_seen = excluded.last_seen""",
                (int(user_id), username, first_name, _now(), _now()),
            )
        await self._run(work)

    async def get_user(self, user_id: int) -> dict | None:
        def work(conn):
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
            return dict(row) if row else None
        return await self._run(work)

    async def count_users(self) -> int:
        def work(conn):
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        return await self._run(work)

    async def all_user_ids(self) -> list[int]:
        def work(conn):
            return [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
        return await self._run(work)

    async def set_banned(self, user_id: int, banned: bool = True) -> None:
        def work(conn):
            conn.execute("UPDATE users SET banned = ? WHERE id = ?",
                         (1 if banned else 0, int(user_id)))
            if not banned:
                pass
        await self._run(work)

    async def ensure_user_row(self, user_id: int) -> None:
        def work(conn):
            conn.execute("INSERT OR IGNORE INTO users (id, joined_at, last_seen) VALUES (?, ?, ?)",
                         (int(user_id), _now(), _now()))
        await self._run(work)

    async def is_banned(self, user_id: int) -> bool:
        def work(conn):
            row = conn.execute("SELECT banned FROM users WHERE id = ?", (int(user_id),)).fetchone()
            return bool(row and row[0])
        return await self._run(work)

    # --------------------------------------------------------------- admins
    async def add_admin(self, user_id: int) -> None:
        await self._run(lambda c, u: c.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (u,)), int(user_id))

    async def remove_admin(self, user_id: int) -> None:
        await self._run(lambda c, u: c.execute("DELETE FROM admins WHERE user_id = ?", (u,)), int(user_id))

    async def list_admins(self) -> list[int]:
        def work(conn):
            return [r[0] for r in conn.execute("SELECT user_id FROM admins").fetchall()]
        return await self._run(work)

    # ------------------------------------------------------------- settings
    async def get_setting(self, key: str, default: str | None = None) -> str | None:
        def work(conn):
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row[0] if row else default
        return await self._run(work)

    async def set_setting(self, key: str, value: str) -> None:
        def work(conn):
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
        await self._run(work)

    async def all_settings(self) -> dict:
        def work(conn):
            return {r[0]: r[1] for r in conn.execute("SELECT key, value FROM settings").fetchall()}
        return await self._run(work)

    async def get_user_setting(self, user_id: int, key: str, default: str | None = None) -> str | None:
        def work(conn):
            row = conn.execute(
                "SELECT value FROM user_settings WHERE user_id = ? AND key = ?",
                (int(user_id), key),
            ).fetchone()
            return row[0] if row else default
        return await self._run(work)

    async def set_user_setting(self, user_id: int, key: str, value: str) -> None:
        def work(conn):
            conn.execute(
                "INSERT INTO user_settings (user_id, key, value) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
                (int(user_id), key, str(value)),
            )
        await self._run(work)

    # ------------------------------------------------------- file store
    async def save_file(self, ep_key: str, quality: str, chat_id: int,
                        message_id: int, file_id: str | None, size: int) -> None:
        def work(conn):
            conn.execute(
                """INSERT INTO files (ep_key, quality, chat_id, message_id, file_id, size, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(ep_key, quality) DO UPDATE SET
                       chat_id = excluded.chat_id, message_id = excluded.message_id,
                       file_id = excluded.file_id, size = excluded.size,
                       created_at = excluded.created_at""",
                (ep_key, quality, int(chat_id), int(message_id), file_id, int(size), _now()),
            )
        await self._run(work)

    async def get_file(self, ep_key: str, quality: str) -> dict | None:
        def work(conn):
            row = conn.execute(
                "SELECT * FROM files WHERE ep_key = ? AND quality = ?", (ep_key, quality)
            ).fetchone()
            return dict(row) if row else None
        return await self._run(work)

    async def get_files(self, ep_key: str) -> list[dict]:
        def work(conn):
            rows = conn.execute("SELECT * FROM files WHERE ep_key = ?", (ep_key,)).fetchall()
            return [dict(r) for r in rows]
        return await self._run(work)


    # ----------------------------------------------------------- favorites
    async def add_favorite(self, user_id: int, provider: str, anime_id: str,
                           title: str) -> None:
        def work(conn):
            conn.execute(
                """INSERT INTO favorites (user_id, provider, anime_id, title, created_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, provider, anime_id) DO UPDATE SET title = excluded.title""",
                (int(user_id), provider, str(anime_id), title or "Unknown", _now()),
            )
        await self._run(work)

    async def remove_favorite(self, user_id: int, provider: str, anime_id: str) -> bool:
        def work(conn):
            cur = conn.execute(
                "DELETE FROM favorites WHERE user_id = ? AND provider = ? AND anime_id = ?",
                (int(user_id), provider, str(anime_id)),
            )
            return cur.rowcount > 0
        return await self._run(work)

    async def is_favorite(self, user_id: int, provider: str, anime_id: str) -> bool:
        def work(conn):
            row = conn.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND provider = ? AND anime_id = ?",
                (int(user_id), provider, str(anime_id)),
            ).fetchone()
            return row is not None
        return await self._run(work)

    async def list_favorites(self, user_id: int) -> list[dict]:
        def work(conn):
            rows = conn.execute(
                "SELECT id, provider, anime_id, title, created_at FROM favorites "
                "WHERE user_id = ? ORDER BY id DESC",
                (int(user_id),),
            ).fetchall()
            return [dict(r) for r in rows]
        return await self._run(work)

    # ------------------------------------------------------ mapped channels
    async def set_mapped_channel(self, anime_key: str, chat_id: int, *,
                                 title: str = "", username: str = "",
                                 invite_link: str = "", added_by: int = 0) -> None:
        key = " ".join(str(anime_key or "").lower().split())
        if not key:
            return

        def work(conn):
            conn.execute(
                """INSERT INTO mapped_channels (chat_id, title, username, invite_link, added_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(chat_id) DO UPDATE SET
                       title = COALESCE(NULLIF(excluded.title, ''), mapped_channels.title),
                       username = COALESCE(NULLIF(excluded.username, ''), mapped_channels.username),
                       invite_link = COALESCE(NULLIF(excluded.invite_link, ''), mapped_channels.invite_link)""",
                (int(chat_id), title or "", username or "", invite_link or "", int(added_by or 0), _now()),
            )
            conn.execute(
                """INSERT INTO mapped_anime (anime_key, chat_id, created_at) VALUES (?, ?, ?)
                   ON CONFLICT(anime_key, chat_id) DO UPDATE SET created_at = excluded.created_at""",
                (key, int(chat_id), _now()),
            )
        await self._run(work)

    async def remove_mapping(self, *, anime_key: str | None = None,
                             chat_id: int | None = None) -> int:
        def work(conn):
            n = 0
            if anime_key:
                key = " ".join(str(anime_key).lower().split())
                cur = conn.execute("DELETE FROM mapped_anime WHERE anime_key = ?", (key,))
                n += cur.rowcount
            if chat_id is not None:
                cur = conn.execute("DELETE FROM mapped_anime WHERE chat_id = ?", (int(chat_id),))
                n += cur.rowcount
                conn.execute("DELETE FROM mapped_channels WHERE chat_id = ?", (int(chat_id),))
            # drop channel rows that no longer map any anime
            conn.execute("DELETE FROM mapped_channels WHERE chat_id NOT IN (SELECT DISTINCT chat_id FROM mapped_anime)")
            return n
        return await self._run(work)

    async def list_mappings(self) -> list[dict]:
        def work(conn):
            rows = conn.execute(
                """SELECT m.anime_key, m.chat_id, c.title, c.username, c.invite_link, m.created_at
                   FROM mapped_anime m LEFT JOIN mapped_channels c ON c.chat_id = m.chat_id
                   ORDER BY m.anime_key"""
            ).fetchall()
            return [dict(r) for r in rows]
        return await self._run(work)

    async def get_mapped_channel(self, title: str) -> dict | None:
        """Find the mapped channel for an anime title.

        An entry matches when the stored key equals the title or is a long
        enough part of it (the same rule the reference implementation uses).
        """
        low = " ".join(str(title or "").lower().split())
        if not low:
            return None
        rows = await self.list_mappings()
        best = None
        for row in rows:
            key = row.get("anime_key") or ""
            if not key:
                continue
            if key == low or (len(key) > 3 and key in low) or (len(low) > 3 and low in key):
                if best is None or len(key) > len(best.get("anime_key") or ""):
                    best = row
        return best

    # -------------------------------------------------- force-sub channels
    async def add_fsub_channel(self, chat_id: int, *, title: str = "", username: str = "",
                               invite_link: str = "", mode: str = "off") -> None:
        def work(conn):
            conn.execute(
                """INSERT INTO fsub_channels (chat_id, title, username, invite_link, mode, added_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(chat_id) DO UPDATE SET
                       title = COALESCE(NULLIF(excluded.title, ''), fsub_channels.title),
                       username = COALESCE(NULLIF(excluded.username, ''), fsub_channels.username),
                       invite_link = COALESCE(NULLIF(excluded.invite_link, ''), fsub_channels.invite_link)""",
                (int(chat_id), title or "", username or "", invite_link or "",
                 "on" if str(mode).lower() == "on" else "off", _now()),
            )
        await self._run(work)

    async def remove_fsub_channel(self, chat_id: int) -> bool:
        def work(conn):
            cur = conn.execute("DELETE FROM fsub_channels WHERE chat_id = ?", (int(chat_id),))
            conn.execute("DELETE FROM fsub_requests WHERE chat_id = ?", (int(chat_id),))
            return cur.rowcount > 0
        return await self._run(work)

    async def list_fsub_channels(self) -> list[dict]:
        def work(conn):
            rows = conn.execute("SELECT * FROM fsub_channels ORDER BY added_at").fetchall()
            return [dict(r) for r in rows]
        return await self._run(work)

    async def get_fsub_channel(self, chat_id: int) -> dict | None:
        def work(conn):
            row = conn.execute("SELECT * FROM fsub_channels WHERE chat_id = ?", (int(chat_id),)).fetchone()
            return dict(row) if row else None
        return await self._run(work)

    async def set_fsub_mode(self, chat_id: int, mode: str) -> None:
        def work(conn):
            conn.execute(
                "UPDATE fsub_channels SET mode = ? WHERE chat_id = ?",
                ("on" if str(mode).lower() == "on" else "off", int(chat_id)),
            )
        await self._run(work)

    async def add_fsub_request(self, chat_id: int, user_id: int) -> None:
        def work(conn):
            conn.execute(
                """INSERT INTO fsub_requests (chat_id, user_id, requested_at) VALUES (?, ?, ?)
                   ON CONFLICT(chat_id, user_id) DO UPDATE SET requested_at = excluded.requested_at""",
                (int(chat_id), int(user_id), _now()),
            )
        await self._run(work)

    async def has_fsub_request(self, chat_id: int, user_id: int) -> bool:
        def work(conn):
            row = conn.execute(
                "SELECT 1 FROM fsub_requests WHERE chat_id = ? AND user_id = ?",
                (int(chat_id), int(user_id)),
            ).fetchone()
            return row is not None
        return await self._run(work)

    async def remove_fsub_request(self, chat_id: int, user_id: int) -> None:
        def work(conn):
            conn.execute("DELETE FROM fsub_requests WHERE chat_id = ? AND user_id = ?",
                         (int(chat_id), int(user_id)))
        await self._run(work)

    async def list_fsub_requests(self, chat_id: int) -> list[int]:
        def work(conn):
            rows = conn.execute("SELECT user_id FROM fsub_requests WHERE chat_id = ? ORDER BY requested_at",
                                (int(chat_id),)).fetchall()
            return [int(r[0]) for r in rows]
        return await self._run(work)

    # ------------------------------------------------- separate anime rooms
    async def get_anime_channel(self, anime_key: str) -> dict | None:
        key = " ".join(str(anime_key or "").lower().split())
        def work(conn):
            row = conn.execute("SELECT * FROM anime_channels WHERE anime_key = ?", (key,)).fetchone()
            return dict(row) if row else None
        return await self._run(work)

    async def save_anime_channel(self, anime_key: str, chat_id: int, *, title: str = "",
                                 username: str = "", invite_link: str = "") -> None:
        key = " ".join(str(anime_key or "").lower().split())
        def work(conn):
            conn.execute(
                """INSERT INTO anime_channels (anime_key, chat_id, title, username, invite_link, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(anime_key) DO UPDATE SET
                       chat_id = excluded.chat_id, title = excluded.title,
                       username = excluded.username, invite_link = excluded.invite_link""",
                (key, int(chat_id), title or "", username or "", invite_link or "", _now()),
            )
        await self._run(work)

    # ---------------------------------------------- poster user channels
    async def add_user_channel(self, user_id: int, chat_id: int, *, title: str = "",
                               username: str = "", invite_link: str = "") -> None:
        def work(conn):
            conn.execute(
                """INSERT INTO user_channels (user_id, chat_id, title, username, invite_link, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, chat_id) DO UPDATE SET
                       title = excluded.title, username = excluded.username,
                       invite_link = excluded.invite_link""",
                (int(user_id), int(chat_id), title or "", username or "", invite_link or "", _now()),
            )
        await self._run(work)

    async def remove_user_channel(self, user_id: int, chat_id: int) -> bool:
        def work(conn):
            cur = conn.execute("DELETE FROM user_channels WHERE user_id = ? AND chat_id = ?",
                               (int(user_id), int(chat_id)))
            return cur.rowcount > 0
        return await self._run(work)

    async def list_user_channels(self, user_id: int) -> list[dict]:
        def work(conn):
            rows = conn.execute("SELECT * FROM user_channels WHERE user_id = ? ORDER BY created_at",
                                (int(user_id),)).fetchall()
            return [dict(r) for r in rows]
        return await self._run(work)

    async def get_user_channel(self, user_id: int, chat_id: int) -> dict | None:
        def work(conn):
            row = conn.execute("SELECT * FROM user_channels WHERE user_id = ? AND chat_id = ?",
                               (int(user_id), int(chat_id))).fetchone()
            return dict(row) if row else None
        return await self._run(work)

    # ------------------------------------------------------- dedup / tracks
    async def mark_uploaded(self, key: str, title: str = "", season: str = "",
                            episode: str = "", quality: str = "") -> None:
        def work(conn):
            conn.execute(
                "INSERT OR IGNORE INTO uploads (key, title, season, episode, quality, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (key, title, season, episode, quality, _now()),
            )
        await self._run(work)

    async def is_uploaded(self, key: str) -> bool:
        def work(conn):
            return conn.execute("SELECT 1 FROM uploads WHERE key = ?", (key,)).fetchone() is not None
        return await self._run(work)

    async def add_track(self, title: str, chat_id: int, added_by: int) -> None:
        def work(conn):
            conn.execute(
                "INSERT OR IGNORE INTO tracks (title, chat_id, added_by, created_at) VALUES (?, ?, ?, ?)",
                (title.strip(), int(chat_id), int(added_by), _now()),
            )
        await self._run(work)

    async def remove_track(self, title: str) -> None:
        def work(conn):
            conn.execute("DELETE FROM tracks WHERE lower(title) = lower(?)", (title.strip(),))
        await self._run(work)

    async def list_tracks(self) -> list[dict]:
        def work(conn):
            return [dict(r) for r in conn.execute("SELECT * FROM tracks ORDER BY title").fetchall()]
        return await self._run(work)

    # ------------------------------------------------------ premium emoji
    async def set_premium_emoji(self, glyph: str, emoji_id: str) -> None:
        """Map a standard emoji (the fallback glyph) to a Telegram custom emoji id."""
        def work(conn):
            conn.execute(
                "INSERT INTO premium_emoji (glyph, emoji_id, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(glyph) DO UPDATE SET emoji_id = excluded.emoji_id, "
                "updated_at = excluded.updated_at",
                (str(glyph), str(emoji_id).strip(), _now()),
            )
        await self._run(work)

    async def get_premium_emoji(self, glyph: str) -> str | None:
        """The custom emoji id registered for a glyph, if any."""
        def work(conn):
            row = conn.execute(
                "SELECT emoji_id FROM premium_emoji WHERE glyph = ?", (str(glyph),)
            ).fetchone()
            return row[0] if row and row[0] else None
        return await self._run(work)

    async def all_premium_emoji(self) -> dict[str, str]:
        """Every registered mapping: {glyph: emoji_id}."""
        def work(conn):
            return {
                r[0]: r[1] for r in conn.execute(
                    "SELECT glyph, emoji_id FROM premium_emoji"
                ).fetchall() if r[0] and r[1]
            }
        return await self._run(work)

    async def delete_premium_emoji(self, glyph: str) -> bool:
        """Remove one mapping. Returns True when a row was deleted."""
        def work(conn):
            cur = conn.execute("DELETE FROM premium_emoji WHERE glyph = ?", (str(glyph),))
            return cur.rowcount > 0
        return await self._run(work)

    # ------------------------------------------------------ job queue (crash safe)
    async def save_queued_job(self, job_id: str, payload: str) -> None:
        """Persist a queued job so a restart does not lose it."""
        def work(conn):
            conn.execute(
                "INSERT INTO job_queue (id, payload, status, created_at, updated_at, attempts) "
                "VALUES (?, ?, 'queued', ?, ?, 0) "
                "ON CONFLICT(id) DO UPDATE SET payload = excluded.payload, "
                "status = 'queued', updated_at = excluded.updated_at",
                (str(job_id), str(payload), _now(), _now()),
            )
        await self._run(work)

    async def mark_job_status(self, job_id: str, status: str) -> None:
        """Update the state of a persisted job."""
        def work(conn):
            conn.execute(
                "UPDATE job_queue SET status = ?, updated_at = ? WHERE id = ?",
                (str(status), _now(), str(job_id)),
            )
        await self._run(work)

    async def bump_job_attempts(self, job_id: str) -> int:
        """Increase the attempt counter of a persisted job and return it."""
        def work(conn):
            conn.execute(
                "UPDATE job_queue SET attempts = attempts + 1, updated_at = ? WHERE id = ?",
                (_now(), str(job_id)),
            )
            row = conn.execute(
                "SELECT attempts FROM job_queue WHERE id = ?", (str(job_id),)
            ).fetchone()
            return int(row[0]) if row else 0
        return await self._run(work)

    async def drop_queued_job(self, job_id: str) -> None:
        """Remove a finished job from the persistent queue."""
        def work(conn):
            conn.execute("DELETE FROM job_queue WHERE id = ?", (str(job_id),))
        await self._run(work)

    async def list_queued_jobs(self, status: str = "queued") -> list[dict]:
        """Every persisted job with the given status (oldest first)."""
        def work(conn):
            return [
                dict(r) for r in conn.execute(
                    "SELECT * FROM job_queue WHERE status = ? ORDER BY created_at", (status,)
                ).fetchall()
            ]
        return await self._run(work)

    async def count_queued_jobs(self) -> int:
        """How many jobs are still waiting in the persistent queue."""
        def work(conn):
            row = conn.execute(
                "SELECT COUNT(*) FROM job_queue WHERE status = 'queued'"
            ).fetchone()
            return int(row[0]) if row else 0
        return await self._run(work)

    async def get_job_status(self, job_id: str) -> str | None:
        def work(conn):
            row = conn.execute("SELECT status FROM job_queue WHERE id = ?",
                               (str(job_id),)).fetchone()
            return row[0] if row else None
        return await self._run(work)

    async def claim_queued_job(self, job_id: str) -> str | None:
        """Atomically claim a queued job (queued → running).

        Returns the payload when the claim succeeded, None when the job
        was already claimed, finished or cancelled — the compare-and-set
        happens inside the UPDATE, so two workers can never both claim it.
        """
        def work(conn):
            cur = conn.execute(
                "UPDATE job_queue SET status = 'running', updated_at = ? "
                "WHERE id = ? AND status = 'queued'",
                (_now(), str(job_id)),
            )
            if cur.rowcount != 1:
                return None
            row = conn.execute("SELECT payload FROM job_queue WHERE id = ?",
                               (str(job_id),)).fetchone()
            return row[0] if row else None
        return await self._run(work)

    async def backup_to(self, target: str | Path) -> None:
        """Online backup via SQLite's backup API — safe while in use."""
        def work():
            src = sqlite3.connect(self.path, timeout=30)
            dst = sqlite3.connect(str(target))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
        await asyncio.to_thread(work)

    async def reset_stale_jobs(self) -> int:
        """Mark jobs that were running when the process died as ``queued``.

        Called at start-up: a job that was in flight cannot be resumed, so it
        is put back in the queue and run again from the beginning.
        """
        def work(conn):
            cur = conn.execute(
                "UPDATE job_queue SET status = 'queued', updated_at = ? WHERE status = 'running'",
                (_now(),),
            )
            return cur.rowcount
        return await self._run(work)


from config import DB_PATH  # noqa: E402

db = Database(DB_PATH)
