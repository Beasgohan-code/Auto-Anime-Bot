"""Database hardening (architecture phase — SQLite).

Failing-state tests for: pragmas, retry on lock contention, secondary
indexes, schema version tracking, atomic queue claiming and the backup
API. The full architecture comparison lives in DATABASE_AUDIT.md.
"""
import asyncio
import sqlite3

import pytest


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def db(tmp_path):
    import autoanime.db as db_mod
    database = db_mod.Database(tmp_path / "audit.db")
    _run(database.init())
    return database


# ------------------------------------------------------------------ pragmas
def test_wal_and_synchronous_pragmas(db):
    def work(conn):
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        sync = conn.execute("PRAGMA synchronous").fetchone()[0]
        busy = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        return mode, sync, busy

    mode, sync, busy = _run(db._run(work))
    assert mode.lower() == "wal"
    assert sync == 1, "WAL pairs with synchronous=NORMAL (1) — default FULL is slow"
    assert busy >= 5000, "busy_timeout must be explicit"


# ------------------------------------------------------------------ retry
def test_run_retries_on_transient_lock(db, monkeypatch):
    from autoanime import db as db_mod
    calls = {"n": 0}
    real_connect = sqlite3.connect

    class FlakyConn:
        def __init__(self, real):
            self._real = real

        def execute(self, sql, *a):
            if "SELECT 1" in sql and calls["n"] == 0:
                calls["n"] += 1
                raise sqlite3.OperationalError("database is locked")
            return self._real.execute(sql, *a)

        def __enter__(self):
            return self._real.__enter__()

        def __exit__(self, *a):
            return self._real.__exit__(*a)

        def __getattr__(self, name):
            return getattr(self._real, name)

    opened = []

    def fake_connect(path, timeout=30, **kw):
        real = real_connect(path, timeout=timeout, **kw)
        opened.append(real)
        return FlakyConn(real)

    monkeypatch.setattr(db_mod.sqlite3, "connect", fake_connect)

    async def scenario():
        def work(conn):
            conn.execute("SELECT 1").fetchone()
            return "ok"

        return await db._run(work)

    assert _run(scenario()) == "ok"
    assert calls["n"] == 1, "first attempt raised, second must succeed"


def test_run_raises_after_retry_budget(db, monkeypatch):
    from autoanime import db as db_mod

    class AlwaysLocked:
        def execute(self, sql, *a):
            raise sqlite3.OperationalError("database is locked")

        def __getattr__(self, name):
            raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(db_mod.sqlite3, "connect",
                        lambda path, timeout=30, **kw: AlwaysLocked())
    monkeypatch.setattr(db_mod.time, "sleep", lambda _t: None)

    async def scenario():
        def work(conn):
            conn.execute("SELECT 1").fetchone()

        try:
            await db._run(work)
        except sqlite3.OperationalError:
            return "raised"
        return "no-error"

    assert _run(scenario()) == "raised"


def _nosleep(_t):
    return None


# ------------------------------------------------------------------ indexes
def test_secondary_indexes_exist(db):
    def work(conn):
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        return {r[0] for r in rows}

    names = _run(db._run(work))
    expected = {
        "idx_job_queue_status",
        "idx_files_chat_id",
        "idx_user_settings_user",
        "idx_favorites_user",
        "idx_mapped_anime_chat",
    }
    missing = expected - names
    assert not missing, f"missing indexes: {missing}"


# ------------------------------------------------------------------ versioning
def test_schema_version_tracked(db):
    version = _run(db.schema_version())
    assert isinstance(version, int) and version >= 1


def test_init_is_idempotent_and_bumps_version_once(db):
    v1 = _run(db.schema_version())
    _run(db.init())
    assert _run(db.schema_version()) == v1


# ------------------------------------------------------------------ claim
def test_claim_queued_job_is_atomic(db):
    payload = '{"kind": "episode", "title": "T"}'

    async def seed():
        await db.save_queued_job("job-1", payload)

    _run(seed())
    got = _run(db.claim_queued_job("job-1"))
    assert got == payload
    assert _run(db.claim_queued_job("job-1")) is None, \
        "second claim must not succeed — atomic compare-and-set"
    status = _run(db.get_job_status("job-1"))
    assert status == "running"


def test_get_job_status(db):
    async def seed():
        await db.save_queued_job("job-2", "{}")
        await db.mark_job_status("job-2", "failed")

    _run(seed())
    assert _run(db.get_job_status("job-2")) == "failed"
    assert _run(db.get_job_status("missing")) is None


# ------------------------------------------------------------------ backup
def test_backup_to_creates_restorable_copy(db, tmp_path):
    async def seed():
        await db.add_user(7, "u", "U")

    _run(seed())
    backup_path = tmp_path / "backup.db"
    _run(db.backup_to(backup_path))
    assert backup_path.exists() and backup_path.stat().st_size > 0

    check = sqlite3.connect(backup_path)
    try:
        row = check.execute("SELECT id, username FROM users WHERE id=7").fetchone()
        assert row == (7, "u")
    finally:
        check.close()


def test_backup_survives_source_changes(db, tmp_path):
    async def scenario():
        await db.add_user(8, "a", "A")
        await db.backup_to(tmp_path / "snap.db")
        await db.add_user(9, "b", "B")  # after the snapshot

    _run(scenario())
    check = sqlite3.connect(tmp_path / "snap.db")
    try:
        ids = {r[0] for r in check.execute("SELECT id FROM users").fetchall()}
    finally:
        check.close()
    assert ids == {8}, "snapshot must reflect the backup moment, not live state"


# ------------------------------------------------------------------ concurrency
def test_concurrent_writes_all_lands(db):
    """Real concurrency: 24 parallel writers must all commit without
    'database is locked' errors."""
    async def scenario():
        async def one(i):
            await db.add_user(1000 + i, f"u{i}", f"U{i}")

        await asyncio.gather(*(one(i) for i in range(24)))
        return await db.count_users()

    assert _run(scenario()) == 24


def test_no_unused_write_lock(db):
    import inspect
    from autoanime import db as db_mod
    src = inspect.getsource(db_mod)
    assert "_write_lock" in src and (
        "self._write_lock.acquire" in src or "with self._write_lock" in src), \
        "the write lock must actually serialize in-process DB work"
