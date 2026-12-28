"""Persistent queue failure handling (audit Phase 1).

A job must never be presented as durably queued when the database write
failed, and persistence failures must be visible in manager stats.
"""
import asyncio

import pytest

from autoanime.services.jobs import Job, JobManager


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def broken_db(monkeypatch):
    import autoanime.db as db_mod

    async def boom(*a, **kw):
        raise RuntimeError("db unavailable")

    monkeypatch.setattr(db_mod.db, "save_queued_job", boom)


def test_persist_job_returns_false_on_db_error(broken_db):
    async def scenario():
        mgr = JobManager()
        mgr._persist = True
        job = Job(kind="episode", user_id=1, chat_id=1, title="T")
        ok = await mgr._persist_job(job)
        assert ok is False, "persistence failure must be reported, not swallowed"
        assert job.extra.get("persist_failed") is True
        assert mgr.stats["persist_errors"] == 1

    _run(scenario())


def test_persist_job_returns_true_on_success(monkeypatch):
    import autoanime.db as db_mod

    saved = []

    async def ok_save(job_id, payload):
        saved.append(job_id)

    monkeypatch.setattr(db_mod.db, "save_queued_job", ok_save)

    async def scenario():
        mgr = JobManager()
        mgr._persist = True
        job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-p")
        ok = await mgr._persist_job(job)
        assert ok is True
        assert saved == ["job-p"]
        assert job.extra.get("persist_failed") is None

    _run(scenario())


def test_enqueue_flags_failed_persistence_and_alerts_owner(broken_db, monkeypatch):
    from autoanime.services import errorlog as el

    el._recent.clear()
    el._window.clear()
    reported = []

    async def fake_report(title, detail, **kw):
        reported.append((title, kw.get("context")))

    monkeypatch.setattr(el, "report_error", fake_report)

    async def scenario():
        mgr = JobManager()
        mgr._persist = True
        job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-np")
        await mgr.enqueue(job)
        assert job.extra.get("persist_failed") is True
        assert reported, "owner must be alerted when the durable queue write fails"
        assert "persist" in reported[0][0].lower()

    _run(scenario())


def test_mark_persisted_counts_errors(monkeypatch):
    import autoanime.db as db_mod

    async def boom(*a, **kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(db_mod.db, "mark_job_status", boom)

    async def scenario():
        mgr = JobManager()
        mgr._persist = True
        job = Job(kind="episode", user_id=1, chat_id=1, title="T")
        ok = await mgr._mark_persisted(job, "running")
        assert ok is False
        assert mgr.stats["persist_errors"] == 1

    _run(scenario())


def test_queued_card_mentions_persistence_failure(monkeypatch):
    """The user-visible queued card must carry a warning when not durable."""
    from autoanime.handlers import anime as anime_mod

    src = anime_mod._queued_card_note(Job(kind="episode", user_id=1, chat_id=1, title="T"))
    assert src == "", "clean job gets no warning"
    flagged = Job(kind="episode", user_id=1, chat_id=1, title="T")
    flagged.extra["persist_failed"] = True
    note = anime_mod._queued_card_note(flagged)
    assert "durable" in note.lower() or "restart" in note.lower()
